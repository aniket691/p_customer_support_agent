import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Button } from "../../components/ui/Button";
import { VoiceMode } from "../../components/voice/VoiceMode";
import { useAuth } from "../../hooks/useAuth";
import { conversationService } from "../../services/conversationService";
import type {
  MessageOut,
  PortalConversationDetailEnvelope,
  PortalConversationOut,
} from "../../types/api";

const STATUS_STYLES: Record<string, string> = {
  open: "border-slate-600 bg-slate-800 text-slate-300",
  ai_handling: "border-sky-500/30 bg-sky-500/10 text-sky-300",
  waiting_approval: "border-amber-500/30 bg-amber-500/10 text-amber-300",
  escalated: "border-rose-500/30 bg-rose-500/10 text-rose-300",
  resolved: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  closed: "border-slate-600 bg-slate-800 text-slate-400",
};

function StatusChip({ status }: { status: string }) {
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium capitalize ${
        STATUS_STYLES[status] ?? STATUS_STYLES.open
      }`}
    >
      {status.replace(/_/g, " ")}
    </span>
  );
}

function formatTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function MessageBubble({ message }: { message: MessageOut }) {
  const isCustomer = message.sender_type === "customer";
  const isSystem = message.sender_type === "system";
  const metadata = message.metadata ?? {};
  const intent = typeof metadata.intent === "string" ? metadata.intent : null;
  const confidence =
    typeof metadata.confidence === "number" ? Math.round(metadata.confidence * 100) : null;
  const resolved = metadata.resolved === true;

  const alignment = isCustomer ? "items-end" : "items-start";
  const bubble = isCustomer
    ? "bg-indigo-600 text-white"
    : isSystem
      ? "bg-slate-800 text-slate-300"
      : "bg-slate-800 text-slate-100";

  return (
    <div className={`flex flex-col gap-1 ${alignment}`}>
      <span className="px-1 text-[11px] uppercase tracking-wide text-slate-500">
        {message.sender_type.replace(/_/g, " ")} · {formatTime(message.created_at)}
      </span>
      <div className={`max-w-[85%] whitespace-pre-wrap rounded-2xl px-4 py-2.5 text-sm ${bubble}`}>
        {message.content}
      </div>
      {!isCustomer && intent ? (
        <span className="px-1 text-[11px] text-slate-500">
          intent: {intent}
          {confidence !== null ? ` · confidence ${confidence}%` : ""}
          {resolved ? " · verified resolved" : ""}
        </span>
      ) : null}
      {!isCustomer && message.citations?.length ? (
        <div className="max-w-[85%] space-y-1 px-1">
          <p className="text-[11px] font-medium uppercase tracking-wide text-slate-500">
            Sources
          </p>
          {message.citations.map((citation) => (
            <div
              key={citation.chunk_id || citation.document_id}
              className="rounded-md border border-slate-800 bg-slate-950/60 px-2 py-1.5"
            >
              <p className="text-[11px] font-medium text-slate-300">{citation.title}</p>
              <p className="text-[11px] text-slate-500">{citation.snippet}</p>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}

function ConversationRow({
  conversation,
  active,
  onSelect,
}: {
  conversation: PortalConversationOut;
  active: boolean;
  onSelect: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onSelect}
      className={`w-full rounded-lg border p-3 text-left transition-colors ${
        active
          ? "border-indigo-500/50 bg-indigo-500/10"
          : "border-slate-800 bg-slate-900/40 hover:border-slate-700 hover:bg-slate-800/60"
      }`}
    >
      <div className="flex items-center justify-between gap-2">
        <p className="truncate text-sm font-medium text-slate-100">
          {conversation.subject || "Untitled conversation"}
        </p>
        <StatusChip status={conversation.status} />
      </div>
      <p className="mt-1 text-[11px] text-slate-500">
        {conversation.last_message_at
          ? `Last message ${formatTime(conversation.last_message_at)}`
          : "No messages yet"}
      </p>
    </button>
  );
}

export function ChatPage() {
  const { activeOrg } = useAuth();
  const orgSlug = activeOrg?.organization_slug ?? null;

  const [conversations, setConversations] = useState<PortalConversationOut[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<PortalConversationDetailEnvelope | null>(null);
  const [draft, setDraft] = useState("");
  const [isLoadingList, setIsLoadingList] = useState(false);
  const [isLoadingDetail, setIsLoadingDetail] = useState(false);
  const [isSending, setIsSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const loadConversations = useCallback(async () => {
    if (!orgSlug) return;
    setIsLoadingList(true);
    try {
      const data = await conversationService.list(orgSlug);
      setConversations(data.items);
      setSelectedId((current) => {
        if (current && data.items.some((item) => item.id === current)) return current;
        return data.items[0]?.id ?? null;
      });
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load conversations.");
    } finally {
      setIsLoadingList(false);
    }
  }, [orgSlug]);

  const loadDetail = useCallback(
    async (conversationId: string) => {
      if (!orgSlug) return;
      setIsLoadingDetail(true);
      try {
        const data = await conversationService.get(orgSlug, conversationId);
        setDetail(data);
        setError(null);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Could not load this conversation.");
      } finally {
        setIsLoadingDetail(false);
      }
    },
    [orgSlug]
  );

  useEffect(() => {
    setSelectedId(null);
    setDetail(null);
    setConversations([]);
    void loadConversations();
  }, [loadConversations]);

  useEffect(() => {
    if (selectedId) {
      void loadDetail(selectedId);
    } else {
      setDetail(null);
    }
  }, [selectedId, loadDetail]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [detail?.messages.length, isSending]);

  const handleNewConversation = async () => {
    if (!orgSlug) return;
    try {
      const created = await conversationService.create(orgSlug, {
        subject: "Support request",
      });
      setSelectedId(created.id);
      await loadConversations();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not start a conversation.");
    }
  };

  const sendContent = useCallback(
    async (content: string): Promise<string | null> => {
      if (!orgSlug) return null;
      let conversationId = selectedId;
      if (!conversationId) {
        const created = await conversationService.create(orgSlug, {
          subject: content.slice(0, 120),
        });
        conversationId = created.id;
        setSelectedId(created.id);
      }

      const turn = await conversationService.sendMessage(orgSlug, conversationId, content);
      await Promise.all([loadDetail(conversationId), loadConversations()]);
      return turn.ai_message?.content ?? null;
    },
    [loadConversations, loadDetail, orgSlug, selectedId]
  );

  const transcribeAudio = useCallback(
    (audio: Blob) => {
      if (!orgSlug) {
        return Promise.reject(new Error("No active organization."));
      }
      return conversationService.transcribe(orgSlug, audio);
    },
    [orgSlug]
  );

  const handleSend = async () => {
    const content = draft.trim();
    if (!content || !orgSlug || isSending) return;

    setIsSending(true);
    setError(null);
    try {
      await sendContent(content);
      setDraft("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "The agent could not reply.");
      if (selectedId) {
        await loadDetail(selectedId);
      }
    } finally {
      setIsSending(false);
    }
  };

  const handleEscalate = async () => {
    if (!orgSlug || !selectedId) return;
    try {
      await conversationService.escalate(orgSlug, selectedId);
      await Promise.all([loadDetail(selectedId), loadConversations()]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not escalate.");
    }
  };

  if (!activeOrg || !orgSlug) {
    return (
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-8 text-center">
        <h1 className="text-xl font-semibold text-white">No active organization</h1>
        <p className="mt-2 text-sm text-slate-400">
          Create or join an organization before starting a customer conversation.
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

  const messages = detail?.messages ?? [];
  const conversation = detail?.conversation ?? null;

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">Support chat</h1>
          <p className="mt-1 text-sm text-slate-400">
            Talking to the AI agent for <span className="text-slate-200">{activeOrg.organization_name}</span>.
            Every reply is verified before it is marked resolved.
          </p>
        </div>
        <Button variant="secondary" onClick={() => void handleNewConversation()}>
          New conversation
        </Button>
      </div>

      {error ? (
        <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
        <aside className="space-y-2">
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
            <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
              Conversations
            </p>
            {isLoadingList ? (
              <p className="text-sm text-slate-400">Loading...</p>
            ) : conversations.length === 0 ? (
              <p className="text-sm text-slate-400">
                No conversations yet. Start one to message the agent.
              </p>
            ) : (
              <div className="space-y-2">
                {conversations.map((item) => (
                  <ConversationRow
                    key={item.id}
                    conversation={item}
                    active={item.id === selectedId}
                    onSelect={() => setSelectedId(item.id)}
                  />
                ))}
              </div>
            )}
          </div>
        </aside>

        <section className="flex min-h-[560px] flex-col overflow-hidden rounded-xl border border-slate-800 bg-slate-900/70">
          <header className="flex items-center justify-between gap-3 border-b border-slate-800 px-4 py-3">
            <div className="min-w-0">
              <p className="truncate text-sm font-semibold text-slate-100">
                {conversation?.subject || "New conversation"}
              </p>
              <p className="text-[11px] text-slate-500">
                {conversation ? `Conversation ${conversation.id.slice(0, 8)}` : "Not started"}
              </p>
            </div>
            {conversation ? (
              <div className="flex items-center gap-2">
                <StatusChip status={conversation.status} />
                {conversation.status !== "escalated" ? (
                  <Button variant="ghost" onClick={() => void handleEscalate()}>
                    Escalate
                  </Button>
                ) : null}
              </div>
            ) : null}
          </header>

          <div className="flex-1 space-y-4 overflow-y-auto px-4 py-5">
            {isLoadingDetail ? (
              <p className="text-sm text-slate-400">Loading messages...</p>
            ) : messages.length === 0 ? (
              <div className="flex h-full flex-col items-center justify-center text-center">
                <p className="text-sm font-medium text-slate-200">Send your first message</p>
                <p className="mt-1 max-w-sm text-xs text-slate-500">
                  The agent detects intent, plans a response, and verifies it before replying.
                  Nothing is marked resolved unless verification passes.
                </p>
              </div>
            ) : (
              messages.map((message) => <MessageBubble key={message.id} message={message} />)
            )}
            {isSending ? (
              <div className="flex items-center gap-2 text-xs text-slate-400">
                <span className="h-2 w-2 animate-pulse rounded-full bg-indigo-400" />
                Agent is thinking...
              </div>
            ) : null}
            <div ref={bottomRef} />
          </div>

          <footer className="border-t border-slate-800 p-3">
            {conversation?.status !== "escalated" ? (
              <VoiceMode
                onUtterance={sendContent}
                transcribe={transcribeAudio}
                className="mb-3"
              />
            ) : null}
            <div className="flex items-end gap-2">
              <textarea
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault();
                    void handleSend();
                  }
                }}
                rows={2}
                placeholder="Describe your issue..."
                className="min-h-[52px] flex-1 resize-none rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
              <Button
                onClick={() => void handleSend()}
                isLoading={isSending}
                disabled={!draft.trim()}
              >
                Send
              </Button>
            </div>
            <p className="mt-2 text-[11px] text-slate-500">
              Enter sends · Shift+Enter adds a new line
            </p>
          </footer>
        </section>
      </div>
    </div>
  );
}
