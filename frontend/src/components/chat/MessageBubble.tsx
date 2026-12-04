import { formatDateTime } from "../../lib/format";
import type { MessageOut } from "../../types/api";

export function MessageBubble({ message }: { message: MessageOut }) {
  const isCustomer = message.sender_type === "customer";
  const isSystem = message.sender_type === "system";
  const isHuman = message.sender_type === "human_agent";

  const alignment = isCustomer ? "items-end" : "items-start";
  const bubble = isCustomer
    ? "bg-indigo-600 text-white"
    : isHuman
      ? "border border-emerald-500/30 bg-emerald-500/10 text-emerald-50"
      : isSystem
        ? "bg-slate-800 text-slate-300"
        : "bg-slate-800 text-slate-100";

  return (
    <div className={`flex flex-col gap-1 ${alignment}`}>
      <span className="px-1 text-[11px] uppercase tracking-wide text-slate-500">
        {isHuman ? "human agent" : message.sender_type.replace(/_/g, " ")} ·{" "}
        {formatDateTime(message.created_at)}
      </span>
      <div
        className={`max-w-[85%] whitespace-pre-wrap rounded-2xl px-4 py-2.5 text-sm ${bubble}`}
      >
        {message.content}
      </div>
      {!isCustomer && message.citations?.length ? (
        <div className="max-w-[85%] space-y-1 px-1">
          <p className="text-[11px] font-medium uppercase tracking-wide text-slate-500">Sources</p>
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
