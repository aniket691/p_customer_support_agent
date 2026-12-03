interface StatusBadgeProps {
  status: "online" | "offline" | "loading";
  label: string;
}

const badgeStyles: Record<StatusBadgeProps["status"], string> = {
  online: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  offline: "border-rose-500/30 bg-rose-500/10 text-rose-300",
  loading: "border-amber-500/30 bg-amber-500/10 text-amber-300",
};

export function StatusBadge({ status, label }: StatusBadgeProps) {
  return (
    <span
      className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium ${badgeStyles[status]}`}
    >
      <span className="h-2 w-2 rounded-full bg-current" aria-hidden="true" />
      {label}
    </span>
  );
}
