import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { useAuth } from "../../hooks/useAuth";
import { ApiClientError } from "../../lib/apiClient";
import { toolService } from "../../services/toolService";
import type { ApprovalRequestOut, ToolOut, ToolTestResult } from "../../types/api";

const DEFAULT_SCHEMA = `{
  "type": "object",
  "properties": {
    "order_id": { "type": "string" }
  },
  "required": ["order_id"],
  "additionalProperties": false
}`;

const RISK_STYLES: Record<string, string> = {
  low: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  medium: "border-amber-500/30 bg-amber-500/10 text-amber-300",
  high: "border-rose-500/30 bg-rose-500/10 text-rose-300",
};

function Chip({ label, tone }: { label: string; tone?: string }) {
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium capitalize ${
        tone ?? "border-slate-600 bg-slate-800 text-slate-300"
      }`}
    >
      {label}
    </span>
  );
}

function parseJsonObject(text: string, label: string): Record<string, unknown> {
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    throw new Error(`${label} must be valid JSON.`);
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new Error(`${label} must be a JSON object.`);
  }
  return parsed as Record<string, unknown>;
}

function ToolRow({
  tool,
  canManage,
  onToggle,
  onDelete,
  onSelect,
}: {
  tool: ToolOut;
  canManage: boolean;
  onToggle: () => void;
  onDelete: () => void;
  onSelect: () => void;
}) {
  return (
    <li className="flex flex-col gap-3 py-4 sm:flex-row sm:items-start sm:justify-between">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <p className="text-sm font-medium text-slate-100">{tool.name}</p>
          <Chip label={tool.slug} />
          <Chip label={`risk: ${tool.risk_level}`} tone={RISK_STYLES[tool.risk_level]} />
          {tool.requires_approval ? <Chip label="needs approval" /> : null}
          {!tool.is_enabled ? <Chip label="disabled" /> : null}
          {tool.has_auth_config ? <Chip label="auth headers" /> : null}
        </div>
        <p className="mt-1 text-xs text-slate-400">{tool.description}</p>
        <p className="mt-1 break-all text-[11px] text-slate-500">
          {tool.tool_type}
          {tool.endpoint_url ? ` · ${tool.http_method ?? "POST"} ${tool.endpoint_url}` : ""} ·{" "}
          {tool.timeout_ms}ms
        </p>
      </div>
      {canManage ? (
        <div className="flex shrink-0 gap-2">
          <Button variant="ghost" onClick={onSelect}>
            Test
          </Button>
          <Button variant="secondary" onClick={onToggle}>
            {tool.is_enabled ? "Disable" : "Enable"}
          </Button>
          <Button variant="ghost" onClick={onDelete}>
            Delete
          </Button>
        </div>
      ) : null}
    </li>
  );
}

export function ToolsPage() {
  const { user, activeOrg } = useAuth();
  const orgId = activeOrg?.organization_id ?? "";
  const queryClient = useQueryClient();

  const membership = user?.memberships.find((m) => m.organization_id === orgId);
  const canManage = membership?.role === "owner" || membership?.role === "admin";
  const canReview = canManage || membership?.role === "agent";

  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [description, setDescription] = useState("");
  const [toolType, setToolType] = useState("http_api");
  const [endpointUrl, setEndpointUrl] = useState("");
  const [httpMethod, setHttpMethod] = useState("POST");
  const [riskLevel, setRiskLevel] = useState("low");
  const [requiresApproval, setRequiresApproval] = useState(false);
  const [timeoutMs, setTimeoutMs] = useState(5000);
  const [inputSchemaText, setInputSchemaText] = useState(DEFAULT_SCHEMA);
  const [authHeadersText, setAuthHeadersText] = useState("");
  const [selectedToolId, setSelectedToolId] = useState("");
  const [payloadText, setPayloadText] = useState('{"order_id": "A-100"}');
  const [testResult, setTestResult] = useState<ToolTestResult | null>(null);
  const [reviewNote, setReviewNote] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);

  const {
    data: tools,
    isLoading,
    isError,
    error,
  } = useQuery({
    queryKey: ["tools", orgId],
    queryFn: () => toolService.list(orgId),
    enabled: Boolean(orgId),
  });

  const { data: approvals } = useQuery({
    queryKey: ["approvals", orgId],
    queryFn: () => toolService.listApprovals(orgId, "pending"),
    enabled: Boolean(orgId),
  });

  const invalidate = async () => {
    await queryClient.invalidateQueries({ queryKey: ["tools", orgId] });
    await queryClient.invalidateQueries({ queryKey: ["approvals", orgId] });
  };

  const createMutation = useMutation({
    mutationFn: () => {
      const inputSchema = parseJsonObject(inputSchemaText, "Input schema");
      let authConfig: { headers: Record<string, string> } | null = null;
      if (authHeadersText.trim()) {
        const headers = parseJsonObject(authHeadersText, "Auth headers");
        authConfig = { headers: headers as Record<string, string> };
      }
      return toolService.create(orgId, {
        name,
        slug,
        description,
        tool_type: toolType,
        endpoint_url: toolType === "builtin" ? null : endpointUrl,
        http_method: toolType === "builtin" ? null : httpMethod,
        input_schema: inputSchema,
        auth_config: authConfig,
        risk_level: riskLevel,
        requires_approval: requiresApproval,
        timeout_ms: timeoutMs,
      });
    },
    onSuccess: async () => {
      setActionError(null);
      setName("");
      setSlug("");
      setDescription("");
      setEndpointUrl("");
      setAuthHeadersText("");
      await invalidate();
    },
    onError: (err) => {
      setActionError(err instanceof ApiClientError ? err.message : String(err));
    },
  });

  const toggleMutation = useMutation({
    mutationFn: (tool: ToolOut) =>
      toolService.update(orgId, tool.id, { is_enabled: !tool.is_enabled }),
    onSuccess: async () => {
      setActionError(null);
      await invalidate();
    },
    onError: (err) => {
      setActionError(err instanceof ApiClientError ? err.message : "Could not update the tool.");
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (toolId: string) => toolService.remove(orgId, toolId),
    onSuccess: async () => {
      setActionError(null);
      await invalidate();
    },
    onError: (err) => {
      setActionError(err instanceof ApiClientError ? err.message : "Could not delete the tool.");
    },
  });

  const testMutation = useMutation({
    mutationFn: (toolId: string) =>
      toolService.test(orgId, toolId, parseJsonObject(payloadText, "Test payload")),
    onSuccess: async (result) => {
      setActionError(null);
      setTestResult(result);
      await invalidate();
    },
    onError: (err) => {
      setTestResult(null);
      setActionError(err instanceof ApiClientError ? err.message : String(err));
    },
  });

  const approveMutation = useMutation({
    mutationFn: (approval: ApprovalRequestOut) =>
      toolService.approve(orgId, approval.approval_id, reviewNote),
    onSuccess: async () => {
      setActionError(null);
      setReviewNote("");
      await invalidate();
    },
    onError: (err) => {
      setActionError(err instanceof ApiClientError ? err.message : "Could not approve the request.");
    },
  });

  const rejectMutation = useMutation({
    mutationFn: (approval: ApprovalRequestOut) =>
      toolService.reject(
        orgId,
        approval.approval_id,
        reviewNote.trim() || "Rejected from the admin console."
      ),
    onSuccess: async () => {
      setActionError(null);
      setReviewNote("");
      await invalidate();
    },
    onError: (err) => {
      setActionError(err instanceof ApiClientError ? err.message : "Could not reject the request.");
    },
  });

  if (!activeOrg || !orgId) {
    return (
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-8 text-center">
        <h1 className="text-xl font-semibold text-white">No active organization</h1>
        <p className="mt-2 text-sm text-slate-400">
          Create or join an organization before registering tools.
        </p>
        <Link
          to="/organizations/new"
          className="mt-4 inline-flex rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500"
        >
          Create organization
        </Link>
      </div>
    );
  }

  const items = tools ?? [];
  const activeToolId = selectedToolId || items[0]?.id || "";
  const pendingApprovals = approvals ?? [];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-white">Tools & approvals</h1>
        <p className="mt-1 text-sm text-slate-400">
          Register business tools with strict JSON schemas. High-risk actions pause for human
          approval before the backend executes them.
        </p>
      </div>

      {actionError ? (
        <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          {actionError}
        </div>
      ) : null}

      {canManage ? (
        <Card title="Register a tool">
          <div className="grid gap-3 sm:grid-cols-2">
            <input
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="Name, e.g. Refund order"
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500"
            />
            <input
              value={slug}
              onChange={(event) => setSlug(event.target.value.toLowerCase())}
              placeholder="slug, e.g. refund_order"
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500"
            />
            <input
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="What the tool does (used for tool selection)"
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500 sm:col-span-2"
            />
            <select
              value={toolType}
              onChange={(event) => setToolType(event.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:outline-none focus:ring-2 focus:ring-indigo-500"
            >
              <option value="http_api">HTTP API</option>
              <option value="webhook">Webhook</option>
              <option value="builtin">Built-in (placeholder)</option>
            </select>
            <select
              value={httpMethod}
              onChange={(event) => setHttpMethod(event.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:outline-none focus:ring-2 focus:ring-indigo-500"
            >
              {["GET", "POST", "PUT", "PATCH", "DELETE"].map((method) => (
                <option key={method} value={method}>
                  {method}
                </option>
              ))}
            </select>
            <input
              value={endpointUrl}
              onChange={(event) => setEndpointUrl(event.target.value)}
              placeholder="https://api.example.com/orders"
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500 sm:col-span-2"
            />
            <select
              value={riskLevel}
              onChange={(event) => setRiskLevel(event.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:outline-none focus:ring-2 focus:ring-indigo-500"
            >
              <option value="low">Low risk</option>
              <option value="medium">Medium risk</option>
              <option value="high">High risk</option>
            </select>
            <label className="flex items-center gap-2 text-sm text-slate-300">
              <input
                type="checkbox"
                checked={requiresApproval}
                onChange={(event) => setRequiresApproval(event.target.checked)}
                className="h-4 w-4 rounded border-slate-600 bg-slate-950"
              />
              Require human approval
            </label>
            <label className="flex items-center gap-2 text-sm text-slate-300">
              Timeout (ms)
              <input
                type="number"
                min={500}
                max={30000}
                step={500}
                value={timeoutMs}
                onChange={(event) => setTimeoutMs(Number(event.target.value))}
                className="w-28 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
            </label>
          </div>

          <div className="mt-3 grid gap-3 lg:grid-cols-2">
            <div>
              <p className="mb-1 text-xs font-medium uppercase tracking-wide text-slate-400">
                Input JSON Schema (strict object)
              </p>
              <textarea
                value={inputSchemaText}
                onChange={(event) => setInputSchemaText(event.target.value)}
                rows={9}
                spellCheck={false}
                className="w-full resize-y rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-xs text-slate-100 focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
            </div>
            <div>
              <p className="mb-1 text-xs font-medium uppercase tracking-wide text-slate-400">
                Auth headers (optional JSON, encrypted at rest)
              </p>
              <textarea
                value={authHeadersText}
                onChange={(event) => setAuthHeadersText(event.target.value)}
                rows={9}
                spellCheck={false}
                placeholder={'{"Authorization": "Bearer ..."}'}
                className="w-full resize-y rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-xs text-slate-100 placeholder:text-slate-600 focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
            </div>
          </div>

          <div className="mt-3">
            <Button
              onClick={() => void createMutation.mutateAsync()}
              isLoading={createMutation.isPending}
              disabled={!name.trim() || !slug.trim() || !description.trim()}
            >
              Register tool
            </Button>
          </div>
        </Card>
      ) : (
        <div className="rounded-lg border border-slate-800 bg-slate-900/70 px-4 py-3 text-sm text-slate-400">
          You have read-only access. Ask an owner or admin to manage tools.
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Tester">
          {items.length === 0 ? (
            <p className="text-sm text-slate-400">Register a tool to test it.</p>
          ) : (
            <div className="space-y-3">
              <select
                value={activeToolId}
                onChange={(event) => {
                  setSelectedToolId(event.target.value);
                  setTestResult(null);
                }}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:outline-none focus:ring-2 focus:ring-indigo-500"
              >
                {items.map((tool) => (
                  <option key={tool.id} value={tool.id}>
                    {tool.name} ({tool.slug})
                  </option>
                ))}
              </select>
              <textarea
                value={payloadText}
                onChange={(event) => setPayloadText(event.target.value)}
                rows={5}
                spellCheck={false}
                className="w-full resize-y rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-xs text-slate-100 focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
              <Button
                onClick={() => void testMutation.mutateAsync(activeToolId)}
                isLoading={testMutation.isPending}
                disabled={!activeToolId || !canManage}
              >
                Run test
              </Button>
              {testResult ? (
                <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <Chip label={testResult.status} />
                    <span className="text-[11px] text-slate-500">
                      {testResult.duration_ms}ms
                    </span>
                    {testResult.requires_approval ? <Chip label="awaiting approval" /> : null}
                  </div>
                  {testResult.error ? (
                    <p className="mt-2 text-xs text-rose-300">{testResult.error}</p>
                  ) : null}
                  {testResult.output_payload ? (
                    <pre className="mt-2 max-h-56 overflow-auto whitespace-pre-wrap text-[11px] text-slate-300">
                      {JSON.stringify(testResult.output_payload, null, 2)}
                    </pre>
                  ) : null}
                </div>
              ) : null}
            </div>
          )}
        </Card>

        <Card title={`Pending approvals (${pendingApprovals.length})`}>
          {pendingApprovals.length === 0 ? (
            <p className="text-sm text-slate-400">
              No pending approvals. High-risk tool calls appear here before execution.
            </p>
          ) : (
            <div className="space-y-3">
              {canReview ? (
                <input
                  value={reviewNote}
                  onChange={(event) => setReviewNote(event.target.value)}
                  placeholder="Review note (required to reject)"
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500"
                />
              ) : (
                <p className="text-xs text-slate-500">
                  You have read-only access to the approval queue.
                </p>
              )}
              <ul className="divide-y divide-slate-800">
                {pendingApprovals.map((approval) => (
                  <li key={approval.approval_id} className="py-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-sm font-medium text-slate-100">{approval.tool_slug}</p>
                      <Chip label={`risk: ${approval.risk_level}`} tone={RISK_STYLES[approval.risk_level]} />
                    </div>
                    <pre className="mt-1 max-h-24 overflow-auto whitespace-pre-wrap text-[11px] text-slate-400">
                      {JSON.stringify(approval.payload_preview, null, 2)}
                    </pre>
                    {canReview ? (
                      <div className="mt-2 flex gap-2">
                        <Button
                          onClick={() => void approveMutation.mutateAsync(approval)}
                          isLoading={approveMutation.isPending}
                        >
                          Approve & run
                        </Button>
                        <Button
                          variant="ghost"
                          onClick={() => void rejectMutation.mutateAsync(approval)}
                          isLoading={rejectMutation.isPending}
                        >
                          Reject
                        </Button>
                      </div>
                    ) : null}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </Card>
      </div>

      <Card title={`Tools (${items.length})`}>
        {isLoading ? (
          <p className="text-sm text-slate-400">Loading tools...</p>
        ) : isError ? (
          <p className="text-sm text-rose-300">
            {error instanceof ApiClientError ? error.message : "Could not load tools."}
          </p>
        ) : items.length === 0 ? (
          <p className="text-sm text-slate-400">
            No tools yet. Register a low-risk read tool first, then add approval-gated actions.
          </p>
        ) : (
          <ul className="divide-y divide-slate-800">
            {items.map((tool) => (
              <ToolRow
                key={tool.id}
                tool={tool}
                canManage={canManage}
                onToggle={() => void toggleMutation.mutateAsync(tool)}
                onDelete={() => void deleteMutation.mutateAsync(tool.id)}
                onSelect={() => {
                  setSelectedToolId(tool.id);
                  setTestResult(null);
                }}
              />
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
