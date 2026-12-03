export interface ApiErrorDetail {
  code: string;
  message: string;
  details?: unknown;
  request_id?: string | null;
}

export interface ApiErrorEnvelope {
  error: ApiErrorDetail;
}

export interface HealthResponse {
  status: string;
}

export interface ReadinessResponse {
  status: string;
  db: "up" | "down";
  redis: "up" | "down";
}

export type OrgRole = "owner" | "admin" | "agent" | "viewer";

export interface UserOut {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
}

export interface OrganizationOut {
  id: string;
  name: string;
  slug: string;
  status: string;
}

export interface OrganizationWithRoleOut extends OrganizationOut {
  role: OrgRole;
}

export interface OrganizationDetailOut extends OrganizationOut {
  settings: Record<string, unknown>;
}

export interface OrganizationDetailWithRoleOut extends OrganizationDetailOut {
  role: OrgRole;
}

export interface MembershipSummaryOut {
  organization_id: string;
  organization_name: string;
  organization_slug: string;
  role: OrgRole;
}

export interface RegisterRequest {
  email: string;
  password: string;
  full_name: string;
  organization_name: string;
}

export interface RegisterResponse {
  user: UserOut;
  organization: OrganizationWithRoleOut;
  access_token: string;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface LoginResponse {
  user: UserOut;
  organizations: OrganizationWithRoleOut[];
  access_token: string;
}

export interface RefreshResponse {
  access_token: string;
  expires_in: number;
}

export interface MeResponse {
  id: string;
  email: string;
  full_name: string;
  memberships: MembershipSummaryOut[];
}

export interface OrganizationCreateRequest {
  name: string;
  slug?: string;
}

export interface OrganizationUpdateRequest {
  name?: string;
  status?: "active" | "suspended";
  settings?: Record<string, unknown>;
}

export interface MemberOut {
  id: string;
  user_id: string;
  email: string;
  full_name: string;
  role: OrgRole;
  created_at: string;
}

export interface MemberAddRequest {
  email: string;
  role: OrgRole;
}

export interface MemberRoleUpdateRequest {
  role: OrgRole;
}
