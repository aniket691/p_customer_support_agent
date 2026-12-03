import type { ReactNode } from "react";

interface CardProps {
  title?: string;
  children: ReactNode;
  className?: string;
}

export function Card({ title, children, className = "" }: CardProps) {
  return (
    <section
      className={`rounded-xl border border-slate-800 bg-slate-900/70 p-6 shadow-sm ${className}`}
    >
      {title ? <h2 className="mb-3 text-lg font-semibold text-slate-100">{title}</h2> : null}
      {children}
    </section>
  );
}
