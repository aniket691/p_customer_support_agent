import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Link, Navigate, useParams } from "react-router-dom";
import { MessageBubble } from "../../components/chat/MessageBubble";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { PriorityChip, TicketStatusChip } from "../../components/ui/TicketStatusChip";
import { VoiceMode } from "../../components/voice/VoiceMode";
import { useSupportAuth } from "../../hooks/useSupportAuth";
import { ApiClientError } from "../../lib/apiClient";
import { formatDateTime } from "../../lib/format";
import { supportService } from "../../services/supportService";
import type { PortalConversationDetailEnvelope } from "../../types/api";

function ChevronLeftIcon() {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2.5}
      strokeLinecap="round"
      strokeLinejoin="round"
      className="h-[22px] w-[22px]"
    >
      <path d="m15 18-6-6 6-6" />
    </svg>
  );
}

function FeedbackForm({ ticketId }: { ticketId: string }) {
  const { orgSlug, token } = useSupportAuth();
  const [rating, setRating] = useState(5);
  const [resolved, setResolved] = useState(true);
  const [comment, setComment] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (!token || isSubmitting) {
      return;
    }
    setIsSubmitting(true);
    setError(null);
    try {
      await supportService.submitFeedback(orgSlug, token, ticketId, {
        rating,
        resolved_issue: resolved,
        comment: comment.trim() || undefined,
      });
      setSubmitted(true);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Could not submit feedback.");
    } finally {
      setIsSubmitting(false);
    }
  };

  if (submitted) {
    return <p className="text-sm text-emerald-300">Thanks — your feedback was recorded.</p>;
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-3">
      {error ? (
        <div
          role="alert"
          className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-sm text-rose-300"
        >
          {error}
        </div>
      ) : null}
      <div className="flex flex-wrap items-center gap-3">
        <label htmlFor="feedback-rating" className="text-sm text-slate-300">
          Rating
        </label>
        <select
          id="feedback-rating"
          value={rating}
          onChange={(event) => setRating(Number(event.target.value))}
          className="rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-sm text-slate-100"
        >
          {[5, 4, 3, 2, 1].map((value) => (
            <option key={value} value={value}>
              {value} / 5
            </option>
          ))}
        </select>
        <label className="flex items-center gap-2 text-sm text-slate-300">
          <input
            type="checkbox"
            checked={resolved}
            onChange={(event) => setResolved(event.target.checked)}
          />
          Issue resolved
        </label>
      </div>
      <textarea
        value={comment}
        onChange={(event) => setComment(event.target.value)}
        rows={2}
        maxLength={1000}
        placeholder="Anything else we should know?"
        className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500"
      />
      <Button type="submit" variant="secondary" isLoading={isSubmitting}>
        Send feedback
      </Button>
    </form>
  );
}

export function SupportTicketPage() {
  const { orgSlug, token, isAuthenticated, isLoading: isAuthLoading } = useSupportAuth();
  const { ticketId } = useParams<{ ticketId: string }>();
  const [detail, setDetail] = useState<PortalConversationDetailEnvelope | null>(null);
  const [draft, setDraft] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isSending, setIsSending] = useState(false);
  const [isEscalating, setIsEscalating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const load = useCallback(
    async (silent = false) => {
      if (!ticketId || !token) {
        return;
      }
      if (!silent) {
        setIsLoading(true);
      }
      try {
        const data = await supportService.getTicket(orgSlug, token, ticketId);
        setDetail(data);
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
    [orgSlug, token, ticketId]
  );

  const sendContent = useCallback(
    async (content: string): Promise<string | null> => {
      if (!token || !ticketId) return null;
      const turn = await supportService.sendMessage(orgSlug, token, ticketId, content);
      await load(true);
      return turn.ai_message?.content ?? null;
    },
    [load, orgSlug, ticketId, token]
  );

  const transcribeAudio = useCallback(
    (audio: Blob) => {
      if (!token) {
        return Promise.reject(new Error("Sign in to use voice mode."));
      }
      return supportService.transcribe(orgSlug, token, audio);
    },
    [orgSlug, token]
  );

  useEffect(() => {
    void load();
  }, [load]);

  // Human replies can arrive while the customer keeps the page open.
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

  const handleSend = async (event: FormEvent) => {
    event.preventDefault();
    if (!token || !ticketId || !draft.trim() || isSending) {
      return;
    }
    setIsSending(true);
    setError(null);
    try {
      await sendContent(draft.trim());
      setDraft("");
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Could not send your message.");
    } finally {
      setIsSending(false);
    }
  };

  const handleEscalate = async () => {
    if (!token || !ticketId || isEscalating) {
      return;
    }
    setIsEscalating(true);
    setError(null);
    try {
      await supportService.escalate(orgSlug, token, ticketId);
      await load(true);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Could not reach a human agent.");
    } finally {
      setIsEscalating(false);
    }
  };

  if (isAuthLoading) {
    return (
      <div className="flex min-h-[40vh] items-center justify-center text-sm text-slate-400">
        Restoring your support session...
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to={`/support/${orgSlug}`} replace />;
  }

  if (isLoading && !detail) {
    return <p className="text-sm text-slate-400">Loading ticket...</p>;
  }

  if (!detail) {
    return (
      <div className="space-y-3">
        <p className="text-sm text-rose-300">{error ?? "Ticket not found."}</p>
        <Link to={`/support/${orgSlug}`} className="text-sm text-indigo-400 hover:text-indigo-300">
          Back to your tickets
        </Link>
      </div>
    );
  }

  const conversation = detail.conversation;
  const isHumanHandling = conversation.status === "escalated";
  const isClosed = conversation.status === "closed";
  const canEscalate = !["escalated", "resolved", "closed"].includes(conversation.status);
  const showFeedback = ["resolved", "closed"].includes(conversation.status);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <Link
            to={`/support/${orgSlug}`}
            aria-label="Back to your tickets"
            title="Back to your tickets"
            className="inline-flex items-center rounded-md text-white transition-colors hover:text-gray-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400"
          >
            <ChevronLeftIcon />
          </Link>
          <h1 className="mt-1 text-xl font-bold tracking-tight text-white">
            {conversation.subject || "Untitled ticket"}
          </h1>
          <p className="mt-1 text-xs text-slate-500">
            {conversation.ticket_ref} · opened {formatDateTime(conversation.created_at)}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <PriorityChip priority={conversation.priority} />
          <TicketStatusChip status={conversation.status} />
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

      {isHumanHandling ? (
        <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-sm text-rose-200">
          A human support agent is handling this ticket. The AI assistant is paused so you can talk
          directly with the team.
        </div>
      ) : null}

      <Card className="space-y-4">
        <div className="max-h-[55vh] space-y-4 overflow-y-auto pr-1">
          {messages.length === 0 ? (
            <p className="text-sm text-slate-400">
              No messages yet. Tell us what you need help with below.
            </p>
          ) : (
            messages.map((message) => <MessageBubble key={message.id} message={message} />)
          )}
          <div ref={bottomRef} />
        </div>

        {isClosed ? (
          <p className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-slate-400">
            This ticket is closed. Open a new ticket if you need more help.
          </p>
        ) : (
          <>
            {!isHumanHandling ? (
              <VoiceMode onUtterance={sendContent} transcribe={transcribeAudio} />
            ) : null}
            <form onSubmit={handleSend} className="space-y-2">
              <textarea
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                rows={3}
                maxLength={5000}
                placeholder={isHumanHandling ? "Reply to the support agent..." : "Message the AI assistant..."}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-[11px] text-slate-500">
                  {isHumanHandling
                    ? "Your reply goes straight to the human agent."
                    : "The AI assistant replies instantly; escalate anytime."}
                </span>
                <div className="flex items-center gap-2">
                  {canEscalate ? (
                    <Button
                      type="button"
                      variant="secondary"
                      onClick={handleEscalate}
                      isLoading={isEscalating}
                    >
                      Talk to a human
                    </Button>
                  ) : null}
                  <Button type="submit" isLoading={isSending} disabled={!draft.trim()}>
                    Send
                  </Button>
                </div>
              </div>
            </form>
          </>
        )}
      </Card>

      {showFeedback ? (
        <Card title="How did we do?">
          <FeedbackForm ticketId={conversation.id} />
        </Card>
      ) : null}
    </div>
  );
}
