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

export interface TranscriptionOut {
  text: string;
  model: string;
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

export type SenderType = "customer" | "ai" | "human_agent" | "system";

export interface CitationOut {
  document_id: string;
  title: string;
  chunk_id: string;
  snippet: string;
  score: number;
}

export interface MessageOut {
  id: string;
  conversation_id: string;
  sender_type: SenderType;
  sender_id: string | null;
  content: string;
  content_type: string;
  citations: CitationOut[] | null;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface PortalConversationOut {
  id: string;
  organization_id: string;
  customer_id: string;
  ticket_ref: string;
  subject: string | null;
  channel: string;
  status: string;
  priority: string;
  last_message_at: string | null;
  created_at: string;
}

export interface PortalConversationListOut {
  items: PortalConversationOut[];
  total: number;
  limit: number;
  offset: number;
}

export interface PortalConversationDetailEnvelope {
  conversation: PortalConversationOut;
  messages: MessageOut[];
}

export interface AgentTurnOut {
  status: string;
  conversation_status: string;
  intent: string | null;
  goal: string | null;
  plan: string[];
  verification: Record<string, unknown>;
  confidence: number;
  latency_ms: number;
  resolved: boolean;
  trace: string[];
  citations: CitationOut[];
}

export interface ConversationTurnOut {
  customer_message: MessageOut;
  ai_message: MessageOut | null;
  agent_run: AgentTurnOut | null;
  ai_paused: boolean;
}

export interface SupportOrgOut {
  name: string;
  slug: string;
}

export interface CustomerOut {
  id: string;
  organization_id: string;
  email: string;
  name: string;
}

export interface CustomerMeOut extends CustomerOut {
  organization_slug: string;
}

export interface CustomerAuthResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  customer: CustomerOut;
}

export interface AdminConversationOut extends PortalConversationOut {
  customer_name: string | null;
  customer_email: string | null;
  assigned_user_id: string | null;
  last_message_preview: string | null;
}

export interface AdminConversationListOut {
  items: AdminConversationOut[];
  total: number;
  limit: number;
  offset: number;
}

export interface AdminConversationDetailEnvelope {
  conversation: AdminConversationOut;
  messages: MessageOut[];
}

export interface ConversationUpdateRequest {
  status?: string | null;
  priority?: string | null;
  assigned_user_id?: string | null;
}

export interface FeedbackResponse {
  id: string;
  conversation_id: string;
  rating: number;
  resolved_issue: boolean;
  comment: string | null;
  created_at: string;
}

export interface KnowledgeDocumentOut {
  id: string;
  organization_id: string;
  title: string;
  source_type: string;
  file_name: string | null;
  mime_type: string | null;
  file_size_bytes: number | null;
  status: string;
  error_message: string | null;
  chunk_count: number;
  uploaded_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface KnowledgeDocumentListOut {
  items: KnowledgeDocumentOut[];
  total: number;
  limit: number;
  offset: number;
}

export interface KnowledgeSearchResultOut extends CitationOut {
  content: string;
}

export interface KnowledgeSearchOut {
  results: KnowledgeSearchResultOut[];
}

export interface ToolOut {
  id: string;
  organization_id: string;
  name: string;
  slug: string;
  description: string;
  tool_type: string;
  endpoint_url: string | null;
  http_method: string | null;
  input_schema: Record<string, unknown>;
  output_schema: string | null;
  required_permission: string;
  risk_level: string;
  requires_approval: boolean;
  timeout_ms: number;
  is_enabled: boolean;
  has_auth_config: boolean;
  created_at: string;
  updated_at: string;
}

export interface ToolCreateRequest {
  name: string;
  slug: string;
  description: string;
  tool_type: string;
  endpoint_url?: string | null;
  http_method?: string | null;
  input_schema: Record<string, unknown>;
  auth_config?: { headers: Record<string, string> } | null;
  risk_level: string;
  requires_approval: boolean;
  timeout_ms: number;
}

export interface ToolUpdateRequest {
  name?: string;
  description?: string;
  endpoint_url?: string;
  http_method?: string;
  input_schema?: Record<string, unknown>;
  auth_config?: { headers: Record<string, string> } | null;
  risk_level?: string;
  requires_approval?: boolean;
  timeout_ms?: number;
  is_enabled?: boolean;
}

export interface ToolTestResult {
  success: boolean;
  status: string;
  output_payload: unknown;
  duration_ms: number;
  error: string | null;
  requires_approval: boolean;
  approval_id: string | null;
}

export interface ApprovalRequestOut {
  approval_id: string;
  status: string;
  tool_slug: string;
  risk_level: string;
  payload_preview: Record<string, unknown>;
  created_at: string;
  reviewed_by: string | null;
  review_note: string | null;
  reviewed_at: string | null;
}

export interface AnalyticsOverview {
  total_conversations: number;
  ai_resolved_count: number;
  ai_resolution_rate: number;
  escalation_count: number;
  escalation_rate: number;
  avg_agent_latency_ms: number;
  avg_csat_rating: number;
  pending_approvals: number;
}

export interface TopIntent {
  intent: string;
  count: number;
}

export interface DailyVolumePoint {
  date: string;
  count: number;
}

export interface AgentPerformance {
  runs_by_status: Record<string, number>;
  top_intents: TopIntent[];
  avg_confidence: number;
  tool_success_rate: number;
  daily_volume: DailyVolumePoint[];
}

export interface AuditLogEntry {
  id: string;
  actor_type: string;
  actor_id: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  details: Record<string, unknown> | null;
  ip_address: string | null;
  created_at: string;
}

export interface AuditLogList {
  items: AuditLogEntry[];
  total: number;
  limit: number;
  offset: number;
}
