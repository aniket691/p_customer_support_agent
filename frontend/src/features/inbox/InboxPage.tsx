import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Card } from "../../components/ui/Card";
import { PriorityChip, TicketStatusChip } from "../../components/ui/TicketStatusChip";
import { useAuth } from "../../hooks/useAuth";
import { ApiClientError } from "../../lib/apiClient";
import { formatDateTime } from "../../lib/format";
import { conversationService } from "../../services/conversationService";
import type { AdminConversationListOut } from "../../types/api";

const STATUS_OPTIONS = [
  { value: "", label: "All statuses" },
  { value: "open", label: "Open" },
  { value: "ai_handling", label: "AI handling" },
  { value: "waiting_approval", label: "Waiting approval" },
  { value: "escalated", label: "Human handling" },
  { value: "resolved", label: "Resolved" },
  { value: "closed", label: "Closed" },
];

export function InboxPage() {
  const { activeOrg } = useAuth();
  const orgId = activeOrg?.organization_id ?? null;

  const [statusFilter, setStatusFilter] = useState("");
  const [assignedToMe, setAssignedToMe] = useState(false);
  const [data, setData] = useState<AdminConversationListOut | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!orgId) {
      return;
    }
    setIsLoading(true);
    try {
      const result = await conversationService.adminList(orgId, {
        status: statusFilter || undefined,
        assignedToMe,
      });
      setData(result);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Could not load the support inbox.");
    } finally {
      setIsLoading(false);
    }
  }, [orgId, statusFilter, assignedToMe]);

  useEffect(() => {
    void load();
  }, [load]);

  if (!orgId) {
    return (
      <Card title="Support inbox">
        <p className="text-sm text-slate-400">
          Select an organization to view its support inbox.
        </p>
      </Card>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-white">Support inbox</h1>
        <p className="mt-1 text-sm text-slate-400">
          Every customer ticket for {activeOrg?.organization_name}. The AI handles new tickets
          until a customer asks for a human.
        </p>
      </div>

      <Card>
        <div className="flex flex-wrap items-center gap-3">
          <label htmlFor="inbox-status" className="text-sm text-slate-300">
            Status
          </label>
          <select
            id="inbox-status"
            value={statusFilter}
            onChange={(event) => setStatusFilter(event.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-sm text-slate-100 focus:outline-none focus:ring-2 focus:ring-indigo-500"
          >
            {STATUS_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
          <label className="flex items-center gap-2 text-sm text-slate-300">
            <input
              type="checkbox"
              checked={assignedToMe}
              onChange={(event) => setAssignedToMe(event.target.checked)}
            />
            Assigned to me
          </label>
          <button
            type="button"
            onClick={() => void load()}
            className="ml-auto text-sm font-medium text-indigo-400 hover:text-indigo-300"
          >
            Refresh
          </button>
        </div>
      </Card>

      {error ? (
        <div
          role="alert"
          className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-sm text-rose-300"
        >
          {error}
        </div>
      ) : null}

      <Card title={`Tickets (${data?.total ?? 0})`}>
        {isLoading && !data ? (
          <p className="text-sm text-slate-400">Loading tickets...</p>
        ) : !data || data.items.length === 0 ? (
          <p className="text-sm text-slate-400">No tickets match this filter.</p>
        ) : (
          <ul className="divide-y divide-slate-800">
            {data.items.map((ticket) => (
              <li key={ticket.id}>
                <Link
                  to={`/inbox/${ticket.id}`}
                  className="block py-3 transition-colors hover:bg-slate-800/40"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-slate-100">
                        {ticket.subject || "Untitled ticket"}
                      </p>
                      <p className="mt-0.5 text-[11px] text-slate-500">
                        {ticket.ticket_ref} ·{" "}
                        {ticket.customer_name ?? ticket.customer_email ?? "Unknown customer"}
                        {ticket.customer_email ? ` (${ticket.customer_email})` : ""}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <PriorityChip priority={ticket.priority} />
                      <TicketStatusChip status={ticket.status} />
                    </div>
                  </div>
                  <p className="mt-1 line-clamp-2 text-xs text-slate-400">
                    {ticket.last_message_preview ?? "No messages yet"}
                  </p>
                  <p className="mt-1 text-[11px] text-slate-500">
                    Updated {formatDateTime(ticket.last_message_at ?? ticket.created_at)}
                    {ticket.assigned_user_id ? " · assigned" : ""}
                  </p>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
