import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { MessageBubble } from "../../components/chat/MessageBubble";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { PriorityChip, TicketStatusChip } from "../../components/ui/TicketStatusChip";
import { useAuth } from "../../hooks/useAuth";
import { ApiClientError } from "../../lib/apiClient";
import { formatDateTime } from "../../lib/format";
import { conversationService } from "../../services/conversationService";
import type { AdminConversationDetailEnvelope } from "../../types/api";

const STATUS_OPTIONS = [
  "open",
  "ai_handling",
  "waiting_approval",
  "escalated",
  "resolved",
  "closed",
];

const PRIORITY_OPTIONS = ["low", "normal", "high", "urgent"];

export function InboxTicketPage() {
  const { activeOrg, user } = useAuth();
  const orgId = activeOrg?.organization_id ?? null;
  const { conversationId } = useParams<{ conversationId: string }>();

  const [detail, setDetail] = useState<AdminConversationDetailEnvelope | null>(null);
  const [draft, setDraft] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isSending, setIsSending] = useState(false);
  const [isUpdating, setIsUpdating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const load = useCallback(
    async (silent = false) => {
      if (!orgId || !conversationId) {
        return;
      }
      if (!silent) {
        setIsLoading(true);
      }
      try {
        const result = await conversationService.adminGet(orgId, conversationId);
        setDetail(result);
        setError(null);
      } catch (err) {
        if (!silent) {
          setError(err instanceof ApiClientError ? err.message : "Could not load this ticket.");
        }
      } finally {
        if (!silent) {
          setIsLoading(false);
        }
      }
    },
    [orgId, conversationId]
  );

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      void load(true);
    }, 8000);
    return () => window.clearInterval(timer);
  }, [load]);

  const messages = detail?.messages ?? [];

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length]);

  const handleUpdate = async (payload: {
    status?: string | null;
    priority?: string | null;
    assigned_user_id?: string | null;
  }) => {
    if (!orgId || !conversationId || isUpdating) {
      return;
    }
    setIsUpdating(true);
    setError(null);
    try {
      const result = await conversationService.adminUpdate(orgId, conversationId, payload);
      setDetail(result);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Could not update the ticket.");
    } finally {
      setIsUpdating(false);
    }
  };

  const handleReply = async (event: FormEvent) => {
    event.preventDefault();
    if (!orgId || !conversationId || !draft.trim() || isSending) {
      return;
    }
    setIsSending(true);
    setError(null);
    try {
      await conversationService.adminReply(orgId, conversationId, draft.trim());
      setDraft("");
      await load(true);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Could not send the reply.");
    } finally {
      setIsSending(false);
    }
  };

  if (!orgId) {
    return (
      <Card title="Support inbox">
        <p className="text-sm text-slate-400">Select an organization to view this ticket.</p>
      </Card>
    );
  }

  if (isLoading && !detail) {
    return <p className="text-sm text-slate-400">Loading ticket...</p>;
  }

  if (!detail) {
    return (
      <div className="space-y-3">
        <p className="text-sm text-rose-300">{error ?? "Ticket not found."}</p>
        <Link to="/inbox" className="text-sm text-indigo-400 hover:text-indigo-300">
          Back to inbox
        </Link>
      </div>
    );
  }

  const conversation = detail.conversation;
  const assignedToMe = Boolean(user && conversation.assigned_user_id === user.id);

  return (
    <div className="space-y-4">
      <div>
        <Link to="/inbox" className="text-xs font-medium text-indigo-400 hover:text-indigo-300">
          ← Back to inbox
        </Link>
        <div className="mt-1 flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="text-xl font-bold tracking-tight text-white">
              {conversation.subject || "Untitled ticket"}
            </h1>
            <p className="mt-1 text-xs text-slate-500">
              {conversation.ticket_ref} ·{" "}
              {conversation.customer_name ?? "Unknown customer"}
              {conversation.customer_email ? ` · ${conversation.customer_email}` : ""}
            </p>
          </div>
          <div className="flex items-center gap-2">
            <PriorityChip priority={conversation.priority} />
            <TicketStatusChip status={conversation.status} />
          </div>
        </div>
      </div>

      {error ? (
        <div
          role="alert"
          className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-sm text-rose-300"
        >
          {error}
        </div>
      ) : null}

      {conversation.status === "escalated" ? (
        <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-sm text-rose-200">
          AI paused — this ticket is owned by a human agent. Replying here takes the ticket over and
          keeps the assistant silent.
        </div>
      ) : null}

      <Card>
        <div className="flex flex-wrap items-center gap-4">
          <div className="flex items-center gap-2">
            <label htmlFor="ticket-status" className="text-sm text-slate-300">
              Status
            </label>
            <select
              id="ticket-status"
              value={conversation.status}
              disabled={isUpdating}
              onChange={(event) => void handleUpdate({ status: event.target.value })}
              className="rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-sm text-slate-100 focus:outline-none focus:ring-2 focus:ring-indigo-500"
            >
              {STATUS_OPTIONS.map((status) => (
                <option key={status} value={status}>
                  {status.replace(/_/g, " ")}
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center gap-2">
            <label htmlFor="ticket-priority" className="text-sm text-slate-300">
              Priority
            </label>
            <select
              id="ticket-priority"
              value={conversation.priority}
              disabled={isUpdating}
              onChange={(event) => void handleUpdate({ priority: event.target.value })}
              className="rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-sm text-slate-100 focus:outline-none focus:ring-2 focus:ring-indigo-500"
            >
              {PRIORITY_OPTIONS.map((priority) => (
                <option key={priority} value={priority}>
                  {priority}
                </option>
              ))}
            </select>
          </div>

          <div className="ml-auto flex items-center gap-2">
            <Button
              variant="secondary"
              onClick={() =>
                void handleUpdate({ assigned_user_id: assignedToMe ? null : (user?.id ?? null) })
              }
              isLoading={isUpdating}
              disabled={!user}
            >
              {assignedToMe ? "Unassign me" : "Assign to me"}
            </Button>
            {conversation.status !== "resolved" && conversation.status !== "closed" ? (
              <Button onClick={() => void handleUpdate({ status: "resolved" })} isLoading={isUpdating}>
                Resolve
              </Button>
            ) : (
              <Button
                variant="secondary"
                onClick={() => void handleUpdate({ status: "open" })}
                isLoading={isUpdating}
              >
                Reopen
              </Button>
            )}
          </div>
        </div>
      </Card>

      <Card className="space-y-4">
        <div className="max-h-[50vh] space-y-4 overflow-y-auto pr-1">
          {messages.length === 0 ? (
            <p className="text-sm text-slate-400">No messages yet.</p>
          ) : (
            messages.map((message) => <MessageBubble key={message.id} message={message} />)
          )}
          <div ref={bottomRef} />
        </div>

        <form onSubmit={handleReply} className="space-y-2">
          <textarea
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            rows={3}
            maxLength={5000}
            placeholder="Reply as a human agent..."
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500"
          />
          <div className="flex items-center justify-between gap-2">
            <span className="text-[11px] text-slate-500">
              Sending a reply pauses the AI and assigns the ticket to you.
            </span>
            <Button type="submit" isLoading={isSending} disabled={!draft.trim()}>
              Send reply
            </Button>
          </div>
        </form>
      </Card>

      <p className="text-[11px] text-slate-500">
        Created {formatDateTime(conversation.created_at)}
        {conversation.assigned_user_id
          ? ` · assigned to ${assignedToMe ? "you" : conversation.assigned_user_id}`
          : " · unassigned"}
      </p>
    </div>
  );
}
