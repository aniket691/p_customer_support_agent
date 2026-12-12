import { Link, Outlet, Route, Routes } from "react-router-dom";
import { AppLayout } from "../components/layout/AppLayout";
import { ProtectedRoute } from "../components/layout/ProtectedRoute";
import { Card } from "../components/ui/Card";
import { StatusBadge } from "../components/ui/StatusBadge";
import { LoginPage } from "../features/auth/LoginPage";
import { RegisterPage } from "../features/auth/RegisterPage";
import { ChatPage } from "../features/conversations/ChatPage";
import { FormProfilesPage } from "../features/forms/FormProfilesPage";
import { InboxPage } from "../features/inbox/InboxPage";
import { InboxTicketPage } from "../features/inbox/InboxTicketPage";
import { KnowledgeBasePage } from "../features/knowledge/KnowledgeBasePage";
import { CreateOrganizationPage } from "../features/organizations/CreateOrganizationPage";
import { DashboardPage } from "../features/organizations/DashboardPage";
import { OrganizationMembersPage } from "../features/organizations/OrganizationMembersPage";
import { OrganizationSettingsPage } from "../features/organizations/OrganizationSettingsPage";
import { SupportHomePage } from "../features/support/SupportHomePage";
import { SupportPortalLayout } from "../features/support/SupportPortalLayout";
import { SupportTicketPage } from "../features/support/SupportTicketPage";
import { ToolsPage } from "../features/tools/ToolsPage";
import { useHealthQuery } from "../hooks/useHealthQuery";

function HomePage() {
  const { data, isLoading, isError } = useHealthQuery();

  const status = isLoading ? "loading" : isError ? "offline" : "online";
  const label = isLoading
    ? "Checking API..."
    : isError
      ? "API Unreachable"
      : `API Status: ${data?.status ?? "ok"}`;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">
            Autonomous AI Customer Support Platform
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            Multi-tenant AI customer support with grounded RAG, controlled tools, and human
            approvals.
          </p>
        </div>
        <StatusBadge status={status} label={label} />
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <Card title="Multi-Tenant Core">
          <p className="text-sm text-slate-300">
            Strict organization-level isolation across conversations, knowledge chunks, tools, and
            audit logs.
          </p>
        </Card>
        <Card title="LangGraph Agent Runtime">
          <p className="text-sm text-slate-300">
            Stateful intent detection, planning, hybrid RAG retrieval, verification, and recovery.
          </p>
        </Card>
        <Card title="Human-in-the-Loop">
          <p className="text-sm text-slate-300">
            Deterministic backend tool permissions with approval gates and seamless human
            escalation.
          </p>
        </Card>
      </div>
    </div>
  );
}

function NotFoundPage() {
  return (
    <div className="mx-auto max-w-lg space-y-4 py-16 text-center">
      <p className="text-sm font-medium uppercase tracking-wide text-indigo-400">404</p>
      <h1 className="text-2xl font-bold text-white">Page not found</h1>
      <p className="text-sm text-slate-400">
        The page you are looking for does not exist or you do not have access to it.
      </p>
      <Link
        to="/"
        className="inline-flex rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500"
      >
        Back to home
      </Link>
    </div>
  );
}

function StaffLayout() {
  return (
    <AppLayout>
      <Outlet />
    </AppLayout>
  );
}

export function AppRouter() {
  return (
    <Routes>
      <Route element={<StaffLayout />}>
        <Route path="/" element={<HomePage />} />
        <Route path="/login" element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />
        <Route element={<ProtectedRoute />}>
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="/chat" element={<ChatPage />} />
          <Route path="/inbox" element={<InboxPage />} />
          <Route path="/inbox/:conversationId" element={<InboxTicketPage />} />
          <Route path="/knowledge" element={<KnowledgeBasePage />} />
          <Route path="/tools" element={<ToolsPage />} />
          <Route path="/forms" element={<FormProfilesPage />} />
          <Route path="/organizations/new" element={<CreateOrganizationPage />} />
          <Route path="/organizations/:orgId/settings" element={<OrganizationSettingsPage />} />
          <Route path="/organizations/:orgId/members" element={<OrganizationMembersPage />} />
        </Route>
      </Route>

      <Route path="/support/:orgSlug" element={<SupportPortalLayout />}>
        <Route index element={<SupportHomePage />} />
        <Route path="tickets/:ticketId" element={<SupportTicketPage />} />
      </Route>

      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
