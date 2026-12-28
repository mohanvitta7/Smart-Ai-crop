import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useI18n } from "../../lib/i18n";

const COLORS = ["#14412A", "#2E8556", "#C9962B", "#B3382C", "#2563EB"];

function CustomHistoryTooltip({ active, payload, label }: { active?: boolean; payload?: any[]; label?: string }) {
  if (!active || !payload || payload.length === 0) return null;
  const pt = payload[0]?.payload as Record<string, any> | undefined;
  if (!pt) return null;
  const mkts = (pt.market_names as string[] | undefined) ?? [];
  return (
    <div className="rounded-xl border border-cream-200 bg-white p-3 text-xs shadow-md space-y-1">
      <p className="font-bold text-forest-900">Date: {label}</p>
      {mkts.length > 0 && <p className="text-forest-950/80">Market(s): {mkts.join(", ")}</p>}
      <p className="text-forest-900 font-semibold">Modal Price: ₹{pt.modal_price?.toLocaleString() ?? "—"}/qtl</p>
      <p className="text-forest-950/75">Min Price: ₹{pt.min_price?.toLocaleString() ?? "—"}/qtl · Max Price: ₹{pt.max_price?.toLocaleString() ?? "—"}/qtl</p>
      <p className="text-forest-950/60">Arrival Qty: {pt.arrival_quantity ?? "N/A (not published by source)"}</p>
    </div>
  );
}

export function PriceHistoryChart({
  history,
  days,
  onDaysChange,
  state,
  district,
  commodity,
  market,
  availableMarkets = [],
  onMarketChange,
}: {
  history: Record<string, any> | null;
  days: 7 | 30 | 90;
  onDaysChange: (d: 7 | 30 | 90) => void;
  state?: string;
  district?: string;
  commodity?: string;
  market?: string;
  availableMarkets?: string[];
  onMarketChange?: (m: string) => void;
}) {
  const { t } = useI18n();
  const series = (history?.series ?? []) as Record<string, any>[];
  const summary = (history?.summary ?? {}) as Record<string, any>;
  const marketsIncluded = (history?.markets_included ?? []) as string[];
  const marketOptions = Array.from(new Set([...availableMarkets, ...marketsIncluded])).sort();
  const scopeLabel = [commodity || "All Commodities", district, state].filter(Boolean).join(" — ");

  return (
    <section className="card shadow-sm space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold text-forest-900">{t("mandi.historyTitle")}: {scopeLabel}</h2>
          <p className="text-xs text-forest-950/65">
            {history
              ? `${history.observed_days} reporting day(s) · ${history.missing_days} day(s) without observations (never interpolated) · ${history.aggregation_method ?? ""}`
              : "Select filters to view daily trends"}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {onMarketChange && (
            <select
              aria-label="Filter historical graph by market"
              className="field !py-1.5 text-xs"
              value={market ?? ""}
              onChange={(e) => onMarketChange(e.target.value)}
            >
              <option value="">{t("mandi.allMarkets")}</option>
              {marketOptions.map((m) => (
                <option key={m} value={m}>{m}</option>
              ))}
            </select>
          )}
          <div className="inline-flex rounded-xl bg-cream-100 p-1" role="group" aria-label="Time window">
            {([7, 30, 90] as const).map((d) => (
              <button
                key={d}
                type="button"
                onClick={() => onDaysChange(d)}
                aria-pressed={days === d}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${days === d ? "bg-forest-800 text-white" : "text-forest-900"}`}
              >
                {t(`mandi.last${d}`)}
              </button>
            ))}
          </div>
        </div>
      </div>

      {series.length > 0 && (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5 text-xs">
          <div className="rounded-xl bg-cream-100 p-3">
            <span className="text-forest-950/60">{t("mandi.latestModal")}</span>
            <p className="mt-1 text-base font-bold text-forest-900">
              {summary.latest_modal_price != null ? `₹${Number(summary.latest_modal_price).toLocaleString()}/qtl` : "—"}
            </p>
            <span className="text-[11px] text-forest-950/60">{summary.latest_date ?? "—"}</span>
          </div>
          <div className="rounded-xl bg-cream-100 p-3">
            <span className="text-forest-950/60">{t("mandi.prevAvailable")}</span>
            <p className="mt-1 text-base font-bold text-forest-900">
              {summary.previous_modal_price != null ? `₹${Number(summary.previous_modal_price).toLocaleString()}/qtl` : "—"}
            </p>
            <span className="text-[11px] text-forest-950/60">{summary.previous_date ?? "N/A"}</span>
          </div>
          <div className="rounded-xl bg-cream-100 p-3">
            <span className="text-forest-950/60">{t("mandi.priceChange")}</span>
            <p className={`mt-1 text-base font-bold ${(summary.price_change_inr ?? 0) >= 0 ? "text-forest-800" : "text-alert-600"}`}>
              {summary.price_change_inr != null
                ? `${summary.price_change_inr >= 0 ? "+" : ""}₹${summary.price_change_inr} (${summary.price_change_pct >= 0 ? "+" : ""}${summary.price_change_pct}%)`
                : "—"}
            </p>
            <span className="text-[11px] text-forest-950/60">{summary.previous_date ?? "—"} → {summary.latest_date ?? "—"}</span>
          </div>
          <div className="rounded-xl bg-cream-100 p-3">
            <span className="text-forest-950/60">{t("mandi.periodHighLow")}</span>
            <p className="mt-1 text-base font-bold text-forest-900">
              ₹{summary.highest_modal_price ?? "—"} / ₹{summary.lowest_modal_price ?? "—"}
            </p>
            <span className="text-[11px] text-forest-950/60">{summary.highest_date ?? "—"} · {summary.lowest_date ?? "—"}</span>
          </div>
          <div className="rounded-xl bg-cream-100 p-3">
            <span className="text-forest-950/60">{t("mandi.reportingDays")}</span>
            <p className="mt-1 text-base font-bold text-forest-900">{summary.reporting_days ?? series.length}</p>
            <span className="text-[11px] text-forest-950/60">{t(`mandi.last${days}`)}</span>
          </div>
        </div>
      )}

      {series.length === 0 ? (
        <p className="text-sm text-forest-950/70">
          {t("mandi.noHistory")}
        </p>
      ) : (
        <div className="h-72">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={series} margin={{ left: 5, right: 15, top: 5, bottom: 5 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#E8ECD9" />
              <XAxis dataKey="date" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} unit="₹" width={55} />
              <Tooltip content={<CustomHistoryTooltip />} />
              <Legend />
              <Line type="monotone" dataKey="modal_price" name={t("mandi.modalPrice")} stroke={COLORS[0]} strokeWidth={2.5} dot={{ r: 3 }} connectNulls={false} />
              <Line type="monotone" dataKey="min_price" name={t("mandi.minPrice")} stroke={COLORS[1]} strokeDasharray="4 4" dot={false} connectNulls={false} />
              <Line type="monotone" dataKey="max_price" name={t("mandi.maxPrice")} stroke={COLORS[2]} strokeDasharray="4 4" dot={false} connectNulls={false} />
              {!market && marketsIncluded.slice(0, 3).map((m, idx) => (
                <Line key={m} type="monotone" dataKey={m} name={m} stroke={COLORS[(idx + 3) % COLORS.length]} strokeWidth={1.8} dot={{ r: 2 }} connectNulls={false} />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </section>
  );
}
