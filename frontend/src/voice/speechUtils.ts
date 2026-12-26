import type { OrderPreviewResponse } from "../types/api";

export interface VoiceLanguageOption {
  code: string;
  label: string;
  shortLabel: string;
}

export const VOICE_LANGUAGES: VoiceLanguageOption[] = [
  { code: "en-IN", label: "English (India)", shortLabel: "EN-IN" },
  { code: "te-IN", label: "Telugu (తెలుగు)", shortLabel: "తెలుగు" },
  { code: "en-US", label: "English (US)", shortLabel: "EN-US" },
];

export interface SpeechDiagnosticContext {
  audioStarted: boolean;
  soundStarted: boolean;
  speechStarted: boolean;
  resultReceived: boolean;
  /** Peak RMS/amplitude observed in [0, 1], or null if live level monitoring was unavailable. */
  peakAudioLevel: number | null;
  lang: string;
  timedOut?: boolean;
}

export function buildNoSpeechMessage(ctx: SpeechDiagnosticContext): string {
  if (!ctx.audioStarted) {
    return "Chrome did not start audio capture from your microphone. Check that a microphone is connected and not blocked by another app, then try again or type your message.";
  }
  if (ctx.peakAudioLevel !== null && ctx.peakAudioLevel < 0.015) {
    return "Your microphone opened, but almost no audio signal was detected (check mute switch, input device selection in Chrome/Windows, and mic volume). You can retry or type your message.";
  }
  if (ctx.speechStarted && !ctx.resultReceived) {
    return `Speech was detected, but Chrome returned no recognized text for ${ctx.lang}. Check your internet connection or try switching language (en-IN / te-IN), or type your message.`;
  }
  if (ctx.soundStarted && !ctx.speechStarted) {
    return `Sound was detected on your microphone, but Chrome could not recognize clear speech for ${ctx.lang}. Move closer to the mic, reduce background noise, or try again.`;
  }
  if (ctx.timedOut) {
    return `No speech was detected before the listening timeout for ${ctx.lang}. Tap Retry to speak again, or type your message.`;
  }
  return `No speech detected for ${ctx.lang}. Check that the right microphone is selected and unmuted, tap Retry and speak clearly, or type your message.`;
}

export function mapSpeechError(errorCode: string): string {
  switch (errorCode) {
    case "not-allowed":
    case "service-not-allowed":
      return "Microphone permission was denied. Click the lock/site icon in Chrome's address bar to allow Microphone access for localhost, then retry or use text chat.";
    case "no-speech":
      return "No speech detected. Tap Retry and speak clearly, or type your message.";
    case "audio-capture":
      return "No working microphone was detected or it is busy in another app. Check your input device in Windows/Chrome settings, then retry or use text chat.";
    case "network":
      return "Speech recognition network error. Chrome requires an active internet connection to transcribe speech. Check your connection or use text chat.";
    case "language-not-supported":
      return "The selected speech language is not supported by this browser. Try switching to English (India) or Telugu (te-IN).";
    case "aborted":
      return "";
    default:
      return `Voice recognition encountered an error (${errorCode || "unknown"}). You can retry or continue using text chat.`;
  }
}

export function isUnclearTranscript(raw: string): boolean {
  const cleaned = raw.replace(/[^\p{L}\p{N}\s]/gu, "").trim();
  if (cleaned.length < 2) return true;
  const fillerOnly = new Set(["uh", "um", "hm", "hmm", "ah", "er", "oh"]);
  if (fillerOnly.has(cleaned.toLowerCase())) return true;
  return false;
}

export function isAmbiguousConfirmationSpeech(raw: string): boolean {
  const cleaned = raw.replace(/[^\p{L}\p{N}\s]/gu, "").trim().toLowerCase();
  const ambiguous = new Set([
    "yes",
    "yeah",
    "yep",
    "yup",
    "ok",
    "okay",
    "sure",
    "fine",
    "alright",
    "go ahead",
    "do it",
    "hmm",
    "ha",
    "haa",
    "avunu",
    "sare",
  ]);
  return ambiguous.has(cleaned);
}

export function formatSpeechText(rawText: string, maxChars = 480): string {
  if (!rawText || !rawText.trim()) return "";

  // Do not read raw JSON blobs or HTTP stack/error details aloud.
  if (rawText.trim().startsWith("{") && rawText.trim().endsWith("}")) {
    return "";
  }

  let text = rawText
    // Strip markdown links -> keep label
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    // Strip fenced code blocks and inline code
    .replace(/```[\s\S]*?```/g, "")
    .replace(/`([^`]+)`/g, "$1")
    // Strip markdown emphasis / headings / bullets
    .replace(/^\s*[-*#>]+\s+/gm, "")
    .replace(/[*_~]+/g, "")
    // Pronounce Indian Rupee symbol clearly
    .replace(/₹\s*(\d+)/g, "$1 rupees")
    .replace(/₹/g, "rupees ")
    // Collapse whitespace & newlines into pauses
    .replace(/\n+/g, ". ")
    .replace(/\s{2,}/g, " ")
    .replace(/\.\s*\./g, ".")
    .trim();

  if (text.length > maxChars) {
    const clipped = text.slice(0, maxChars);
    const lastBoundary = Math.max(clipped.lastIndexOf("."), clipped.lastIndexOf(" "));
    const safeSlice = lastBoundary > 120 ? clipped.slice(0, lastBoundary) : clipped;
    text = `${safeSlice.trim()}. Please check the screen for full details.`;
  }

  return text;
}

export function buildOrderPreviewSpeech(preview: OrderPreviewResponse): string {
  const itemParts = preview.items.map(
    (item) =>
      `${item.quantity} ${item.dish_name} at ${item.unit_price} rupees each, totaling ${item.line_total} rupees`,
  );
  const etaPart =
    preview.eta_available && preview.eta_minutes !== null
      ? `Estimated delivery time is ${preview.eta_minutes} minutes.`
      : "Delivery time is unavailable because coordinates are not set.";
  const hvPart = preview.high_value_order
    ? " This order exceeds 2000 rupees, so please check the high-value reconfirmation box before placing."
    : "";
  const warningNote =
    preview.warnings.some((w) => w.toLowerCase().includes("cross-contamination"))
      ? " Note: ingredient and cross-contamination details are unverified in the menu dataset."
      : "";

  const addrPart = preview.delivery_address
    ? ` Delivering to ${preview.delivery_address}.`
    : " Warning: no delivery address is set.";
  const addrWarn = preview.address_needs_confirmation
    ? " Please verify the delivery address because it does not match the restaurant city."
    : "";

  return (
    `Order preview from ${preview.restaurant_name}: ` +
    `${itemParts.join(", ")}. ` +
    `Delivery fee is ${preview.delivery_fee} rupees. ` +
    `Final total is ${preview.total_amount} rupees.${addrPart}${addrWarn} ` +
    `${etaPart}${warningNote}${hvPart} ` +
    "Please review the screen and click Confirm and Place Order to proceed."
  );
}
