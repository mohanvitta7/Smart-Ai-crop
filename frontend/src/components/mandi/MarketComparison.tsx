import { useMemo, useState } from "react";
import { mandiApi } from "../../lib/api";
import { useI18n } from "../../lib/i18n";

export function MarketComparison({
  availableMarkets,
  commodity,
  variety,
  days,
}: {
  availableMarkets: { market: string; state: string }[];
  commodity: string;
  variety: string;
  days: 7 | 30 | 90;
}) {
  const { t } = useI18n();
  const [selected, setSelected] = useState<string[]>([]);
  const [search, setSearch] = useState("");
  const [comparison, setComparison] = useState<Record<string, any> | null>(null);
  const [loading, setLoading] = useState(false);

  const filteredMarkets = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = q ? availableMarkets.filter((m) => m.market.toLowerCase().includes(q) || m.state.toLowerCase().includes(q)) : availableMarkets;
    return list.slice(0, 40);
  }, [availableMarkets, search]);

  const toggle = (m: string) => {
    setSelected((prev) => (prev.includes(m) ? prev.filter((x) => x !== m) : prev.length < 5 ? [...prev, m] : prev));
  };

  const runCompare = async () => {
    if (selected.length === 0) return;
    setLoading(true);
    try {
      const res = await mandiApi.compare(selected, commodity || undefined, variety || undefined, days);
      setComparison(res);
    } finally {
      setLoading(false);
    }
  };

  const snaps = (comparison?.snapshots ?? []) as Record<string, any>[];
  const modals = snaps.map((s) => s.modal_price_inr).filter((v): v is number => typeof v === "number");
  const spread = modals.length >= 2 ? Math.max(...modals) - Math.min(...modals) : null;

  return (
    <section className="card shadow-sm space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-xl font-bold text-forest-900">{t("mandi.compareTitle")}</h2>
          <p className="text-xs text-forest-950/65">Select mandis below to compare latest modal, min/max prices, and {days}-day trend.</p>
        </div>
        <div className="flex items-center gap-2">
          <input
            type="search"
            className="field !w-48 !py-1.5 text-xs"
            placeholder="Search mandi to compare…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            aria-label="Search mandi to compare"
          />
          <button type="button" onClick={runCompare} disabled={selected.length === 0 || loading} className="btn-primary !py-1.5 text-xs">
            {loading ? "Comparing…" : `Compare Selected (${selected.length})`}
          </button>
        </div>
      </div>
      <div className="flex flex-wrap gap-1.5 max-h-28 overflow-y-auto">
        {filteredMarkets.map((m) => (
          <button
            key={`${m.state}-${m.market}`}
            type="button"
            onClick={() => toggle(m.market)}
            className={`rounded-full border px-3 py-1 text-xs font-medium transition-colors ${selected.includes(m.market) ? "border-forest-800 bg-forest-800 text-white" : "border-cream-200 bg-cream-50 text-forest-900 hover:bg-leaf-100/60"}`}
          >
            {m.market}
          </button>
        ))}
        {availableMarkets.length === 0 && <p className="text-xs text-forest-950/60">No markets loaded yet.</p>}
      </div>
      {spread !== null && (
        <p className="text-xs font-semibold text-forest-800">
          Modal price spread across compared mandis: ₹{spread.toLocaleString()}/qtl
        </p>
      )}
      {snaps.length > 0 && (
        <div className="overflow-x-auto pt-2">
          <table className="w-full min-w-[560px] text-left text-xs">
            <thead className="border-b border-cream-200 uppercase text-forest-950/60">
              <tr>
                <th className="py-1.5">Mandi</th>
                <th>State</th>
                <th>Min (₹)</th>
                <th>Modal (₹/qtl)</th>
                <th>Max (₹)</th>
                <th>Arrival Date</th>
              </tr>
            </thead>
            <tbody>
              {snaps.map((s) => (
                <tr key={s.id} className="border-b border-cream-200">
                  <td className="py-2 font-semibold">{s.market}</td>
                  <td>{s.state}</td>
                  <td>{s.min_price_inr ?? "—"}</td>
                  <td className="font-bold text-forest-800">₹{s.modal_price_inr ?? "—"}</td>
                  <td>{s.max_price_inr ?? "—"}</td>
                  <td>{s.arrival_date}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
