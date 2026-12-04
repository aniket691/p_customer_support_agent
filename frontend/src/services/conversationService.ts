import { apiRequest } from "../lib/apiClient";
import type {
  AdminConversationDetailEnvelope,
  AdminConversationListOut,
  ConversationTurnOut,
  ConversationUpdateRequest,
  MessageOut,
  PortalConversationDetailEnvelope,
  PortalConversationListOut,
  PortalConversationOut,
} from "../types/api";

export const conversationService = {
  list: (orgSlug: string, limit = 50, offset = 0) =>
    apiRequest<PortalConversationListOut>(
      `/portal/${orgSlug}/conversations?limit=${limit}&offset=${offset}`
    ),

  create: (orgSlug: string, payload: { subject?: string; initial_message?: string }) =>
    apiRequest<PortalConversationOut>(`/portal/${orgSlug}/conversations`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  get: (orgSlug: string, conversationId: string) =>
    apiRequest<PortalConversationDetailEnvelope>(
      `/portal/${orgSlug}/conversations/${conversationId}`
    ),

  sendMessage: (orgSlug: string, conversationId: string, content: string) =>
    apiRequest<ConversationTurnOut>(
      `/portal/${orgSlug}/conversations/${conversationId}/messages`,
      {
        method: "POST",
        body: JSON.stringify({ content }),
      }
    ),

  escalate: (orgSlug: string, conversationId: string, reason?: string) =>
    apiRequest<{ id: string; conversation_id: string; status: string }>(
      `/portal/${orgSlug}/conversations/${conversationId}/escalate`,
      {
        method: "POST",
        body: JSON.stringify({ reason: reason ?? "customer_requested" }),
      }
    ),

  adminList: (
    orgId: string,
    params: { status?: string; assignedToMe?: boolean; limit?: number; offset?: number } = {}
  ) => {
    const search = new URLSearchParams();
    if (params.status) {
      search.set("status", params.status);
    }
    if (params.assignedToMe) {
      search.set("assigned_to_me", "true");
    }
    search.set("limit", String(params.limit ?? 50));
    search.set("offset", String(params.offset ?? 0));
    return apiRequest<AdminConversationListOut>(
      `/organizations/${orgId}/conversations?${search.toString()}`
    );
  },

  adminGet: (orgId: string, conversationId: string) =>
    apiRequest<AdminConversationDetailEnvelope>(
      `/organizations/${orgId}/conversations/${conversationId}`
    ),

  adminUpdate: (orgId: string, conversationId: string, payload: ConversationUpdateRequest) =>
    apiRequest<AdminConversationDetailEnvelope>(
      `/organizations/${orgId}/conversations/${conversationId}`,
      { method: "PATCH", body: JSON.stringify(payload) }
    ),

  adminReply: (orgId: string, conversationId: string, content: string) =>
    apiRequest<MessageOut>(
      `/organizations/${orgId}/conversations/${conversationId}/messages`,
      { method: "POST", body: JSON.stringify({ content }) }
    ),
};
