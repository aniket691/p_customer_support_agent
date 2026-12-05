import { supportApiRequest } from "../lib/supportApiClient";
import type {
  ConversationTurnOut,
  CustomerAuthResponse,
  CustomerMeOut,
  FeedbackResponse,
  PortalConversationDetailEnvelope,
  PortalConversationListOut,
  PortalConversationOut,
  SupportOrgOut,
  TranscriptionOut,
} from "../types/api";

function voiceForm(audio: Blob): FormData {
  const form = new FormData();
  form.append("file", audio, "voice.webm");
  return form;
}

export const supportService = {
  getOrganization: (orgSlug: string) =>
    supportApiRequest<SupportOrgOut>(`/support/${orgSlug}`),

  register: (
    orgSlug: string,
    payload: { email: string; password: string; name: string }
  ) =>
    supportApiRequest<CustomerAuthResponse>(`/support/${orgSlug}/auth/register`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  login: (orgSlug: string, payload: { email: string; password: string }) =>
    supportApiRequest<CustomerAuthResponse>(`/support/${orgSlug}/auth/login`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  me: (orgSlug: string, token: string) =>
    supportApiRequest<CustomerMeOut>(`/support/${orgSlug}/auth/me`, {}, token),

  listTickets: (orgSlug: string, token: string, limit = 50, offset = 0) =>
    supportApiRequest<PortalConversationListOut>(
      `/support/${orgSlug}/conversations?limit=${limit}&offset=${offset}`,
      {},
      token
    ),

  createTicket: (
    orgSlug: string,
    token: string,
    payload: { subject?: string; initial_message?: string }
  ) =>
    supportApiRequest<PortalConversationOut>(`/support/${orgSlug}/conversations`, {
      method: "POST",
      body: JSON.stringify(payload),
    }, token),

  getTicket: (orgSlug: string, token: string, ticketId: string) =>
    supportApiRequest<PortalConversationDetailEnvelope>(
      `/support/${orgSlug}/conversations/${ticketId}`,
      {},
      token
    ),

  sendMessage: (orgSlug: string, token: string, ticketId: string, content: string) =>
    supportApiRequest<ConversationTurnOut>(
      `/support/${orgSlug}/conversations/${ticketId}/messages`,
      { method: "POST", body: JSON.stringify({ content }) },
      token
    ),

  transcribe: async (orgSlug: string, token: string, audio: Blob): Promise<string> => {
    const result = await supportApiRequest<TranscriptionOut>(
      `/support/${orgSlug}/voice/transcribe`,
      { method: "POST", body: voiceForm(audio) },
      token
    );
    return result.text;
  },

  escalate: (
    orgSlug: string,
    token: string,
    ticketId: string,
    reasonDetail?: string
  ) =>
    supportApiRequest<{ id: string; conversation_id: string; status: string }>(
      `/support/${orgSlug}/conversations/${ticketId}/escalate`,
      {
        method: "POST",
        body: JSON.stringify({
          reason: "customer_requested",
          reason_detail: reasonDetail ?? "Customer requested a human agent",
        }),
      },
      token
    ),

  submitFeedback: (
    orgSlug: string,
    token: string,
    ticketId: string,
    payload: { rating: number; resolved_issue: boolean; comment?: string }
  ) =>
    supportApiRequest<FeedbackResponse>(
      `/support/${orgSlug}/conversations/${ticketId}/feedback`,
      { method: "POST", body: JSON.stringify(payload) },
      token
    ),
};
