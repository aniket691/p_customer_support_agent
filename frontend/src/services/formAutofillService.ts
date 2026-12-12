import { apiRequest } from "../lib/apiClient";

export interface FormProfile {
  id: string;
  organization_id: string;
  name: string;
  domain: string;
  field_mappings: Record<string, string>;
  is_active: boolean;
  created_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface FormProfileCreate {
  name: string;
  domain: string;
  field_mappings: Record<string, string>;
  is_active?: boolean;
}

export const formAutofillService = {
  list: (orgId: string) =>
    apiRequest<FormProfile[]>(`/organizations/${orgId}/form-profiles`),

  create: (orgId: string, payload: FormProfileCreate) =>
    apiRequest<FormProfile>(`/organizations/${orgId}/form-profiles`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  update: (orgId: string, profileId: string, payload: Partial<FormProfileCreate>) =>
    apiRequest<FormProfile>(`/organizations/${orgId}/form-profiles/${profileId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  remove: (orgId: string, profileId: string) =>
    apiRequest<void>(`/organizations/${orgId}/form-profiles/${profileId}`, {
      method: "DELETE",
    }),
};
