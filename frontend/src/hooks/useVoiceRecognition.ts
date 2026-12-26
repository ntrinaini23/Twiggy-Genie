import { useCallback, useEffect, useRef, useState } from "react";
import { buildNoSpeechMessage, isUnclearTranscript, mapSpeechError } from "../voice/speechUtils";

export type VoiceStatus = "idle" | "starting" | "listening" | "processing" | "error";

export interface VoiceDiagnosticEvent {
  timestamp: string;
  event: string;
  detail?: string;
}

export type MicPermissionState = "granted" | "denied" | "prompt" | "unknown";

export interface VoiceDiagnosticsInfo {
  isSupported: boolean;
  apiName: "SpeechRecognition" | "webkitSpeechRecognition" | "none";
  isSecureContext: boolean;
  permission: MicPermissionState;
  audioInputCount: number | null;
  audioInputLabels: string[];
  lastErrorCode: string | null;
  peakAudioLevel: number | null;
  micCheckStatus: string | null;
  events: VoiceDiagnosticEvent[];
}

interface SpeechRecognitionResultLike {
  readonly isFinal: boolean;
  readonly length: number;
  readonly [index: number]: { readonly transcript: string; readonly confidence: number };
}

interface SpeechRecognitionEventLike {
  readonly resultIndex: number;
  readonly results: {
    readonly length: number;
    readonly [index: number]: SpeechRecognitionResultLike;
  };
}

interface SpeechRecognitionErrorEventLike {
  readonly error: string;
  readonly message?: string;
}

interface SpeechRecognitionInstance {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  maxAlternatives: number;
  onstart: (() => void) | null;
  onaudiostart: (() => void) | null;
  onsoundstart: (() => void) | null;
  onspeechstart: (() => void) | null;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onspeechend: (() => void) | null;
  onaudioend: (() => void) | null;
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}

type SpeechRecognitionCtor = new () => SpeechRecognitionInstance;

/** Hard cap so the microphone never stays open indefinitely. */
const MAX_LISTEN_TIMEOUT_MS = 30_000;
/** After finalized speech is captured, wait briefly for continuation before finishing. */
const POST_SPEECH_SETTLE_MS = 2_500;
const MAX_EVENT_LOG = 50;

function detectSpeechRecognition(): {
  ctor: SpeechRecognitionCtor | null;
  apiName: "SpeechRecognition" | "webkitSpeechRecognition" | "none";
} {
  if (typeof window === "undefined") {
    return { ctor: null, apiName: "none" };
  }
  const win = window as unknown as {
    SpeechRecognition?: SpeechRecognitionCtor;
    webkitSpeechRecognition?: SpeechRecognitionCtor;
  };
  if (win.SpeechRecognition) {
    return { ctor: win.SpeechRecognition, apiName: "SpeechRecognition" };
  }
  if (win.webkitSpeechRecognition) {
    return { ctor: win.webkitSpeechRecognition, apiName: "webkitSpeechRecognition" };
  }
  return { ctor: null, apiName: "none" };
}

function nowTimeLabel(): string {
  const d = new Date();
  return d.toLocaleTimeString("en-GB", { hour12: false }) + `.${String(d.getMilliseconds()).padStart(3, "0")}`;
}

export function useVoiceRecognition({
  lang,
  onFinalTranscript,
}: {
  lang: string;
  onFinalTranscript: (transcript: string) => void;
}) {
  const detected = detectSpeechRecognition();
  const isSupported = Boolean(detected.ctor);
  const isSecureContext = typeof window !== "undefined" ? window.isSecureContext : false;

  const [status, setStatus] = useState<VoiceStatus>("idle");
  const [interimTranscript, setInterimTranscript] = useState("");
  const [finalTranscript, setFinalTranscript] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [errorCode, setErrorCode] = useState<string | null>(null);
  const [permission, setPermission] = useState<MicPermissionState>("unknown");
  const [audioInputCount, setAudioInputCount] = useState<number | null>(null);
  const [audioInputLabels, setAudioInputLabels] = useState<string[]>([]);
  const [audioLevel, setAudioLevel] = useState<number>(0);
  const [peakAudioLevel, setPeakAudioLevel] = useState<number | null>(null);
  const [micCheckStatus, setMicCheckStatus] = useState<string | null>(null);
  const [events, setEvents] = useState<VoiceDiagnosticEvent[]>([]);

  const recognitionRef = useRef<SpeechRecognitionInstance | null>(null);
  const manualStopRef = useRef(false);
  const timedOutRef = useRef(false);
  const sawErrorRef = useRef(false);
  const finalBufferRef = useRef("");
  const latestInterimRef = useRef("");
  const onFinalRef = useRef(onFinalTranscript);

  // Per-session diagnostic flags for accurate root-cause error reporting.
  const sessionFlagsRef = useRef({
    audioStarted: false,
    soundStarted: false,
    speechStarted: false,
    resultReceived: false,
    peakAudioLevel: null as number | null,
  });

  // Timers & audio monitor resources (always cleaned up, never infinite restart).
  const maxTimerRef = useRef<number | null>(null);
  const settleTimerRef = useRef<number | null>(null);
  const audioStreamRef = useRef<MediaStream | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const rafRef = useRef<number | null>(null);

  useEffect(() => {
    onFinalRef.current = onFinalTranscript;
  }, [onFinalTranscript]);

  const logEvent = useCallback((event: string, detail?: string) => {
    const entry: VoiceDiagnosticEvent = { timestamp: nowTimeLabel(), event, detail };
    // Always emit diagnostic logs so real Chrome sessions can be inspected in DevTools.
    console.info(`[TwiggyVoice ${entry.timestamp}] ${event}${detail ? ` — ${detail}` : ""}`);
    setEvents((prev) => [...prev.slice(-(MAX_EVENT_LOG - 1)), entry]);
  }, []);

  const clearTimers = useCallback(() => {
    if (maxTimerRef.current !== null) {
      window.clearTimeout(maxTimerRef.current);
      maxTimerRef.current = null;
    }
    if (settleTimerRef.current !== null) {
      window.clearTimeout(settleTimerRef.current);
      settleTimerRef.current = null;
    }
  }, []);

  const stopAudioMonitor = useCallback(() => {
    if (rafRef.current !== null) {
      window.cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    if (audioStreamRef.current) {
      for (const track of audioStreamRef.current.getTracks()) {
        try {
          track.stop();
        } catch {
          // ignore
        }
      }
      audioStreamRef.current = null;
    }
    if (audioCtxRef.current) {
      const ctx = audioCtxRef.current;
      audioCtxRef.current = null;
      ctx.close().catch(() => undefined);
    }
    setAudioLevel(0);
  }, []);

  const refreshDevicesAndPermission = useCallback(async (): Promise<MicPermissionState> => {
    let permState: MicPermissionState = "unknown";
    try {
      if (navigator.permissions?.query) {
        const res = await navigator.permissions.query({
          name: "microphone" as PermissionName,
        });
        if (res.state === "granted" || res.state === "denied" || res.state === "prompt") {
          permState = res.state;
        }
      }
    } catch {
      // Some browsers throw for microphone permission query.
    }
    setPermission(permState);

    try {
      if (navigator.mediaDevices?.enumerateDevices) {
        const devices = await navigator.mediaDevices.enumerateDevices();
        const inputs = devices.filter((d) => d.kind === "audioinput");
        setAudioInputCount(inputs.length);
        setAudioInputLabels(inputs.map((d, i) => d.label || `Microphone ${i + 1}`));
      }
    } catch {
      // ignore
    }
    return permState;
  }, []);

  // Probe permission and device count passively on mount (never calls getUserMedia or start()).
  useEffect(() => {
    refreshDevicesAndPermission().catch(() => undefined);
  }, [refreshDevicesAndPermission]);

  const startLiveAudioMonitor = useCallback(async () => {
    if (!navigator.mediaDevices?.getUserMedia) return;
    stopAudioMonitor();
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      // Abort cleanly if recognition already ended while waiting for stream.
      if (!recognitionRef.current) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }
      audioStreamRef.current = stream;
      const AudioCtx =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (!AudioCtx) return;

      const ctx = new AudioCtx();
      audioCtxRef.current = ctx;
      const source = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      source.connect(analyser);

      const data = new Uint8Array(analyser.frequencyBinCount);
      let peak = 0;
      sessionFlagsRef.current.peakAudioLevel = 0;
      setPeakAudioLevel(0);

      const tick = () => {
        if (!audioStreamRef.current) return;
        analyser.getByteTimeDomainData(data);
        let sumSq = 0;
        for (let i = 0; i < data.length; i++) {
          const centered = (data[i] - 128) / 128;
          sumSq += centered * centered;
        }
        const rms = Math.sqrt(sumSq / data.length);
        const normalized = Math.min(1, rms * 3.5);
        if (normalized > peak) {
          peak = normalized;
          sessionFlagsRef.current.peakAudioLevel = peak;
          setPeakAudioLevel(peak);
        }
        setAudioLevel(normalized);
        rafRef.current = window.requestAnimationFrame(tick);
      };
      rafRef.current = window.requestAnimationFrame(tick);

      const track = stream.getAudioTracks()[0];
      logEvent(
        "mic-monitor-active",
        track ? `${track.label || "default mic"} (muted=${track.muted}, enabled=${track.enabled})` : "stream open",
      );
    } catch (err) {
      const name = err instanceof Error ? err.name : "unknown";
      logEvent("mic-monitor-unavailable", name);
    }
  }, [logEvent, stopAudioMonitor]);

  /** Explicit user-initiated 2-second microphone hardware & audio-level check. */
  const checkMicrophone = useCallback(async () => {
    setMicCheckStatus("Checking microphone...");
    logEvent("mic-check-start");
    if (!navigator.mediaDevices?.getUserMedia) {
      const msg = "Microphone check unavailable (navigator.mediaDevices.getUserMedia not supported).";
      setMicCheckStatus(msg);
      logEvent("mic-check-error", msg);
      return;
    }

    let stream: MediaStream | null = null;
    let ctx: AudioContext | null = null;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      await refreshDevicesAndPermission();
      const track = stream.getAudioTracks()[0];
      const trackLabel = track?.label || "default microphone";
      const trackMuted = track?.muted ?? false;

      const AudioCtx =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (!AudioCtx) {
        const msg = `Microphone accessible (${trackLabel}), but Web Audio level meter is unavailable.`;
        setMicCheckStatus(msg);
        logEvent("mic-check-done", msg);
        return;
      }

      ctx = new AudioCtx();
      const source = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      source.connect(analyser);
      const data = new Uint8Array(analyser.frequencyBinCount);

      let peak = 0;
      const startTs = performance.now();
      await new Promise<void>((resolve) => {
        const sample = () => {
          analyser.getByteTimeDomainData(data);
          let sumSq = 0;
          for (let i = 0; i < data.length; i++) {
            const centered = (data[i] - 128) / 128;
            sumSq += centered * centered;
          }
          const normalized = Math.min(1, Math.sqrt(sumSq / data.length) * 3.5);
          if (normalized > peak) peak = normalized;
          setAudioLevel(normalized);
          if (performance.now() - startTs >= 1800) {
            resolve();
            return;
          }
          window.requestAnimationFrame(sample);
        };
        window.requestAnimationFrame(sample);
      });

      const pct = Math.round(peak * 100);
      setPeakAudioLevel(peak);
      const msg =
        trackMuted
          ? `Mic "${trackLabel}" is reporting muted by the OS/browser (peak ${pct}%).`
          : peak < 0.015
            ? `Mic "${trackLabel}" opened, but peak level was ${pct}%. Speak during the check or verify the selected input device.`
            : `Mic "${trackLabel}" is receiving audio (peak level ${pct}%).`;
      setMicCheckStatus(msg);
      logEvent("mic-check-done", msg);
    } catch (err) {
      const name = err instanceof Error ? err.name : "unknown";
      const msg =
        name === "NotAllowedError" || name === "PermissionDeniedError"
          ? "Microphone permission denied. Allow Microphone access in Chrome's address-bar site settings."
          : name === "NotFoundError"
            ? "No microphone hardware was found."
            : `Microphone check failed (${name}).`;
      setMicCheckStatus(msg);
      logEvent("mic-check-error", msg);
      await refreshDevicesAndPermission();
    } finally {
      setAudioLevel(0);
      if (stream) stream.getTracks().forEach((t) => t.stop());
      if (ctx) ctx.close().catch(() => undefined);
    }
  }, [logEvent, refreshDevicesAndPermission]);

  const stop = useCallback(() => {
    manualStopRef.current = true;
    clearTimers();
    const rec = recognitionRef.current;
    if (rec) {
      logEvent("user-stop");
      setStatus((prev) => (prev === "listening" || prev === "starting" ? "processing" : prev));
      try {
        rec.stop();
      } catch {
        stopAudioMonitor();
        setStatus("idle");
      }
    } else {
      stopAudioMonitor();
      setStatus("idle");
    }
  }, [clearTimers, logEvent, stopAudioMonitor]);

  const resetError = useCallback(() => {
    setError(null);
    setErrorCode(null);
    setStatus((prev) => (prev === "error" ? "idle" : prev));
  }, []);

  const clearLogs = useCallback(() => {
    setEvents([]);
    setMicCheckStatus(null);
  }, []);

  /** MUST only be invoked from an explicit user click on the microphone button. */
  const start = useCallback(() => {
    const { ctor: Recognition, apiName } = detectSpeechRecognition();
    if (!Recognition) {
      const msg =
        "Your browser does not support Web Speech recognition (SpeechRecognition / webkitSpeechRecognition). Please use Chrome or Edge on localhost/HTTPS, or continue with text chat.";
      setError(msg);
      setErrorCode("unsupported");
      setStatus("error");
      logEvent("unsupported-browser");
      return;
    }

    if (!isSecureContext) {
      const msg =
        "Speech recognition requires HTTPS or localhost. Open this app at http://localhost:5173 or http://127.0.0.1:5173, or use text chat.";
      setError(msg);
      setErrorCode("insecure-context");
      setStatus("error");
      logEvent("insecure-context");
      return;
    }

    // Tear down any previous session cleanly before starting a fresh one.
    clearTimers();
    stopAudioMonitor();
    if (recognitionRef.current) {
      const prev = recognitionRef.current;
      recognitionRef.current = null;
      try {
        prev.abort();
      } catch {
        // ignore
      }
    }

    manualStopRef.current = false;
    timedOutRef.current = false;
    sawErrorRef.current = false;
    finalBufferRef.current = "";
    latestInterimRef.current = "";
    sessionFlagsRef.current = {
      audioStarted: false,
      soundStarted: false,
      speechStarted: false,
      resultReceived: false,
      peakAudioLevel: null,
    };

    setInterimTranscript("");
    setFinalTranscript("");
    setPeakAudioLevel(null);
    setError(null);
    setErrorCode(null);
    // Only transition to "listening" inside rec.onstart.
    setStatus("starting");

    const rec = new Recognition();
    rec.lang = lang;
    rec.interimResults = true;
    // Keep recognition open until speech finishes, user clicks Stop, or the 30s safety timeout fires.
    rec.continuous = true;
    rec.maxAlternatives = 1;

    recognitionRef.current = rec;
    logEvent("start-called", `api=${apiName}, lang=${lang}, continuous=true, interimResults=true`);

    // Passive diagnostic check (non-blocking — does not delay synchronous rec.start()).
    refreshDevicesAndPermission()
      .then((perm) => {
        if (perm === "granted" && recognitionRef.current === rec) {
          startLiveAudioMonitor().catch(() => undefined);
        }
      })
      .catch(() => undefined);

    // Single bounded session timeout — never restarts in a loop.
    maxTimerRef.current = window.setTimeout(() => {
      if (recognitionRef.current !== rec) return;
      timedOutRef.current = true;
      logEvent("timeout", `reached ${MAX_LISTEN_TIMEOUT_MS / 1000}s max listening window`);
      try {
        rec.stop();
      } catch {
        // ignore
      }
    }, MAX_LISTEN_TIMEOUT_MS);

    rec.onstart = () => {
      if (recognitionRef.current !== rec) return;
      logEvent("onstart", `lang=${lang}`);
      setStatus("listening");
    };

    rec.onaudiostart = () => {
      if (recognitionRef.current !== rec) return;
      sessionFlagsRef.current.audioStarted = true;
      logEvent("onaudiostart");
    };

    rec.onsoundstart = () => {
      if (recognitionRef.current !== rec) return;
      sessionFlagsRef.current.soundStarted = true;
      logEvent("onsoundstart");
    };

    rec.onspeechstart = () => {
      if (recognitionRef.current !== rec) return;
      sessionFlagsRef.current.speechStarted = true;
      if (settleTimerRef.current !== null) {
        window.clearTimeout(settleTimerRef.current);
        settleTimerRef.current = null;
      }
      logEvent("onspeechstart");
    };

    rec.onresult = (event: SpeechRecognitionEventLike) => {
      if (recognitionRef.current !== rec) return;
      sessionFlagsRef.current.resultReceived = true;

      let interim = "";
      let gotFinal = false;
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const res = event.results[i];
        const piece = res?.[0]?.transcript ?? "";
        const conf = res?.[0]?.confidence;
        if (res.isFinal) {
          finalBufferRef.current += `${piece} `;
          gotFinal = true;
          logEvent(
            "onresult:final",
            `"${piece.trim()}"${typeof conf === "number" && conf > 0 ? ` (conf=${conf.toFixed(2)})` : ""}`,
          );
        } else {
          interim += piece;
        }
      }

      const trimmedInterim = interim.trim();
      latestInterimRef.current = trimmedInterim;
      setFinalTranscript(finalBufferRef.current.trim());
      setInterimTranscript(trimmedInterim);

      if (!gotFinal && trimmedInterim) {
        logEvent("onresult:interim", `"${trimmedInterim}"`);
        if (settleTimerRef.current !== null) {
          window.clearTimeout(settleTimerRef.current);
          settleTimerRef.current = null;
        }
      }

      // After a finalized phrase arrives, wait briefly for more speech, then stop cleanly.
      if (gotFinal && !manualStopRef.current) {
        if (settleTimerRef.current !== null) {
          window.clearTimeout(settleTimerRef.current);
        }
        settleTimerRef.current = window.setTimeout(() => {
          if (recognitionRef.current !== rec) return;
          logEvent("settle-stop", `stopping ${POST_SPEECH_SETTLE_MS}ms after final result`);
          try {
            rec.stop();
          } catch {
            // ignore
          }
        }, POST_SPEECH_SETTLE_MS);
      }
    };

    rec.onspeechend = () => {
      if (recognitionRef.current !== rec) return;
      logEvent("onspeechend");
    };

    rec.onaudioend = () => {
      if (recognitionRef.current !== rec) return;
      logEvent("onaudioend");
    };

    rec.onerror = (event: SpeechRecognitionErrorEventLike) => {
      if (recognitionRef.current !== rec) return;
      const code = event.error || "unknown";
      logEvent("onerror", `${code}${event.message ? `: ${event.message}` : ""}`);

      if (code === "aborted" && manualStopRef.current) {
        return;
      }

      sawErrorRef.current = true;
      setErrorCode(code);

      if (code === "no-speech") {
        // Keep listening? No — Chrome already fired onerror and will fire onend next; do NOT loop-restart.
        const msg = buildNoSpeechMessage({
          ...sessionFlagsRef.current,
          lang,
          timedOut: timedOutRef.current,
        });
        setError(msg);
        setStatus("error");
        return;
      }

      if (code === "not-allowed" || code === "service-not-allowed") {
        setPermission("denied");
      }

      const msg = mapSpeechError(code);
      if (msg) {
        setError(msg);
        setStatus("error");
      } else {
        setStatus("idle");
      }
    };

    rec.onend = () => {
      if (recognitionRef.current !== rec) return;
      recognitionRef.current = null;
      clearTimers();
      stopAudioMonitor();

      const finalText = finalBufferRef.current.trim();
      const fallbackInterim = latestInterimRef.current.trim();
      const combined = finalText || fallbackInterim;

      logEvent(
        "onend",
        `manualStop=${manualStopRef.current}, timedOut=${timedOutRef.current}, sawError=${sawErrorRef.current}, finalLen=${finalText.length}, interimLen=${fallbackInterim.length}`,
      );

      setInterimTranscript("");

      if (combined) {
        if (isUnclearTranscript(combined)) {
          setErrorCode("unclear");
          setError(
            "I couldn't catch that clearly. Tap Retry to speak again or edit your message in the input box.",
          );
          setStatus("error");
          return;
        }
        // Clear any transient error (e.g., Chrome emitted no-speech during pause after valid text).
        setError(null);
        setErrorCode(null);
        setStatus("idle");
        onFinalRef.current(combined);
        return;
      }

      if (sawErrorRef.current) {
        setStatus("error");
        return;
      }

      if (timedOutRef.current) {
        setErrorCode("timeout");
        setError(
          buildNoSpeechMessage({
            ...sessionFlagsRef.current,
            lang,
            timedOut: true,
          }),
        );
        setStatus("error");
        return;
      }

      if (manualStopRef.current) {
        setStatus("idle");
        return;
      }

      // Ended unexpectedly without error and without transcript — surface the real reason.
      setErrorCode("no-speech");
      setError(
        buildNoSpeechMessage({
          ...sessionFlagsRef.current,
          lang,
          timedOut: false,
        }),
      );
      setStatus("error");
    };

    try {
      rec.start();
    } catch (err) {
      recognitionRef.current = null;
      clearTimers();
      stopAudioMonitor();
      const detail = err instanceof Error ? err.message : String(err);
      logEvent("start-threw", detail);
      setErrorCode("start-failed");
      setError(`Could not start microphone recording (${detail}). Please check permissions and retry.`);
      setStatus("error");
    }
  }, [
    clearTimers,
    isSecureContext,
    lang,
    logEvent,
    refreshDevicesAndPermission,
    startLiveAudioMonitor,
    stopAudioMonitor,
  ]);

  useEffect(() => {
    return () => {
      clearTimers();
      stopAudioMonitor();
      if (recognitionRef.current) {
        const rec = recognitionRef.current;
        recognitionRef.current = null;
        try {
          rec.abort();
        } catch {
          // ignore
        }
      }
    };
  }, [clearTimers, stopAudioMonitor]);

  const liveTranscript = [finalTranscript, interimTranscript].filter(Boolean).join(" ").trim();

  const diagnostics: VoiceDiagnosticsInfo = {
    isSupported,
    apiName: detected.apiName,
    isSecureContext,
    permission,
    audioInputCount,
    audioInputLabels,
    lastErrorCode: errorCode,
    peakAudioLevel,
    micCheckStatus,
    events,
  };

  return {
    isSupported,
    status,
    interimTranscript,
    finalTranscript,
    liveTranscript,
    audioLevel,
    error,
    errorCode,
    diagnostics,
    start,
    stop,
    resetError,
    checkMicrophone,
    clearLogs,
  };
}
