function RankingTable({
  title,
  subtitle,
  markets,
  aggregationNote,
  onSelectMarket,
}: {
  title: string;
  subtitle: string;
  markets: Record<string, any>[];
  aggregationNote?: string | null;
  onSelectMarket?: (m: Record<string, any>) => void;
}) {
  return (
    <section className="card min-w-0 shadow-sm space-y-3">
      <div>
        <h2 className="text-lg font-bold text-forest-900">{title}</h2>
        <p className="text-xs text-forest-950/65">{subtitle}</p>
        {aggregationNote && (
          <p className="mt-1 rounded bg-cream-100 px-2.5 py-1 text-[11px] text-forest-900">{aggregationNote}</p>
        )}
      </div>
      {markets.length === 0 ? (
        <p className="text-sm text-forest-950/70">
          No verified mandi price information is currently available for this crop and location.
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[540px] text-left text-xs">
            <thead className="border-b border-cream-200 uppercase text-forest-950/60">
              <tr>
                <th className="py-1.5">Rank</th>
                <th>District / State</th>
                <th>Mandi</th>
                <th>Commodity / Variety</th>
                <th>Min–Max (₹)</th>
                <th>Modal (₹/qtl)</th>
                <th>Arrival Qty</th>
                <th>Price Date</th>
              </tr>
            </thead>
            <tbody>
              {markets.map((m) => (
                <tr
                  key={`${m.rank}-${m.market}-${m.commodity}-${m.variety}`}
                  onClick={() => onSelectMarket?.(m)}
                  className={`border-b border-cream-200 last:border-0 hover:bg-leaf-100/40 ${onSelectMarket ? "cursor-pointer" : ""}`}
                >
                  <td className="py-2.5">
                    <span className={`inline-flex h-6 w-6 items-center justify-center rounded-full text-[11px] font-bold ${
                      m.rank === 1 ? "bg-wheat-400 text-forest-950" : m.rank <= 3 ? "bg-leaf-100 text-forest-900" : "bg-cream-100 text-forest-950/75"
                    }`}>
                      #{m.rank}
                    </span>
                  </td>
                  <td>{[m.district, m.state].filter(Boolean).join(", ")}</td>
                  <td className="font-semibold text-forest-900 underline decoration-dotted">{m.market}</td>
                  <td>
                    <span className="font-medium text-forest-900">{m.commodity}</span>
                    {m.variety && <span className="block text-[11px] text-forest-950/60">{m.variety} · {m.grade}</span>}
                  </td>
                  <td>{m.min_price_inr ?? "—"} – {m.max_price_inr ?? "—"}</td>
                  <td className="font-bold text-forest-800">₹{m.modal_price_inr?.toLocaleString() ?? "—"}</td>
                  <td className="text-forest-950/60">{m.arrival_quantity ?? "N/A"}</td>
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

export function StateTopMarkets({ data, selectedState, onSelectMarket }: { data: Record<string, any> | null; selectedState: string; onSelectMarket?: (m: Record<string, any>) => void }) {
  return (
    <RankingTable
      title={`Top 5 Highest-Paying Districts in ${selectedState || "Selected State"}`}
      subtitle={selectedState ? `Comparable modal prices (${data?.latest_comparable_date ?? "latest available"}) · Click a row for mandi details` : "Select a state above to view the top 5 districts."}
      markets={selectedState ? (data?.markets ?? []) : []}
      aggregationNote={selectedState ? data?.aggregation_note : null}
      onSelectMarket={onSelectMarket}
    />
  );
}

export function IndiaTopMarkets({ data, onSelectMarket }: { data: Record<string, any> | null; onSelectMarket?: (m: Record<string, any>) => void }) {
  return (
    <RankingTable
      title="Top 5 Highest-Paying Districts Across India"
      subtitle={`Comparable modal prices nationwide (${data?.latest_comparable_date ?? "latest available"}) · Click a row for mandi details`}
      markets={data?.markets ?? []}
      aggregationNote={data?.aggregation_note}
      onSelectMarket={onSelectMarket}
    />
  );
}
