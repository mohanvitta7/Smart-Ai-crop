import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useI18n } from "../../lib/i18n";

const COLORS = ["#14412A", "#2E8556", "#C9962B", "#B3382C", "#2563EB"];

export function PriceHistoryChart({
  history,
  days,
  onDaysChange,
}: {
  history: Record<string, any> | null;
  days: 7 | 30 | 90;
  onDaysChange: (d: 7 | 30 | 90) => void;
}) {
  const { t } = useI18n();
  const series = (history?.series ?? []) as Record<string, any>[];
  const pct = history?.price_change_pct as number | null;
  const marketsIncluded = (history?.markets_included ?? []) as string[];

  return (
    <section className="card shadow-sm space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold text-forest-900">{t("mandi.historyTitle")}</h2>
          <p className="text-xs text-forest-950/65">
            {history ? `${history.observed_days} observed day(s) · ${history.missing_days} day(s) without observations (never interpolated)` : "Select filters to view daily trends"}
            {pct != null && (
              <span className={`ml-2 font-bold ${pct >= 0 ? "text-forest-800" : "text-alert-600"}`}>
                ({pct >= 0 ? "+" : ""}{pct}% over window)
              </span>
            )}
          </p>
        </div>
        <div className="inline-flex rounded-xl bg-cream-100 p-1" role="group" aria-label="Time window">
          {([7, 30, 90] as const).map((d) => (
            <button
              key={d}
              type="button"
              onClick={() => onDaysChange(d)}
              aria-pressed={days === d}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${days === d ? "bg-forest-800 text-white" : "text-forest-900"}`}
            >
              Last {d}d
            </button>
          ))}
        </div>
      </div>

      {series.length === 0 ? (
        <p className="text-sm text-forest-950/70">No historical daily observations available for the selected {days}-day window.</p>
      ) : (
        <div className="h-72">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={series} margin={{ left: 5, right: 15, top: 5, bottom: 5 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#E8ECD9" />
              <XAxis dataKey="date" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} unit="₹" width={55} />
              <Tooltip formatter={(val: number, name: string) => [`₹${val}/qtl`, name]} />
              <Legend />
              <Line type="monotone" dataKey="modal_price" name="Modal Price" stroke={COLORS[0]} strokeWidth={2.5} dot={{ r: 3 }} connectNulls={false} />
              <Line type="monotone" dataKey="min_price" name="Min Price" stroke={COLORS[1]} strokeDasharray="4 4" dot={false} connectNulls={false} />
              <Line type="monotone" dataKey="max_price" name="Max Price" stroke={COLORS[2]} strokeDasharray="4 4" dot={false} connectNulls={false} />
              {marketsIncluded.slice(0, 3).map((m, idx) => (
                <Line key={m} type="monotone" dataKey={m} name={m} stroke={COLORS[(idx + 3) % COLORS.length]} strokeWidth={1.8} dot={{ r: 2 }} connectNulls={false} />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </section>
  );
}
