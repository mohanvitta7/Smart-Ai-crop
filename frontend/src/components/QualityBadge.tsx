import type { ReactNode } from "react";

export type QualityStatus =
  | "LIVE"
  | "DELAYED"
  | "HISTORICAL"
  | "ESTIMATED"
  | "UNAVAILABLE"
  | "AUTH_REQUIRED";

const BADGE_STYLES: Record<string, string> = {
  LIVE: "bg-emerald-100 text-emerald-900 border-emerald-300",
  DELAYED: "bg-amber-100 text-amber-900 border-amber-300",
  HISTORICAL: "bg-sky-100 text-sky-900 border-sky-300",
  ESTIMATED: "bg-wheat-100 text-bark-600 border-wheat-500/40",
  UNAVAILABLE: "bg-gray-100 text-gray-700 border-gray-300",
  AUTH_REQUIRED: "bg-alert-100 text-alert-600 border-alert-600/30",
};

export function QualityBadge({ status, label }: { status?: string | null; label?: string }) {
  const key = (status ?? "UNAVAILABLE").toUpperCase();
  const cls = BADGE_STYLES[key] ?? BADGE_STYLES.UNAVAILABLE;
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full border px-2 py-0.5 text-[10px] font-bold tracking-wide ${cls}`}
      title={`Data quality status: ${key}`}
    >
      <span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden="true" />
      {label ?? key.replace(/_/g, " ")}
    </span>
  );
}

export function MetricTile({
  label,
  value,
  sub,
  status,
}: {
  label: string;
  value: ReactNode;
  sub?: string;
  status?: string;
}) {
  return (
    <div className="rounded-xl border border-cream-200 bg-cream-50 p-3.5 min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-1.5">
        <p className="text-xs font-medium text-forest-950/65">{label}</p>
        {status && <QualityBadge status={status} />}
      </div>
      <p className="mt-1.5 font-display text-2xl font-bold text-forest-900">{value}</p>
      {sub && <p className="mt-0.5 text-xs text-forest-950/60">{sub}</p>}
    </div>
  );
}
