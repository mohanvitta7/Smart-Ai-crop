import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { cropEmoji, cropTitle } from "../lib/cropMeta";

export const STATUS_COLOR: Record<string, string> = {
  low: "#B3382C", medium: "#2E8556", high: "#C9962B", acidic: "#C9962B", normal: "#2E8556", alkaline: "#C9962B",
};

export function StatusPill({ status, label }: { status: string; label: string }) {
  const style = status === "low" ? "bg-alert-100 text-alert-600"
    : status === "medium" || status === "normal" ? "bg-leaf-100 text-forest-800"
    : "bg-wheat-100 text-bark-600";
  return <span className={`inline-block rounded-full px-3 py-1 text-xs font-semibold ${style}`}>{label}</span>;
}

export function SdgBadges({ small = false }: { small?: boolean }) {
  const size = small ? "h-12 w-12 text-lg" : "h-16 w-16 text-2xl";
  return (
    <div className="flex items-center gap-2">
      <div className={`${size} flex flex-col items-center justify-center rounded-lg bg-[#DDA63A] font-bold leading-none text-white`} title="SDG 2 – Zero Hunger">
        2<span className="mt-0.5 text-[7px] font-semibold">ZERO HUNGER</span>
      </div>
      <div className={`${size} flex flex-col items-center justify-center rounded-lg bg-[#BF8B2E] font-bold leading-none text-white`} title="SDG 12 – Responsible Consumption and Production">
        12<span className="mt-0.5 text-center text-[6px] font-semibold leading-tight">RESPONSIBLE<br />CONSUMPTION</span>
      </div>
    </div>
  );
}

export function Notice({ tone = "info", title, children }: { tone?: "info" | "warn" | "error"; title?: string; children: ReactNode }) {
  const style = tone === "error" ? "border-alert-600/40 bg-alert-100"
    : tone === "warn" ? "border-wheat-500/50 bg-wheat-100" : "border-leaf-400/50 bg-leaf-100";
  return (
    <div role={tone === "error" ? "alert" : undefined} className={`rounded-xl border p-4 text-sm ${style}`}>
      {title && <p className="mb-1 font-semibold">{title}</p>}
      <div className="space-y-1.5">{children}</div>
    </div>
  );
}

export function SampleBadge() {
  return <span className="inline-block rounded-full bg-wheat-400 px-3 py-1 text-xs font-bold text-forest-950">SAMPLE DATA – demonstration values, not measured</span>;
}

export function CropImage({ crop, size = 72 }: { crop: string; size?: number }) {
  const [failed, setFailed] = useState(false);
  const box = { width: size, height: size };
  if (!failed)
    return <img src={`/crops/${crop}.jpg`} alt={cropTitle(crop)} style={box} className="rounded-xl object-cover" onError={() => setFailed(true)} />;
  return (
    <div style={{ ...box, fontSize: size * 0.5 }} className="flex items-center justify-center rounded-xl bg-leaf-100" role="img" aria-label={cropTitle(crop)}>
      {cropEmoji(crop)}
    </div>
  );
}

export function PageHeader({ title, subtitle, children }: { title: string; subtitle?: string; children?: ReactNode }) {
  return (
    <div className="border-b border-cream-200 bg-cream-50">
      <div className="mx-auto flex max-w-6xl flex-wrap items-end justify-between gap-4 px-4 py-8">
        <div>
          <h1 className="text-3xl font-bold text-forest-900 sm:text-4xl">{title}</h1>
          {subtitle && <p className="mt-2 max-w-2xl text-forest-950/70">{subtitle}</p>}
        </div>
        {children}
      </div>
    </div>
  );
}

export const fmtTime = (iso?: string | null) => {
  if (!iso) return "not provided";
  const d = new Date(iso);
  return isNaN(d.getTime()) ? iso : d.toLocaleString();
};

export function EmptyResult() {
  return (
    <div className="mx-auto max-w-xl px-4 py-20 text-center">
      <h2 className="text-2xl font-bold text-forest-900">No analysis yet</h2>
      <p className="mt-2 text-forest-950/70">Enter your soil and weather details to see this page.</p>
      <Link to="/recommend" className="btn-primary mt-6">Start a crop recommendation</Link>
    </div>
  );
}
