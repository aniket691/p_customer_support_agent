import { apiRequest } from "../lib/apiClient";
import type {
  MemberAddRequest,
  MemberOut,
  MemberRoleUpdateRequest,
  OrganizationCreateRequest,
  OrganizationDetailOut,
  OrganizationDetailWithRoleOut,
  OrganizationUpdateRequest,
} from "../types/api";

export const organizationService = {
  list: () => apiRequest<OrganizationDetailWithRoleOut[]>("/organizations"),

  create: (payload: OrganizationCreateRequest) =>
    apiRequest<OrganizationDetailWithRoleOut>("/organizations", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  get: (orgId: string) => apiRequest<OrganizationDetailOut>(`/organizations/${orgId}`),

  update: (orgId: string, payload: OrganizationUpdateRequest) =>
    apiRequest<OrganizationDetailOut>(`/organizations/${orgId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  listMembers: (orgId: string) =>
    apiRequest<MemberOut[]>(`/organizations/${orgId}/members`),

  addMember: (orgId: string, payload: MemberAddRequest) =>
    apiRequest<MemberOut>(`/organizations/${orgId}/members`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateMemberRole: (orgId: string, memberId: string, payload: MemberRoleUpdateRequest) =>
    apiRequest<MemberOut>(`/organizations/${orgId}/members/${memberId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  removeMember: (orgId: string, memberId: string) =>
    apiRequest<void>(`/organizations/${orgId}/members/${memberId}`, {
      method: "DELETE",
    }),
};
