import { apiRequest } from "./client";
import type {
  ConversationDetail,
  ConversationSummary,
  GenieChatRequest,
  GenieChatResponse,
} from "../types/api";

export const genieApi = {
  chat: (payload: GenieChatRequest) =>
    apiRequest<GenieChatResponse>("/api/genie/chat", {
      method: "POST",
      body: payload,
      auth: true,
    }),

  listConversations: (search?: string) => {
    const qs = search && search.trim() ? `?search=${encodeURIComponent(search.trim())}` : "";
    return apiRequest<ConversationSummary[]>(`/api/genie/conversations${qs}`, {
      method: "GET",
      auth: true,
    });
  },

  createConversation: (title?: string) =>
    apiRequest<ConversationSummary>("/api/genie/conversations", {
      method: "POST",
      body: title ? { title } : {},
      auth: true,
    }),

  getConversation: (conversationId: string) =>
    apiRequest<ConversationDetail>(
      `/api/genie/conversations/${encodeURIComponent(conversationId)}`,
      { method: "GET", auth: true },
    ),

  renameConversation: (conversationId: string, title: string) =>
    apiRequest<ConversationSummary>(
      `/api/genie/conversations/${encodeURIComponent(conversationId)}`,
      { method: "PATCH", body: { title }, auth: true },
    ),

  deleteConversation: (conversationId: string) =>
    apiRequest<{ status: string; id: string }>(
      `/api/genie/conversations/${encodeURIComponent(conversationId)}`,
      { method: "DELETE", auth: true },
    ),
};
