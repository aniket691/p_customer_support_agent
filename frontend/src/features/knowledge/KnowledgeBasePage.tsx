import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { useAuth } from "../../hooks/useAuth";
import { ApiClientError } from "../../lib/apiClient";
import { knowledgeService } from "../../services/knowledgeService";
import type { KnowledgeSearchResultOut } from "../../types/api";

const STATUS_STYLES: Record<string, string> = {
  indexed: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  processing: "border-amber-500/30 bg-amber-500/10 text-amber-300",
  pending: "border-slate-600 bg-slate-800 text-slate-300",
  failed: "border-rose-500/30 bg-rose-500/10 text-rose-300",
};

function StatusChip({ status }: { status: string }) {
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium capitalize ${
        STATUS_STYLES[status] ?? STATUS_STYLES.pending
      }`}
    >
      {status}
    </span>
  );
}

function formatDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString([], { month: "short", day: "numeric", year: "numeric" });
}

export function KnowledgeBasePage() {
  const { user, activeOrg } = useAuth();
  const orgId = activeOrg?.organization_id ?? "";
  const queryClient = useQueryClient();

  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [uploadTitle, setUploadTitle] = useState("");
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<KnowledgeSearchResultOut[]>([]);
  const [actionError, setActionError] = useState<string | null>(null);

  const membership = user?.memberships.find((m) => m.organization_id === orgId);
  const canManage = membership?.role === "owner" || membership?.role === "admin";

  const {
    data: documents,
    isLoading,
    isError,
    error,
  } = useQuery({
    queryKey: ["knowledge-documents", orgId],
    queryFn: () => knowledgeService.list(orgId),
    enabled: Boolean(orgId),
  });

  const invalidate = () =>
    queryClient.invalidateQueries({ queryKey: ["knowledge-documents", orgId] });

  const createMutation = useMutation({
    mutationFn: () => knowledgeService.create(orgId, { title, content }),
    onSuccess: async () => {
      setActionError(null);
      setTitle("");
      setContent("");
      await invalidate();
    },
    onError: (err) => {
      setActionError(err instanceof ApiClientError ? err.message : "Could not index the document.");
    },
  });

  const uploadMutation = useMutation({
    mutationFn: () => {
      if (!file) throw new Error("Choose a file first.");
      return knowledgeService.upload(orgId, file, uploadTitle);
    },
    onSuccess: async () => {
      setActionError(null);
      setFile(null);
      setUploadTitle("");
      await invalidate();
    },
    onError: (err) => {
      setActionError(err instanceof ApiClientError ? err.message : "Could not upload the file.");
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (documentId: string) => knowledgeService.remove(orgId, documentId),
    onSuccess: async () => {
      setActionError(null);
      await invalidate();
    },
    onError: (err) => {
      setActionError(err instanceof ApiClientError ? err.message : "Could not delete the document.");
    },
  });

  const searchMutation = useMutation({
    mutationFn: () => knowledgeService.search(orgId, query),
    onSuccess: (data) => {
      setActionError(null);
      setResults(data.results);
    },
    onError: (err) => {
      setActionError(err instanceof ApiClientError ? err.message : "Search failed.");
    },
  });

  if (!activeOrg || !orgId) {
    return (
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-8 text-center">
        <h1 className="text-xl font-semibold text-white">No active organization</h1>
        <p className="mt-2 text-sm text-slate-400">
          Create or join an organization before adding knowledge.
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

  const items = documents?.items ?? [];
  const total = documents?.total ?? 0;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-white">Knowledge base</h1>
        <p className="mt-1 text-sm text-slate-400">
          Documents in {activeOrg.organization_name} are chunked, embedded, and retrieved per turn.
          The agent cites what it uses.
        </p>
      </div>

      {actionError ? (
        <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          {actionError}
        </div>
      ) : null}

      {canManage ? (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card title="Add text document">
            <div className="space-y-3">
              <input
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                placeholder="Title, e.g. Refund policy"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
              <textarea
                value={content}
                onChange={(event) => setContent(event.target.value)}
                rows={6}
                placeholder="Paste support knowledge, policies, or FAQs..."
                className="w-full resize-y rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
              <Button
                onClick={() => void createMutation.mutateAsync()}
                isLoading={createMutation.isPending}
                disabled={!title.trim() || !content.trim()}
              >
                Index document
              </Button>
            </div>
          </Card>

          <Card title="Upload text file">
            <div className="space-y-3">
              <input
                value={uploadTitle}
                onChange={(event) => setUploadTitle(event.target.value)}
                placeholder="Optional title (defaults to filename)"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
              <input
                type="file"
                accept=".txt,.md,.markdown,.csv"
                onChange={(event) => setFile(event.target.files?.[0] ?? null)}
                className="block w-full cursor-pointer rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-300 file:mr-3 file:rounded-md file:border-0 file:bg-slate-800 file:px-3 file:py-1.5 file:text-slate-100"
              />
              <Button
                variant="secondary"
                onClick={() => void uploadMutation.mutateAsync()}
                isLoading={uploadMutation.isPending}
                disabled={!file}
              >
                Upload and index
              </Button>
              <p className="text-[11px] text-slate-500">
                .txt, .md, .markdown, .csv up to 2 MB. PDF parsing comes with the worker phase.
              </p>
            </div>
          </Card>
        </div>
      ) : (
        <div className="rounded-lg border border-slate-800 bg-slate-900/70 px-4 py-3 text-sm text-slate-400">
          You have read-only access. Ask an owner or admin to add knowledge.
        </div>
      )}

      <Card title="Test retrieval">
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && query.trim()) {
                event.preventDefault();
                void searchMutation.mutateAsync();
              }
            }}
            placeholder="Ask what a customer would ask, e.g. What is the refund policy?"
            className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500"
          />
          <Button
            onClick={() => void searchMutation.mutateAsync()}
            isLoading={searchMutation.isPending}
            disabled={!query.trim()}
          >
            Search
          </Button>
        </div>

        <div className="mt-4 space-y-3">
          {searchMutation.isSuccess && results.length === 0 ? (
            <p className="text-sm text-slate-400">
              No chunks matched. Add relevant knowledge or try different wording.
            </p>
          ) : null}
          {results.map((result) => (
            <div
              key={result.chunk_id}
              className="rounded-lg border border-slate-800 bg-slate-950/60 p-3"
            >
              <div className="flex items-center justify-between gap-3">
                <p className="text-sm font-medium text-slate-100">{result.title}</p>
                <span className="text-[11px] text-slate-500">
                  score {result.score.toFixed(3)}
                </span>
              </div>
              <p className="mt-1 whitespace-pre-wrap text-xs text-slate-400">{result.content}</p>
            </div>
          ))}
        </div>
      </Card>

      <Card title={`Documents (${total})`}>
        {isLoading ? (
          <p className="text-sm text-slate-400">Loading documents...</p>
        ) : isError ? (
          <p className="text-sm text-rose-300">
            {error instanceof ApiClientError ? error.message : "Could not load documents."}
          </p>
        ) : items.length === 0 ? (
          <p className="text-sm text-slate-400">
            No knowledge yet. Add a policy or FAQ so the agent can answer with citations.
          </p>
        ) : (
          <ul className="divide-y divide-slate-800">
            {items.map((document) => (
              <li
                key={document.id}
                className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="truncate text-sm font-medium text-slate-100">{document.title}</p>
                    <StatusChip status={document.status} />
                  </div>
                  <p className="mt-1 text-xs text-slate-500">
                    {document.source_type}
                    {document.file_name ? ` · ${document.file_name}` : ""} ·{" "}
                    {document.chunk_count} chunk{document.chunk_count === 1 ? "" : "s"} ·{" "}
                    {formatDate(document.created_at)}
                  </p>
                  {document.error_message ? (
                    <p className="mt-1 text-xs text-rose-300">{document.error_message}</p>
                  ) : null}
                </div>
                {canManage ? (
                  <Button
                    variant="ghost"
                    onClick={() => void deleteMutation.mutateAsync(document.id)}
                    disabled={deleteMutation.isPending}
                  >
                    Delete
                  </Button>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
