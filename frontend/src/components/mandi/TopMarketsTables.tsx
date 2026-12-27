import { useI18n } from "../../lib/i18n";

function RankingTable({
  title,
  subtitle,
  markets,
}: {
  title: string;
  subtitle: string;
  markets: Record<string, any>[];
}) {
  return (
    <section className="card min-w-0 shadow-sm space-y-3">
      <div>
        <h2 className="text-lg font-bold text-forest-900">{title}</h2>
        <p className="text-xs text-forest-950/65">{subtitle}</p>
      </div>
      {markets.length === 0 ? (
        <p className="text-sm text-forest-950/70">
          No comparable registered mandi records for this state/commodity/variety/grade combination. Try clearing Variety or Grade, or check whether this state reports under a different commodity name (e.g., Dry Chillies vs Mirchi).
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[540px] text-left text-xs">
            <thead className="border-b border-cream-200 uppercase text-forest-950/60">
              <tr>
                <th className="py-1.5">Rank</th>
                <th>Mandi</th>
                <th>Commodity / Variety</th>
                <th>District / State</th>
                <th>Min–Max (₹)</th>
                <th>Modal (₹/qtl)</th>
                <th>Arrival Date</th>
              </tr>
            </thead>
            <tbody>
              {markets.map((m) => (
                <tr key={`${m.rank}-${m.market}-${m.commodity}-${m.variety}`} className="border-b border-cream-200 last:border-0 hover:bg-cream-50/70">
                  <td className="py-2.5">
                    <span className={`inline-flex h-6 w-6 items-center justify-center rounded-full text-[11px] font-bold ${
                      m.rank === 1 ? "bg-wheat-400 text-forest-950" : m.rank <= 3 ? "bg-leaf-100 text-forest-900" : "bg-cream-100 text-forest-950/75"
                    }`}>
                      #{m.rank}
                    </span>
                  </td>
                  <td className="font-semibold text-forest-900">{m.market}</td>
                  <td>
                    <span className="font-medium text-forest-900">{m.commodity}</span>
                    {m.variety && <span className="block text-[11px] text-forest-950/60">{m.variety} · {m.grade}</span>}
                  </td>
                  <td>{[m.district, m.state].filter(Boolean).join(", ")}</td>
                  <td>{m.min_price_inr ?? "—"} – {m.max_price_inr ?? "—"}</td>
                  <td className="font-bold text-forest-800">₹{m.modal_price_inr?.toLocaleString() ?? "—"}</td>
                  <td>
                    {m.arrival_date}
                    {m.is_stale && <span className="ml-1 rounded bg-amber-100 px-1 py-0.5 text-[10px] font-bold text-amber-900">Stale</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export function StateTopMarkets({ data, selectedState }: { data: Record<string, any> | null; selectedState: string }) {
  const { t } = useI18n();
  return (
    <RankingTable
      title={`${t("mandi.topState")} ${selectedState || "Selected State"}`}
      subtitle={selectedState ? `Highest modal prices among registered mandis (${data?.latest_comparable_date ?? "latest available"})` : "Select a state above to view state-level top 5 mandis."}
      markets={selectedState ? (data?.markets ?? []) : []}
    />
  );
}

export function IndiaTopMarkets({ data }: { data: Record<string, any> | null }) {
  const { t } = useI18n();
  return (
    <RankingTable
      title={t("mandi.topIndia")}
      subtitle={`Highest comparable modal prices nationwide (${data?.latest_comparable_date ?? "latest available"})`}
      markets={data?.markets ?? []}
    />
  );
}
