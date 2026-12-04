const STATUS_STYLES: Record<string, string> = {
  open: "border-slate-600 bg-slate-800 text-slate-300",
  ai_handling: "border-sky-500/30 bg-sky-500/10 text-sky-300",
  waiting_approval: "border-amber-500/30 bg-amber-500/10 text-amber-300",
  escalated: "border-rose-500/30 bg-rose-500/10 text-rose-300",
  resolved: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  closed: "border-slate-600 bg-slate-800 text-slate-400",
};

const STATUS_LABELS: Record<string, string> = {
  open: "Open",
  ai_handling: "AI handling",
  waiting_approval: "Waiting approval",
  escalated: "Human handling",
  resolved: "Resolved",
  closed: "Closed",
};

export function TicketStatusChip({ status }: { status: string }) {
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium ${
        STATUS_STYLES[status] ?? STATUS_STYLES.open
      }`}
    >
      {STATUS_LABELS[status] ?? status}
    </span>
  );
}

export function PriorityChip({ priority }: { priority: string }) {
  const styles: Record<string, string> = {
    low: "border-slate-600 bg-slate-800 text-slate-400",
    normal: "border-slate-600 bg-slate-800 text-slate-300",
    high: "border-amber-500/30 bg-amber-500/10 text-amber-300",
    urgent: "border-rose-500/30 bg-rose-500/10 text-rose-300",
  };
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium capitalize ${
        styles[priority] ?? styles.normal
      }`}
    >
      {priority}
    </span>
  );
}
