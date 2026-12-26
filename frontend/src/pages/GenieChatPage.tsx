import { useCallback, useEffect, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Bot,
  Check,
  Loader2,
  LogOut,
  Menu,
  MessageSquare,
  Mic,
  MicOff,
  Package,
  Pencil,
  Play,
  Plus,
  RotateCcw,
  Search,
  Send,
  Settings,
  ShieldCheck,
  ShoppingCart,
  Sparkles,
  Square,
  Store,
  Trash2,
  User as UserIcon,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import { ApiError } from "../api/client";
import { genieApi } from "../api/genie";
import { ordersApi } from "../api/orders";
import { ToolCallBadge } from "../components/ToolCallBadge";
import { useAuth } from "../context/AuthContext";
import { useCart } from "../context/CartContext";
import { useToast } from "../context/ToastContext";
import { useSpeechSynthesis } from "../hooks/useSpeechSynthesis";
import { useVoiceRecognition } from "../hooks/useVoiceRecognition";
import type {
  ConversationMessageRead,
  ConversationSummary,
  GenieChatResponse,
  GenieHistoryMessage,
  OrderPreviewResponse,
  OrderRead,
  OrderStatus,
  ToolCallTrace,
} from "../types/api";
import {
  VOICE_LANGUAGES,
  buildOrderPreviewSpeech,
  isAmbiguousConfirmationSpeech,
  isUnclearTranscript,
} from "../voice/speechUtils";

interface ChatEntry {
  id: string;
  role: "user" | "assistant";
  content: string;
  input_mode?: "text" | "voice";
  speech_text?: string;
  tool_calls?: ToolCallTrace[];
  confirmation_id?: string | null;
  order_preview?: OrderPreviewResponse | null;
  order_placed?: OrderRead | null;
  requires_confirmation?: boolean;
  requires_high_value_reconfirmation?: boolean;
  warnings?: string[];
  errorStatus?: number;
}

const WELCOME_CARDS = [
  { title: "Chicken Biryani Order", prompt: "Find chicken biryani in Hyderabad" },
  { title: "Vegetarian Restaurants", prompt: "Show vegetarian restaurants in Bengaluru" },
  { title: "Chinese Restaurants in Hyderabad", prompt: "Show me Chinese restaurants in Hyderabad" },
  { title: "Track My Order", prompt: "Track my order" },
  { title: "Chicken Curry under ₹300", prompt: "Chicken curry under ₹300" },
  { title: "Check My Cart", prompt: "What's my cart total?" },
];

const TERMINAL_ORDER_STATUSES = new Set<string>(["DELIVERED", "CANCELLED", "REJECTED"]);

function makeRequestId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `req-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

function mapDbMessage(m: ConversationMessageRead): ChatEntry {
  const meta = m.metadata ?? undefined;
  return {
    id: `db-${m.id}`,
    role: m.role,
    content: m.content,
    input_mode: m.input_mode === "voice" ? "voice" : "text",
    speech_text: meta?.order_preview ? buildOrderPreviewSpeech(meta.order_preview) : m.content,
    tool_calls: meta?.tool_calls,
    confirmation_id: meta?.confirmation_id,
    order_preview: meta?.order_preview,
    order_placed: meta?.order_placed,
    requires_confirmation: meta?.requires_confirmation,
    requires_high_value_reconfirmation: meta?.requires_high_value_reconfirmation,
    warnings: meta?.warnings,
  };
}

export function GenieChatPage() {
  const { user, refreshProfile, logout } = useAuth();
  const { cart, refreshCart } = useCart();
  const { notify } = useToast();
  const [searchParams, setSearchParams] = useSearchParams();

  const urlConvId = searchParams.get("c");
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [convSearch, setConvSearch] = useState("");
  const [loadingConvs, setLoadingConvs] = useState(true);
  const [activeConvId, setActiveConvId] = useState<string | null>(urlConvId);
  const [activeTitle, setActiveTitle] = useState<string>("New Chat");
  const [loadingThread, setLoadingThread] = useState(false);

  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const [sidebarOpen, setSidebarOpen] = useState(false);

  const [messages, setMessages] = useState<ChatEntry[]>([]);
  const [input, setInput] = useState("");
  const [inputMode, setInputMode] = useState<"text" | "voice">("text");
  const [voiceLang, setVoiceLang] = useState<string>("en-IN");
  const [voiceNotice, setVoiceNotice] = useState<string | null>(null);
  const [showDiagnostics, setShowDiagnostics] = useState(false);
  const [sending, setSending] = useState(false);
  const sendingRef = useRef(false);
  const [highValueChecked, setHighValueChecked] = useState<Record<string, boolean>>({});
  const [liveOrderStatuses, setLiveOrderStatuses] = useState<Record<string, OrderStatus>>({});
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    refreshProfile().catch(() => undefined);
  }, [refreshProfile]);

  const fetchConversations = useCallback(async (query?: string) => {
    try {
      const list = await genieApi.listConversations(query);
      setConversations(list);
    } catch {
      // keep existing list on transient error
    } finally {
      setLoadingConvs(false);
    }
  }, []);

  useEffect(() => {
    const t = window.setTimeout(() => fetchConversations(convSearch), 180);
    return () => window.clearTimeout(t);
  }, [convSearch, fetchConversations]);

  const loadConversationById = useCallback(
    async (convId: string) => {
      setLoadingThread(true);
      setVoiceNotice(null);
      try {
        const detail = await genieApi.getConversation(convId);
        setActiveConvId(detail.id);
        setActiveTitle(detail.title);
        setMessages(detail.messages.map(mapDbMessage));
        setSearchParams({ c: detail.id }, { replace: true });
      } catch {
        setActiveConvId(null);
        setActiveTitle("New Chat");
        setMessages([]);
        setSearchParams({}, { replace: true });
      } finally {
        setLoadingThread(false);
      }
    },
    [setSearchParams],
  );

  // Restore selected conversation on browser refresh via ?c=<id>.
  const restoredOnceRef = useRef(false);
  useEffect(() => {
    if (restoredOnceRef.current) return;
    restoredOnceRef.current = true;
    if (urlConvId) {
      loadConversationById(urlConvId);
    }
  }, [urlConvId, loadConversationById]);

  const tts = useSpeechSynthesis({ lang: voiceLang });
  const voice = useVoiceRecognition({
    lang: voiceLang,
    onFinalTranscript: (transcript) => {
      setInput((prev) => (prev.trim() ? `${prev.trim()} ${transcript}` : transcript));
      setInputMode("voice");
      setVoiceNotice("Transcript captured. Review or edit below before sending.");
    },
  });

  // Poll live status for any placed orders inside the active thread.
  const activeChatOrderIds = messages
    .map((m) => m.order_placed?.id)
    .filter((id): id is string => {
      if (!id) return false;
      const st = liveOrderStatuses[id];
      return !st || !TERMINAL_ORDER_STATUSES.has(st);
    });

  useEffect(() => {
    if (activeChatOrderIds.length === 0) return;
    let cancelled = false;
    const poll = async () => {
      for (const orderId of activeChatOrderIds) {
        try {
          const fresh = await ordersApi.get(orderId);
          if (!cancelled) {
            setLiveOrderStatuses((prev) =>
              prev[orderId] === fresh.status ? prev : { ...prev, [orderId]: fresh.status },
            );
          }
        } catch {
          // ignore transient poll errors
        }
      }
    };
    poll();
    const timer = window.setInterval(poll, 4000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeChatOrderIds.join(",")]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending]);

  const hasPendingConfirmation = messages.some(
    (m) => m.role === "assistant" && m.requires_confirmation && !m.order_placed,
  );

  async function handleNewChat() {
    tts.stop();
    voice.resetError();
    setVoiceNotice(null);
    setRenamingId(null);
    setSidebarOpen(false);
    setInput("");
    setInputMode("text");
    try {
      const created = await genieApi.createConversation("New Chat");
      setActiveConvId(created.id);
      setActiveTitle(created.title);
      setMessages([]);
      setSearchParams({ c: created.id }, { replace: true });
      setConversations((prev) => [created, ...prev.filter((c) => c.id !== created.id)]);
    } catch {
      setActiveConvId(null);
      setActiveTitle("New Chat");
      setMessages([]);
      setSearchParams({}, { replace: true });
    }
    inputRef.current?.focus();
  }

  async function handleRenameSubmit(convId: string) {
    const trimmed = renameValue.trim();
    if (!trimmed) {
      setRenamingId(null);
      return;
    }
    try {
      const updated = await genieApi.renameConversation(convId, trimmed);
      setConversations((prev) => prev.map((c) => (c.id === convId ? updated : c)));
      if (activeConvId === convId) setActiveTitle(updated.title);
      notify("success", "Conversation renamed.");
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Could not rename conversation.");
    } finally {
      setRenamingId(null);
    }
  }

  async function handleDeleteConversation(convId: string) {
    try {
      await genieApi.deleteConversation(convId);
      setConversations((prev) => prev.filter((c) => c.id !== convId));
      if (activeConvId === convId) {
        setActiveConvId(null);
        setActiveTitle("New Chat");
        setMessages([]);
        setSearchParams({}, { replace: true });
      }
      notify("info", "Conversation deleted.");
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Could not delete conversation.");
    }
  }

  async function sendTurn(
    text: string,
    opts?: {
      confirm_order?: boolean;
      confirm_high_value?: boolean;
      confirmation_id?: string | null;
      forceMode?: "text" | "voice";
    },
  ) {
    const trimmed = text.trim();
    if (!trimmed || sendingRef.current) return;

    const effectiveMode = opts?.forceMode ?? inputMode;

    if (effectiveMode === "voice" && !opts?.confirm_order) {
      if (isUnclearTranscript(trimmed)) {
        setVoiceNotice("That transcript looks unclear. Please repeat or type your request clearly.");
        return;
      }
      if (hasPendingConfirmation && isAmbiguousConfirmationSpeech(trimmed)) {
        setVoiceNotice(
          "For your safety, spoken words like \"yes\" or \"ok\" cannot confirm an order. Please tap the Confirm & Place Order button on the preview card.",
        );
        return;
      }
    }

    if (voice.status === "listening" || voice.status === "starting") {
      voice.stop();
    }
    tts.stop();
    setVoiceNotice(null);

    const history: GenieHistoryMessage[] = messages
      .filter((m) => !m.errorStatus)
      .slice(-18)
      .map((m) => ({ role: m.role, content: m.content }));

    const userEntry: ChatEntry = {
      id: makeRequestId(),
      role: "user",
      content: trimmed,
      input_mode: effectiveMode,
    };
    sendingRef.current = true;
    setMessages((prev) => [...prev, userEntry]);
    setInput("");
    setInputMode("text");
    setSending(true);

    try {
      const res: GenieChatResponse = await genieApi.chat({
        message: trimmed,
        conversation_id: activeConvId,
        history,
        request_id: makeRequestId(),
        input_mode: effectiveMode,
        language: effectiveMode === "voice" ? voiceLang : undefined,
        confirm_order: opts?.confirm_order ?? false,
        confirm_high_value: opts?.confirm_high_value ?? false,
        confirmation_id: opts?.confirmation_id ?? null,
      });

      if (res.conversation_id && res.conversation_id !== activeConvId) {
        setActiveConvId(res.conversation_id);
        setSearchParams({ c: res.conversation_id }, { replace: true });
      }

      const assistantId = makeRequestId();
      const speechText = res.order_preview ? buildOrderPreviewSpeech(res.order_preview) : res.reply;
      const assistantEntry: ChatEntry = {
        id: assistantId,
        role: "assistant",
        content: res.reply,
        speech_text: speechText,
        tool_calls: res.tool_calls,
        confirmation_id: res.confirmation_id,
        order_preview: res.order_preview,
        order_placed: res.order_placed,
        requires_confirmation: res.requires_confirmation,
        requires_high_value_reconfirmation: res.requires_high_value_reconfirmation,
        warnings: res.warnings,
      };
      setMessages((prev) => [...prev, assistantEntry]);
      tts.speak(assistantId, speechText);

      // Refresh sidebar list so auto-generated title & ordering reflect SQLite immediately.
      const updatedList = await genieApi.listConversations(convSearch).catch(() => null);
      if (updatedList) {
        setConversations(updatedList);
        const match = updatedList.find((c) => c.id === (res.conversation_id ?? activeConvId));
        if (match) setActiveTitle(match.title);
      }

      if (
        res.tool_calls.some(
          (t) => ["add_to_cart", "place_order", "view_cart"].includes(t.name) && t.ok,
        )
      ) {
        refreshCart().catch(() => undefined);
      }

      if (res.order_placed) {
        notify("success", `Order placed via Genie! Status: ${res.order_placed.status}`);
      }
    } catch (err) {
      const status = err instanceof ApiError ? err.status : 0;
      const msg = err instanceof ApiError ? err.message : "Failed to reach Genie AI.";
      setMessages((prev) => [
        ...prev,
        {
          id: makeRequestId(),
          role: "assistant",
          content:
            status === 503
              ? `${msg} (Add your GEMINI_API_KEY in backend/.env and restart the backend to enable live Gemini responses.)`
              : msg,
          errorStatus: status || 500,
        },
      ]);
    } finally {
      sendingRef.current = false;
      setSending(false);
    }
  }

  function handleMicClick() {
    if (voice.status === "listening" || voice.status === "starting") {
      voice.stop();
    } else {
      tts.stop();
      setVoiceNotice(null);
      voice.start();
    }
  }

  function handleRetryVoice() {
    tts.stop();
    voice.resetError();
    setVoiceNotice(null);
    voice.start();
  }

  async function handleCopyDiagnostics() {
    const d = voice.diagnostics;
    const summary = [
      `Browser API: ${d.apiName} (supported=${d.isSupported})`,
      `Secure context: ${d.isSecureContext}`,
      `Language: ${voiceLang}`,
      `Permission: ${d.permission}`,
      `Audio inputs: ${d.audioInputCount ?? "unknown"} (${d.audioInputLabels.join(", ") || "none"})`,
      `Peak audio level: ${d.peakAudioLevel !== null ? `${Math.round(d.peakAudioLevel * 100)}%` : "n/a"}`,
      `Last error code: ${d.lastErrorCode ?? "none"}`,
      `Mic check: ${d.micCheckStatus ?? "not run"}`,
      "--- Events ---",
      ...d.events.map((ev) => `[${ev.timestamp}] ${ev.event}${ev.detail ? ` — ${ev.detail}` : ""}`),
    ].join("\n");
    try {
      await navigator.clipboard.writeText(summary);
      notify("success", "Voice diagnostic log copied.");
    } catch {
      notify("error", "Could not copy diagnostic log.");
    }
  }

  const isStartingVoice = voice.status === "starting";
  const isListening = voice.status === "listening";
  const isProcessingVoice = voice.status === "processing";
  const isMicActive = isStartingVoice || isListening;

  const isPlatformStaff = user?.role === "owner" || user?.role === "admin";
  const isRestaurantStaff =
    user?.role === "restaurant_manager" || user?.role === "restaurant_owner";

  const sidebarContent = (
    <div className="flex h-full flex-col bg-forest-900 text-forest-100">
      {/* Brand */}
      <div className="flex h-14 items-center justify-between border-b border-white/10 px-4">
        <Link to="/" className="flex items-center gap-2.5" onClick={() => setSidebarOpen(false)}>
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand-500 text-white shadow-sm">
            <Sparkles className="h-4 w-4" />
          </div>
          <span className="text-sm font-bold tracking-tight text-white">Twiggy Genie</span>
        </Link>
        <button
          type="button"
          onClick={() => setSidebarOpen(false)}
          className="rounded-lg p-1 text-forest-300 hover:bg-white/10 lg:hidden"
          aria-label="Close sidebar"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      {/* New Chat + Search */}
      <div className="space-y-2.5 p-3">
        <button
          type="button"
          onClick={handleNewChat}
          className="flex w-full items-center justify-center gap-2 rounded-xl bg-brand-500 px-3.5 py-2.5 text-xs font-bold text-white shadow-sm transition hover:bg-brand-600"
        >
          <Plus className="h-4 w-4" />
          New Chat
        </button>
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-forest-400" />
          <input
            type="text"
            value={convSearch}
            onChange={(e) => setConvSearch(e.target.value)}
            placeholder="Search conversations..."
            aria-label="Search conversations"
            className="w-full rounded-lg border border-white/15 bg-white/10 py-1.5 pl-8 pr-2.5 text-xs text-white placeholder-forest-300/70 outline-none focus:border-brand-400"
          />
        </div>
      </div>

      {/* Recent Conversations */}
      <div className="flex-1 overflow-y-auto px-2 pb-2">
        <p className="mb-1.5 px-2 text-[10px] font-semibold uppercase tracking-[0.12em] text-forest-300/80">
          Recent Chats
        </p>
        {loadingConvs ? (
          <div className="flex items-center gap-2 px-3 py-4 text-xs text-forest-300">
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
            Loading history...
          </div>
        ) : conversations.length === 0 ? (
          <p className="px-3 py-4 text-xs text-forest-300/80">
            {convSearch.trim()
              ? "No conversations match your search."
              : "Your chats will appear here automatically."}
          </p>
        ) : (
          <div className="space-y-0.5">
            {conversations.map((conv) => {
              const isActive = activeConvId === conv.id;
              const isRenaming = renamingId === conv.id;
              return (
                <div
                  key={conv.id}
                  className={`group flex items-center gap-1.5 rounded-xl px-2.5 py-2 text-xs transition ${
                    isActive
                      ? "bg-white/15 font-semibold text-white"
                      : "text-forest-200 hover:bg-white/10 hover:text-white"
                  }`}
                >
                  {isRenaming ? (
                    <form
                      className="flex flex-1 items-center gap-1"
                      onSubmit={(e) => {
                        e.preventDefault();
                        handleRenameSubmit(conv.id);
                      }}
                    >
                      <input
                        autoFocus
                        value={renameValue}
                        onChange={(e) => setRenameValue(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Escape") setRenamingId(null);
                        }}
                        aria-label="Rename conversation"
                        className="min-w-0 flex-1 rounded bg-forest-800 px-2 py-1 text-xs text-white outline-none ring-1 ring-brand-400"
                      />
                      <button
                        type="submit"
                        aria-label="Save name"
                        className="rounded p-1 text-emerald-300 hover:bg-white/10"
                      >
                        <Check className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setRenamingId(null)}
                        aria-label="Cancel rename"
                        className="rounded p-1 text-forest-300 hover:bg-white/10"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </form>
                  ) : (
                    <>
                      <button
                        type="button"
                        onClick={() => {
                          setSidebarOpen(false);
                          loadConversationById(conv.id);
                        }}
                        className="flex min-w-0 flex-1 items-center gap-2 text-left"
                      >
                        <MessageSquare className="h-3.5 w-3.5 shrink-0 opacity-70" />
                        <span className="truncate">{conv.title}</span>
                      </button>
                      <div className="flex shrink-0 items-center gap-0.5 opacity-100 sm:opacity-0 sm:group-hover:opacity-100">
                        <button
                          type="button"
                          onClick={() => {
                            setRenamingId(conv.id);
                            setRenameValue(conv.title);
                          }}
                          title="Rename conversation"
                          aria-label={`Rename ${conv.title}`}
                          className="rounded p-1 text-forest-300 hover:bg-white/15 hover:text-white"
                        >
                          <Pencil className="h-3 w-3" />
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDeleteConversation(conv.id)}
                          title="Delete conversation"
                          aria-label={`Delete ${conv.title}`}
                          className="rounded p-1 text-forest-300 hover:bg-rose-500/30 hover:text-rose-200"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      </div>
                    </>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Quick Store Navigation + Profile */}
      <div className="space-y-1 border-t border-white/10 p-3 text-xs">
        <div className="grid grid-cols-2 gap-1 pb-2">
          <Link to="/restaurants" className="flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-forest-200 hover:bg-white/10 hover:text-white">
            <Store className="h-3.5 w-3.5" /> Restaurants
          </Link>
          <Link to="/cart" className="flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-forest-200 hover:bg-white/10 hover:text-white">
            <ShoppingCart className="h-3.5 w-3.5" /> Cart{cart.item_count > 0 ? ` (${cart.item_count})` : ""}
          </Link>
          <Link to="/orders" className="flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-forest-200 hover:bg-white/10 hover:text-white">
            <Package className="h-3.5 w-3.5" /> Orders
          </Link>
          <Link to="/settings" className="flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-forest-200 hover:bg-white/10 hover:text-white">
            <Settings className="h-3.5 w-3.5" /> Settings
          </Link>
        </div>

        {isPlatformStaff && (
          <Link
            to="/admin"
            className="flex items-center gap-2 rounded-lg bg-white/10 px-2.5 py-2 font-semibold text-white hover:bg-white/20"
          >
            <ShieldCheck className="h-3.5 w-3.5 text-brand-300" />
            {user?.role === "owner" ? "Owner Console" : "Admin Console"}
          </Link>
        )}
        {isRestaurantStaff && (
          <Link
            to="/restaurant/dashboard"
            className="flex items-center gap-2 rounded-lg bg-white/10 px-2.5 py-2 font-semibold text-white hover:bg-white/20"
          >
            <Store className="h-3.5 w-3.5 text-brand-300" />
            Restaurant Dashboard
          </Link>
        )}

        <Link
          to="/profile"
          className="flex items-center gap-2.5 rounded-xl bg-white/5 px-2.5 py-2 hover:bg-white/10"
        >
          <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-brand-500 text-xs font-bold text-white">
            {(user?.full_name || user?.email || "U").slice(0, 1).toUpperCase()}
          </div>
          <div className="min-w-0 flex-1">
            <p className="truncate text-xs font-semibold text-white">
              {user?.full_name || "Twiggy Member"}
            </p>
            <p className="truncate text-[10px] text-forest-300">
              {user?.diet} · {user?.city}
            </p>
          </div>
        </Link>
        <button
          type="button"
          onClick={logout}
          className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs font-medium text-rose-200 hover:bg-rose-500/20"
        >
          <LogOut className="h-3.5 w-3.5" />
          Logout
        </button>
      </div>
    </div>
  );

  return (
    <div className="flex h-screen overflow-hidden bg-canvas">
      {/* Desktop permanent left sidebar */}
      <aside className="hidden w-72 shrink-0 lg:flex lg:flex-col">{sidebarContent}</aside>

      {/* Mobile slide-over drawer */}
      {sidebarOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="fixed inset-0 bg-forest-900/50" onClick={() => setSidebarOpen(false)} />
          <aside className="relative flex w-72 max-w-[85vw] flex-col shadow-elevated">
            {sidebarContent}
          </aside>
        </div>
      )}

      {/* Main chat column */}
      <div className="flex min-w-0 flex-1 flex-col bg-white">
        {/* Top bar */}
        <header className="flex h-14 shrink-0 items-center justify-between gap-2 border-b border-line bg-surface/95 px-4 backdrop-blur">
          <div className="flex min-w-0 items-center gap-2.5">
            <button
              type="button"
              onClick={() => setSidebarOpen(true)}
              aria-label="Open chat history"
              className="rounded-lg border border-line p-1.5 text-ink-muted hover:bg-canvas lg:hidden"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="min-w-0">
              <h1 className="truncate text-sm font-bold text-ink">{activeTitle}</h1>
              <p className="truncate text-[10px] text-ink-subtle">
                Profile: <strong>{user?.diet}</strong>
                {user?.allergens.length ? ` · No ${user.allergens.join(", ")}` : ""}
                {user?.city ? ` · ${user.city}` : ""}
              </p>
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-1.5">
            <select
              value={voiceLang}
              onChange={(e) => setVoiceLang(e.target.value)}
              aria-label="Voice language"
              className="rounded-lg border border-line-strong bg-white px-2 py-1 text-xs font-medium text-ink outline-none focus:border-brand-500"
            >
              {VOICE_LANGUAGES.map((opt) => (
                <option key={opt.code} value={opt.code}>
                  {opt.label}
                </option>
              ))}
            </select>

            <button
              type="button"
              onClick={tts.toggleMute}
              aria-label={tts.muted ? "Unmute voice responses" : "Mute voice responses"}
              className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-xs font-medium transition ${
                tts.muted
                  ? "border-line bg-canvas text-ink-subtle"
                  : "border-brand-200 bg-brand-50 text-brand-700 hover:bg-brand-100"
              }`}
            >
              {tts.muted ? <VolumeX className="h-3.5 w-3.5" /> : <Volume2 className="h-3.5 w-3.5" />}
            </button>

            {tts.isSpeaking && (
              <button
                type="button"
                onClick={tts.stop}
                aria-label="Stop speaking"
                className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-2 py-1 text-xs font-semibold text-rose-700"
              >
                <Square className="h-3 w-3 fill-current" />
                Stop
              </button>
            )}

            <button
              type="button"
              onClick={() => setShowDiagnostics((prev) => !prev)}
              aria-label="Toggle voice diagnostics"
              className={`hidden items-center gap-1 rounded-lg border px-2 py-1 text-xs font-medium sm:inline-flex ${
                showDiagnostics
                  ? "border-ink bg-ink text-white"
                  : "border-line bg-white text-ink-muted hover:bg-canvas"
              }`}
            >
              <Activity className="h-3.5 w-3.5" />
              Mic
            </button>
          </div>
        </header>

        {/* TTS banner */}
        {tts.isSpeaking && (
          <div className="flex items-center justify-between border-b border-brand-100 bg-brand-50 px-4 py-1.5 text-xs text-brand-800">
            <span className="flex items-center gap-2 font-medium">
              <span className="inline-flex h-2 w-2 animate-ping rounded-full bg-brand-600" />
              Genie is speaking...
            </span>
            <button type="button" onClick={tts.stop} className="font-semibold underline">
              Stop
            </button>
          </div>
        )}

        {/* Messages or Welcome screen */}
        <div className="flex-1 overflow-y-auto px-4 py-6">
          <div className="mx-auto max-w-3xl space-y-5">
            {loadingThread ? (
              <div className="flex items-center justify-center gap-2 py-20 text-sm text-ink-muted">
                <Loader2 className="h-4 w-4 animate-spin text-brand-600" />
                Restoring conversation...
              </div>
            ) : messages.length === 0 ? (
              <div className="py-10 text-center space-y-6">
                <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-forest-600 text-white shadow-sm">
                  <Sparkles className="h-7 w-7" />
                </div>
                <div>
                  <h2 className="text-2xl font-bold tracking-tight text-ink">
                    What are you craving, {user?.full_name?.split(" ")[0] || "there"}?
                  </h2>
                  <p className="mt-1.5 text-sm text-ink-muted">
                    Ask by text or voice. I search real menus, enforce your dietary profile, and
                    never place an order without explicit confirmation.
                  </p>
                </div>
                <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3 text-left">
                  {WELCOME_CARDS.map((card) => (
                    <button
                      key={card.title}
                      type="button"
                      disabled={sending}
                      onClick={() => sendTurn(card.prompt, { forceMode: "text" })}
                      className="rounded-2xl border border-line bg-canvas/70 p-3.5 transition hover:border-forest-400 hover:bg-forest-50/50"
                    >
                      <p className="text-xs font-bold text-ink">{card.title}</p>
                      <p className="mt-1 text-[11px] text-ink-muted">{card.prompt}</p>
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              messages.map((msg) => {
                const isUser = msg.role === "user";
                const confId = msg.confirmation_id ?? msg.order_preview?.confirmation_id ?? null;
                const hvNeeded = Boolean(msg.requires_high_value_reconfirmation);
                const hvOk = confId ? Boolean(highValueChecked[confId]) : false;
                const isThisSpeaking = tts.speakingMessageId === msg.id;
                const replayText = msg.speech_text ?? msg.content;

                return (
                  <div
                    key={msg.id}
                    className={`flex gap-3 ${isUser ? "justify-end" : "justify-start"}`}
                  >
                    {!isUser && (
                      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-forest-200 bg-forest-50 text-forest-700">
                        <Bot className="h-4 w-4" />
                      </div>
                    )}

                    <div className="max-w-[85%] sm:max-w-[78%]">
                      <div
                        className={`rounded-2xl px-4 py-2.5 text-sm leading-relaxed whitespace-pre-wrap ${
                          isUser
                            ? "bg-forest-700 text-white"
                            : msg.errorStatus
                              ? "border border-amber-200 bg-amber-50 text-amber-900"
                              : "border border-line bg-canvas/80 text-ink"
                        }`}
                      >
                        {isUser && msg.input_mode === "voice" && (
                          <span className="mb-1 inline-flex items-center gap-1 rounded bg-white/15 px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide text-forest-100">
                            <Mic className="h-2.5 w-2.5" />
                            Voice
                          </span>
                        )}
                        <p>{msg.content}</p>
                        {msg.errorStatus && (
                          <div className="mt-2 flex items-center justify-between gap-2 border-t border-amber-200/80 pt-1.5 text-[11px]">
                            <span className="text-amber-700">
                              Request failed (HTTP {msg.errorStatus})
                            </span>
                            <button
                              type="button"
                              onClick={() =>
                                setMessages((prev) => prev.filter((m) => m.id !== msg.id))
                              }
                              className="font-semibold underline hover:text-amber-950"
                            >
                              Dismiss
                            </button>
                          </div>
                        )}
                      </div>

                      {!isUser && !msg.errorStatus && tts.isSupported && (
                        <div className="mt-1 flex items-center gap-2 px-1 text-[11px] text-ink-subtle">
                          {isThisSpeaking ? (
                            <button
                              type="button"
                              onClick={tts.stop}
                              className="inline-flex items-center gap-1 font-semibold text-brand-700 hover:underline"
                            >
                              <Square className="h-2.5 w-2.5 fill-current" />
                              Stop
                            </button>
                          ) : (
                            <button
                              type="button"
                              onClick={() => tts.replay(msg.id, replayText)}
                              className="inline-flex items-center gap-1 font-medium hover:text-brand-700"
                            >
                              <Play className="h-2.5 w-2.5 fill-current" />
                              Replay
                            </button>
                          )}
                        </div>
                      )}

                      {msg.warnings && msg.warnings.length > 0 && (
                        <div className="mt-2 space-y-1 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
                          {msg.warnings.map((w, idx) => (
                            <p key={idx} className="flex items-start gap-1.5">
                              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />
                              <span>{w}</span>
                            </p>
                          ))}
                        </div>
                      )}

                      {msg.order_preview && (
                        <div className="mt-2 space-y-2.5 rounded-2xl border border-brand-200 bg-brand-50/40 p-4 text-xs">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-bold text-ink">
                              Order Preview · {msg.order_preview.restaurant_name}
                              {msg.order_preview.restaurant_city
                                ? ` (${msg.order_preview.restaurant_city})`
                                : ""}
                            </span>
                            <span className="font-bold tabular-nums text-ink">
                              ₹{msg.order_preview.total_amount}
                            </span>
                          </div>
                          <div
                            className={`rounded-lg border px-2.5 py-1.5 text-[11px] ${
                              msg.order_preview.address_needs_confirmation
                                ? "border-amber-300 bg-amber-50 text-amber-900"
                                : "border-brand-100 bg-white text-ink-muted"
                            }`}
                          >
                            <span className="font-semibold text-ink">Deliver to: </span>
                            <span>{msg.order_preview.delivery_address || "Not set"}</span>
                          </div>
                          <ul className="space-y-1 text-ink-muted">
                            {msg.order_preview.items.map((item) => (
                              <li key={item.dish_id} className="flex justify-between">
                                <span>
                                  {item.quantity} × {item.dish_name} (₹{item.unit_price})
                                </span>
                                <span className="tabular-nums">₹{item.line_total}</span>
                              </li>
                            ))}
                            <li className="flex justify-between border-t border-brand-100 pt-1">
                              <span>Delivery fee</span>
                              <span className="tabular-nums">₹{msg.order_preview.delivery_fee}</span>
                            </li>
                          </ul>
                          {msg.requires_confirmation && confId && (
                            <div className="space-y-2 border-t border-brand-200/70 pt-2.5">
                              {hvNeeded && (
                                <label className="flex cursor-pointer items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 p-2 text-amber-900">
                                  <input
                                    type="checkbox"
                                    checked={hvOk}
                                    onChange={(e) =>
                                      setHighValueChecked((prev) => ({
                                        ...prev,
                                        [confId]: e.target.checked,
                                      }))
                                    }
                                    className="mt-0.5 h-3.5 w-3.5"
                                  />
                                  <span>
                                    I explicitly reconfirm placing this order above ₹2,000.
                                  </span>
                                </label>
                              )}
                              <div className="flex flex-wrap gap-2">
                                <button
                                  type="button"
                                  disabled={sending || (hvNeeded && !hvOk)}
                                  onClick={() =>
                                    sendTurn("Yes, I confirm placing this order.", {
                                      confirm_order: true,
                                      confirm_high_value: hvNeeded && hvOk,
                                      confirmation_id: confId,
                                      forceMode: "text",
                                    })
                                  }
                                  className="inline-flex items-center gap-1.5 rounded-lg bg-brand-600 px-3 py-1.5 font-semibold text-white hover:bg-brand-700 disabled:opacity-50"
                                >
                                  <ShieldCheck className="h-3.5 w-3.5" />
                                  Confirm &amp; Place Order
                                </button>
                                <button
                                  type="button"
                                  disabled={sending}
                                  onClick={() =>
                                    sendTurn("No, cancel this preview and do not place the order.", {
                                      forceMode: "text",
                                    })
                                  }
                                  className="rounded-lg border border-line-strong bg-white px-3 py-1.5 font-medium text-ink hover:bg-canvas"
                                >
                                  Decline
                                </button>
                              </div>
                            </div>
                          )}
                        </div>
                      )}

                      {msg.order_placed && (
                        <div className="mt-2 flex items-center justify-between gap-2 rounded-xl border border-forest-200 bg-forest-50 px-3.5 py-2.5 text-xs text-forest-900">
                          <span>
                            Order <strong>#{msg.order_placed.id.slice(0, 8)}</strong> placed · ₹
                            {msg.order_placed.total_amount} · Status:{" "}
                            <strong>
                              {liveOrderStatuses[msg.order_placed.id] ?? msg.order_placed.status}
                            </strong>
                          </span>
                          <Link to="/orders" className="font-semibold underline">
                            Track
                          </Link>
                        </div>
                      )}

                      {msg.tool_calls && <ToolCallBadge traces={msg.tool_calls} />}
                    </div>

                    {isUser && (
                      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-forest-100 text-forest-800">
                        <UserIcon className="h-4 w-4" />
                      </div>
                    )}
                  </div>
                );
              })
            )}

            {sending && (
              <div className="flex items-center gap-2 text-xs text-ink-muted">
                <Loader2 className="h-4 w-4 animate-spin text-brand-600" />
                Genie is thinking...
              </div>
            )}
            <div ref={bottomRef} />
          </div>
        </div>

        {/* Voice banners */}
        {isStartingVoice && (
          <div className="flex items-center justify-between border-t border-sky-200 bg-sky-50 px-4 py-2 text-xs text-sky-900">
            <span className="flex items-center gap-2 font-semibold">
              <Loader2 className="h-3.5 w-3.5 animate-spin text-sky-700" />
              Starting microphone ({voiceLang})...
            </span>
            <button type="button" onClick={voice.stop} className="rounded bg-sky-700 px-2 py-0.5 font-semibold text-white">
              Stop
            </button>
          </div>
        )}

        {isListening && (
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-rose-200 bg-rose-50 px-4 py-2 text-xs text-rose-900">
            <div className="flex min-w-0 flex-1 items-center gap-2">
              <span className="h-2.5 w-2.5 animate-ping rounded-full bg-rose-600" />
              <span className="font-semibold">Listening... ({voiceLang})</span>
              {voice.liveTranscript && (
                <span className="truncate italic">&ldquo;{voice.liveTranscript}&rdquo;</span>
              )}
            </div>
            <button type="button" onClick={voice.stop} className="rounded bg-rose-600 px-2.5 py-1 font-semibold text-white">
              Stop
            </button>
          </div>
        )}

        {isProcessingVoice && (
          <div className="flex items-center gap-2 border-t border-amber-200 bg-amber-50 px-4 py-2 text-xs text-amber-900">
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
            Processing speech...
          </div>
        )}

        {(voice.error || tts.ttsError || voiceNotice) && (
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-amber-200 bg-amber-50 px-4 py-2 text-xs text-amber-900">
            <span className="flex items-center gap-1.5">
              <AlertTriangle className="h-3.5 w-3.5 text-amber-600" />
              {voice.error || tts.ttsError || voiceNotice}
            </span>
            <div className="flex items-center gap-2">
              {voice.error && voice.isSupported && (
                <button type="button" onClick={handleRetryVoice} className="inline-flex items-center gap-1 font-semibold underline">
                  <RotateCcw className="h-3 w-3" /> Retry
                </button>
              )}
              <button
                type="button"
                onClick={() => {
                  voice.resetError();
                  tts.clearTtsError();
                  setVoiceNotice(null);
                }}
                className="font-semibold underline"
              >
                Dismiss
              </button>
            </div>
          </div>
        )}

        {showDiagnostics && (
          <div className="max-h-40 overflow-y-auto border-t border-line bg-canvas px-4 py-2 text-[11px] text-ink-muted">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span>
                API: <strong>{voice.diagnostics.apiName}</strong> · Secure:{" "}
                <strong>{voice.diagnostics.isSecureContext ? "yes" : "no"}</strong> · Permission:{" "}
                <strong>{voice.diagnostics.permission}</strong>
              </span>
              <div className="flex gap-1.5">
                <button type="button" onClick={voice.checkMicrophone} className="rounded border border-line-strong bg-white px-2 py-0.5 font-semibold">
                  Check Mic
                </button>
                <button type="button" onClick={handleCopyDiagnostics} className="rounded border border-line-strong bg-white px-2 py-0.5">
                  Copy log
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Composer */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            sendTurn(input);
          }}
          className="border-t border-line bg-white p-3 sm:px-6"
        >
          <div className="mx-auto flex max-w-3xl items-center gap-2">
            <button
              type="button"
              onClick={handleMicClick}
              disabled={sending}
              aria-label={isMicActive ? "Stop voice recording" : "Start voice recording"}
              className={`inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border transition disabled:opacity-50 ${
                isListening
                  ? "animate-pulse border-rose-500 bg-rose-600 text-white"
                  : isStartingVoice
                    ? "border-sky-400 bg-sky-600 text-white"
                    : "border-line-strong bg-canvas text-ink hover:border-brand-400 hover:bg-brand-50"
              }`}
            >
              {isMicActive ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
            </button>

            <input
              ref={inputRef}
              type="text"
              value={input}
              onChange={(e) => {
                setInput(e.target.value);
                if (!e.target.value.trim()) setInputMode("text");
              }}
              disabled={sending}
              placeholder={
                isListening
                  ? "Listening... speak clearly"
                  : inputMode === "voice"
                    ? "Edit recognized transcript before sending..."
                    : "Message Twiggy Genie..."
              }
              className="flex-1 rounded-xl border border-line-strong bg-canvas/50 px-4 py-3 text-sm text-ink outline-none focus:border-forest-500 focus:bg-white focus:ring-2 focus:ring-forest-100"
            />

            <button
              type="submit"
              disabled={sending || !input.trim()}
              aria-label="Send message"
              className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-forest-600 text-white transition hover:bg-forest-700 disabled:opacity-50"
            >
              <Send className="h-4 w-4" />
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
