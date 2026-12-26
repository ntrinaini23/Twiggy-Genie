import { useCallback, useEffect, useRef, useState } from "react";
import { formatSpeechText } from "../voice/speechUtils";

const MUTE_STORAGE_KEY = "twiggy_genie_tts_muted";

function checkTtsSupported(): boolean {
  return typeof window !== "undefined" && "speechSynthesis" in window && typeof SpeechSynthesisUtterance !== "undefined";
}

export function useSpeechSynthesis({ lang }: { lang: string }) {
  const isSupported = checkTtsSupported();
  const [muted, setMuted] = useState<boolean>(() => {
    try {
      return localStorage.getItem(MUTE_STORAGE_KEY) === "true";
    } catch {
      return false;
    }
  });
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [speakingMessageId, setSpeakingMessageId] = useState<string | null>(null);
  const [ttsError, setTtsError] = useState<string | null>(null);

  // Prevents speaking the same message twice during re-renders or React StrictMode.
  const lastAutoSpokenIdRef = useRef<string | null>(null);

  const stop = useCallback(() => {
    if (!isSupported) return;
    try {
      window.speechSynthesis.cancel();
    } catch {
      // ignore
    }
    setIsSpeaking(false);
    setSpeakingMessageId(null);
  }, [isSupported]);

  const toggleMute = useCallback(() => {
    setMuted((prev) => {
      const next = !prev;
      try {
        localStorage.setItem(MUTE_STORAGE_KEY, String(next));
      } catch {
        // ignore
      }
      if (next) stop();
      return next;
    });
  }, [stop]);

  const speakText = useCallback(
    (messageId: string, rawText: string, { force = false } = {}) => {
      if (!isSupported) {
        if (force) {
          setTtsError("Voice playback (SpeechSynthesis) is not supported in this browser.");
        }
        return;
      }
      if (!force && muted) return;
      if (!force && lastAutoSpokenIdRef.current === messageId) return;

      const cleaned = formatSpeechText(rawText);
      if (!cleaned) return;

      if (!force) {
        lastAutoSpokenIdRef.current = messageId;
      }

      setTtsError(null);
      try {
        window.speechSynthesis.cancel();
        const utterance = new SpeechSynthesisUtterance(cleaned);
        utterance.lang = lang;
        utterance.rate = 1.0;

        const voices = window.speechSynthesis.getVoices?.() ?? [];
        const baseLang = lang.split("-")[0].toLowerCase();
        const matched =
          voices.find((v) => v.lang.toLowerCase() === lang.toLowerCase()) ??
          voices.find((v) => v.lang.toLowerCase().startsWith(baseLang));
        if (matched) {
          utterance.voice = matched;
        }

        utterance.onstart = () => {
          setIsSpeaking(true);
          setSpeakingMessageId(messageId);
        };
        utterance.onend = () => {
          setIsSpeaking(false);
          setSpeakingMessageId(null);
        };
        utterance.onerror = () => {
          setIsSpeaking(false);
          setSpeakingMessageId(null);
        };

        window.speechSynthesis.speak(utterance);
      } catch {
        setIsSpeaking(false);
        setSpeakingMessageId(null);
        setTtsError("Unable to play voice response in this browser.");
      }
    },
    [isSupported, lang, muted],
  );

  useEffect(() => {
    return () => {
      if (isSupported) {
        try {
          window.speechSynthesis.cancel();
        } catch {
          // ignore
        }
      }
    };
  }, [isSupported]);

  return {
    isSupported,
    muted,
    isSpeaking,
    speakingMessageId,
    ttsError,
    toggleMute,
    speak: speakText,
    stop,
    replay: (messageId: string, rawText: string) => speakText(messageId, rawText, { force: true }),
    clearTtsError: () => setTtsError(null),
  };
}
