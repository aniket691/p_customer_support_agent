import { apiRequest } from "../lib/apiClient";
import type {
  ConversationTurnOut,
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
};
