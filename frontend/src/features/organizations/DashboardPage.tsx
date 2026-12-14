import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Card } from "../../components/ui/Card";
import { useAuth } from "../../hooks/useAuth";
import { ApiClientError } from "../../lib/apiClient";
import { formatDateTime } from "../../lib/format";
import { analyticsService } from "../../services/analyticsService";
import type { AgentPerformance, AnalyticsOverview, AuditLogList } from "../../types/api";

const RANGES = [
  { days: 7, label: "7 days" },
  { days: 30, label: "30 days" },
  { days: 90, label: "90 days" },
];

const ACTOR_TYPES = ["", "user", "customer", "system", "agent"];
const PAGE_SIZE = 10;

function startOfWindow(days: number): string {
  return new Date(Date.now() - days * 24 * 60 * 60 * 1000).toISOString();
}

function errorMessage(error: unknown): string {
  return error instanceof ApiClientError
    ? error.message
    : "Unable to load analytics right now. Please retry.";
}

function Metric({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
      <p className="text-xs font-medium uppercase tracking-wide text-slate-400">{label}</p>
      <p className="mt-2 text-2xl font-semibold text-white">{value}</p>
      {hint ? <p className="mt-1 text-xs text-slate-500">{hint}</p> : null}
    </div>
  );
}

function VolumeChart({ performance }: { performance: AgentPerformance }) {
  const points = performance.daily_volume;
  const max = Math.max(1, ...points.map((point) => point.count));
  const total = points.reduce((sum, point) => sum + point.count, 0);

  if (points.length === 0) {
    return (
      <p className="text-sm text-slate-400">
        No agent runs in this window yet. Runs appear here once a customer receives an AI reply.
      </p>
    );
  }

  return (
    <div>
      <div
        className="flex h-32 items-end gap-1"
        role="img"
        aria-label={`Agent runs per day for the selected window, ${total} total`}
      >
        {points.map((point) => (
          <div
            key={point.date}
            className="min-w-0 flex-1 rounded-t bg-indigo-500/70 hover:bg-indigo-400"
            style={{ height: `${point.count === 0 ? 2 : Math.max(6, (point.count / max) * 100)}%` }}
            title={`${point.date}: ${point.count} run${point.count === 1 ? "" : "s"}`}
          />
        ))}
      </div>
      <div className="mt-2 flex justify-between text-xs text-slate-500">
        <span>{points[0]?.date}</span>
        <span>{total} runs</span>
        <span>{points[points.length - 1]?.date}</span>
      </div>
    </div>
  );
}

function OverviewPanel({
  overview,
  isLoading,
  error,
}: {
  overview?: AnalyticsOverview;
  isLoading: boolean;
  error: unknown;
}) {
  if (isLoading) {
    return (
      <p className="text-sm text-slate-400" role="status">
        Loading analytics…
      </p>
    );
  }
  if (error || !overview) {
    return (
      <p className="text-sm text-rose-300" role="alert">
        {errorMessage(error)}
      </p>
    );
  }

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <Metric
          label="Conversations"
          value={String(overview.total_conversations)}
          hint="Tickets created in this window"
        />
        <Metric
          label="AI resolution rate"
          value={`${overview.ai_resolution_rate.toFixed(1)}%`}
          hint={`${overview.ai_resolved_count} resolved by the agent`}
        />
        <Metric
          label="Escalation rate"
          value={`${overview.escalation_rate.toFixed(1)}%`}
          hint={`${overview.escalation_count} handed to humans`}
        />
        <Metric
          label="Avg agent latency"
          value={overview.avg_agent_latency_ms > 0 ? `${Math.round(overview.avg_agent_latency_ms)} ms` : "—"}
          hint="Per completed agent turn"
        />
        <Metric
          label="Avg CSAT"
          value={overview.avg_csat_rating > 0 ? `${overview.avg_csat_rating.toFixed(1)} / 5` : "—"}
          hint="Customer feedback ratings"
        />
        <Metric
          label="Pending approvals"
          value={String(overview.pending_approvals)}
          hint="Tool calls waiting for a human"
        />
      </div>
    </div>
  );
}

function AuditLogs({ orgId }: { orgId: string }) {
  const [actionInput, setActionInput] = useState("");
  const [actionFilter, setActionFilter] = useState("");
  const [actorType, setActorType] = useState("");
  const [page, setPage] = useState(0);

  const query = useQuery<AuditLogList>({
    queryKey: ["audit-logs", orgId, actionFilter, actorType, page],
    queryFn: () =>
      analyticsService.auditLogs(orgId, {
        action: actionFilter || undefined,
        actorType: actorType || undefined,
        limit: PAGE_SIZE,
        offset: page * PAGE_SIZE,
      }),
    enabled: Boolean(orgId),
  });

  const total = query.data?.total ?? 0;
  const items = query.data?.items ?? [];
  const canGoBack = page > 0;
  const canGoForward = (page + 1) * PAGE_SIZE < total;

  const applyFilters = () => {
    setActionFilter(actionInput.trim());
    setPage(0);
  };

  return (
    <Card title="Audit log">
      <div className="mb-4 flex flex-col gap-2 sm:flex-row sm:items-center">
        <label className="sr-only" htmlFor="audit-action">
          Filter by action
        </label>
        <input
          id="audit-action"
          value={actionInput}
          onChange={(event) => setActionInput(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") {
              applyFilters();
            }
          }}
          placeholder="Filter by exact action (e.g. conversation.updated)"
          className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-200 placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500 sm:flex-1"
        />
        <select
          aria-label="Filter by actor type"
          value={actorType}
          onChange={(event) => {
            setActorType(event.target.value);
            setPage(0);
          }}
          className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-200 focus:outline-none focus:ring-2 focus:ring-indigo-500"
        >
          {ACTOR_TYPES.map((actor) => (
            <option key={actor || "all"} value={actor}>
              {actor ? actor[0].toUpperCase() + actor.slice(1) : "All actors"}
            </option>
          ))}
        </select>
        <button
          type="button"
          onClick={applyFilters}
          className="rounded-lg bg-indigo-600 px-3 py-2 text-sm font-medium text-white hover:bg-indigo-500"
        >
          Apply
        </button>
      </div>

      {query.isLoading ? (
        <p className="text-sm text-slate-400" role="status">
          Loading audit events…
        </p>
      ) : query.isError ? (
        <p className="text-sm text-rose-300" role="alert">
          {errorMessage(query.error)}
        </p>
      ) : items.length === 0 ? (
        <p className="text-sm text-slate-400">No audit events match this filter.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[560px] text-left text-sm">
            <thead className="text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="pb-2 pr-4 font-medium">When</th>
                <th className="pb-2 pr-4 font-medium">Actor</th>
                <th className="pb-2 pr-4 font-medium">Action</th>
                <th className="pb-2 font-medium">Resource</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800">
              {items.map((entry) => (
                <tr key={entry.id}>
                  <td className="py-2 pr-4 text-slate-400">{formatDateTime(entry.created_at)}</td>
                  <td className="py-2 pr-4 text-slate-300">
                    <span className="capitalize">{entry.actor_type}</span>
                  </td>
                  <td className="py-2 pr-4 font-medium text-slate-200">{entry.action}</td>
                  <td className="py-2 text-slate-400">
                    {entry.resource_type}
                    {entry.resource_id ? ` · ${entry.resource_id.slice(0, 8)}` : ""}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="mt-4 flex items-center justify-between text-sm text-slate-400">
        <span>
          {total === 0
            ? "0 events"
            : `${page * PAGE_SIZE + 1}–${Math.min((page + 1) * PAGE_SIZE, total)} of ${total}`}
        </span>
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => setPage((current) => Math.max(0, current - 1))}
            disabled={!canGoBack}
            className="rounded-lg border border-slate-700 px-3 py-1.5 text-slate-300 disabled:cursor-not-allowed disabled:opacity-40 hover:enabled:bg-slate-800"
          >
            Previous
          </button>
          <button
            type="button"
            onClick={() => setPage((current) => current + 1)}
            disabled={!canGoForward}
            className="rounded-lg border border-slate-700 px-3 py-1.5 text-slate-300 disabled:cursor-not-allowed disabled:opacity-40 hover:enabled:bg-slate-800"
          >
            Next
          </button>
        </div>
      </div>
    </Card>
  );
}

export function DashboardPage() {
  const { user, activeOrg } = useAuth();
  const [rangeDays, setRangeDays] = useState(30);
  const orgId = activeOrg?.organization_id ?? null;
  const fromDate = useMemo(() => startOfWindow(rangeDays), [rangeDays]);

  const overviewQuery = useQuery<AnalyticsOverview>({
    queryKey: ["analytics-overview", orgId, rangeDays],
    queryFn: () => analyticsService.overview(orgId as string, fromDate),
    enabled: Boolean(orgId),
  });

  const performanceQuery = useQuery<AgentPerformance>({
    queryKey: ["analytics-performance", orgId, rangeDays],
    queryFn: () => analyticsService.agentPerformance(orgId as string, fromDate),
    enabled: Boolean(orgId),
  });

  if (!orgId) {
    return (
      <Card title="No workspace selected">
        <p className="text-sm text-slate-300">
          Create or join an organization to see support analytics.
        </p>
        <Link
          to="/organizations/new"
          className="mt-4 inline-flex rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500"
        >
          Create organization
        </Link>
      </Card>
    );
  }

  const performance = performanceQuery.data;
  const role = activeOrg?.role ?? "viewer";

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">Operations console</h1>
          <p className="mt-1 text-sm text-slate-400">
            {user?.full_name} · {activeOrg?.organization_name} ({role})
          </p>
        </div>
        <div className="flex gap-1 rounded-lg border border-slate-800 bg-slate-900/70 p-1">
          {RANGES.map((range) => (
            <button
              key={range.days}
              type="button"
              aria-pressed={rangeDays === range.days}
              onClick={() => setRangeDays(range.days)}
              className={`rounded-md px-3 py-1.5 text-sm font-medium ${
                rangeDays === range.days
                  ? "bg-indigo-600 text-white"
                  : "text-slate-300 hover:bg-slate-800"
              }`}
            >
              {range.label}
            </button>
          ))}
        </div>
      </div>

      <OverviewPanel
        overview={overviewQuery.data}
        isLoading={overviewQuery.isLoading}
        error={overviewQuery.error}
      />

      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Agent volume" className="lg:col-span-2">
          {performanceQuery.isLoading ? (
            <p className="text-sm text-slate-400" role="status">
              Loading agent performance…
            </p>
          ) : performanceQuery.isError || !performance ? (
            <p className="text-sm text-rose-300" role="alert">
              {errorMessage(performanceQuery.error)}
            </p>
          ) : (
            <VolumeChart performance={performance} />
          )}
        </Card>

        <Card title="Agent quality">
          {performanceQuery.isLoading ? (
            <p className="text-sm text-slate-400" role="status">
              Loading agent quality…
            </p>
          ) : performanceQuery.isError || !performance ? (
            <p className="text-sm text-rose-300" role="alert">
              {errorMessage(performanceQuery.error)}
            </p>
          ) : (
            <dl className="space-y-3 text-sm">
              <div className="flex items-center justify-between">
                <dt className="text-slate-400">Avg confidence</dt>
                <dd className="font-medium text-slate-100">
                  {(performance.avg_confidence * 100).toFixed(0)}%
                </dd>
              </div>
              <div className="flex items-center justify-between">
                <dt className="text-slate-400">Tool success rate</dt>
                <dd className="font-medium text-slate-100">
                  {performance.tool_success_rate.toFixed(1)}%
                </dd>
              </div>
              <div className="flex items-center justify-between">
                <dt className="text-slate-400">Escalated runs</dt>
                <dd className="font-medium text-slate-100">
                  {performance.runs_by_status.escalated ?? 0}
                </dd>
              </div>
              <div className="flex items-center justify-between">
                <dt className="text-slate-400">Completed runs</dt>
                <dd className="font-medium text-slate-100">
                  {performance.runs_by_status.completed ?? 0}
                </dd>
              </div>
            </dl>
          )}
        </Card>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Link
          to="/inbox"
          className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 hover:border-indigo-500"
        >
          <p className="text-sm font-medium text-slate-200">Support inbox</p>
          <p className="mt-1 text-xs text-slate-400">Triage open and escalated tickets</p>
        </Link>
        <Link
          to="/tools"
          className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 hover:border-indigo-500"
        >
          <p className="text-sm font-medium text-slate-200">Tool approvals</p>
          <p className="mt-1 text-xs text-slate-400">
            {overviewQuery.data?.pending_approvals ?? 0} pending
          </p>
        </Link>
        <Link
          to="/knowledge"
          className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 hover:border-indigo-500"
        >
          <p className="text-sm font-medium text-slate-200">Knowledge base</p>
          <p className="mt-1 text-xs text-slate-400">Review grounding sources</p>
        </Link>
        <Link
          to={`/organizations/${orgId}/members`}
          className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 hover:border-indigo-500"
        >
          <p className="text-sm font-medium text-slate-200">Team</p>
          <p className="mt-1 text-xs text-slate-400">Manage roles and access</p>
        </Link>
      </div>

      <AuditLogs orgId={orgId} />
    </div>
  );
}
