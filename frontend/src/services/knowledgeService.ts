import { apiRequest } from "../lib/apiClient";
import type {
  KnowledgeDocumentListOut,
  KnowledgeDocumentOut,
  KnowledgeSearchOut,
} from "../types/api";

export const knowledgeService = {
  list: (orgId: string, limit = 50, offset = 0) =>
    apiRequest<KnowledgeDocumentListOut>(
      `/organizations/${orgId}/documents?limit=${limit}&offset=${offset}`
    ),

  create: (orgId: string, payload: { title: string; content: string }) =>
    apiRequest<KnowledgeDocumentOut>(`/organizations/${orgId}/documents`, {
      method: "POST",
      body: JSON.stringify({ ...payload, source_type: "manual" }),
    }),

  upload: (orgId: string, file: File, title?: string) => {
    const form = new FormData();
    form.append("file", file);
    if (title?.trim()) {
      form.append("title", title.trim());
    }
    return apiRequest<KnowledgeDocumentOut>(`/organizations/${orgId}/documents/upload`, {
      method: "POST",
      body: form,
    });
  },

  remove: (orgId: string, documentId: string) =>
    apiRequest<void>(`/organizations/${orgId}/documents/${documentId}`, {
      method: "DELETE",
    }),

  search: (orgId: string, query: string, topK = 5) =>
    apiRequest<KnowledgeSearchOut>(`/organizations/${orgId}/knowledge/search`, {
      method: "POST",
      body: JSON.stringify({ query, top_k: topK }),
    }),
};
