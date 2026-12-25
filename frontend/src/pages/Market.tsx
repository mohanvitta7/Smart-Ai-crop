import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { Bar, BarChart, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { apiV2 } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { Notice, PageHeader } from "../components/ui";
import { MetricTile, QualityBadge } from "../components/QualityBadge";
import type { MandiPricesResult, ProfitabilityResult } from "../types";

export default function Market() {
  const { t } = useI18n();
  const [params] = useSearchParams();
  const [state, setState] = useState(params.get("state") || "Andhra Pradesh");
  const [commodity, setCommodity] = useState("");
  const [mandi, setMandi] = useState<MandiPricesResult | null>(null);
  const [csvText, setCsvText] = useState("");
  const [csvMsg, setCsvMsg] = useState<string | null>(null);

  // Profitability Calculator inputs
  const [yieldQtl, setYieldQtl] = useState("24");
  const [priceInr, setPriceInr] = useState("2260");
  const [costInr, setCostInr] = useState("24000");
  const [area, setArea] = useState("2");
  const [profit, setProfit] = useState<ProfitabilityResult | null>(null);

  const loadPrices = () => {
    apiV2.marketPrices(state, commodity || undefined).then(setMandi).catch(() => undefined);
  };

  useEffect(() => {
    loadPrices();
  }, [state]);

  const calcProfit = async (e?: FormEvent) => {
    e?.preventDefault();
    const res = await apiV2.profitability({
      expected_yield_qtl_per_acre: Number(yieldQtl) || 0,
      selling_price_inr_per_qtl: Number(priceInr) || 0,
      cultivation_cost_inr_per_acre: Number(costInr) || 0,
      area_acres: Number(area) || 1,
      price_source: mandi?.prices?.length ? "Selected Mandi Modal / User Override" : "User-entered estimate",
    });
    setProfit(res);
  };

  useEffect(() => {
    calcProfit();
  }, []);

  const uploadCsv = async () => {
    if (!csvText.trim()) return;
    const res = await apiV2.importMarketCsv(csvText);
    setCsvMsg(`Imported ${res.inserted} new row(s), skipped ${res.skipped} duplicate/incomplete row(s).`);
    setCsvText("");
    loadPrices();
  };

  const chartData = profit
    ? [
        { name: "Total Revenue", value: profit.estimated_total_revenue_inr, color: "#2E8556" },
        { name: "Total Cost", value: profit.estimated_total_cost_inr, color: "#C9962B" },
        { name: "Estimated Profit", value: profit.estimated_total_profit_inr, color: profit.estimated_total_profit_inr >= 0 ? "#14412A" : "#B3382C" },
      ]
    : [];

  return (
    <>
      <PageHeader
        title={t("mkt.title")}
        subtitle={t("mkt.subtitle")}
      />
      <div className="mx-auto max-w-6xl space-y-6 px-4 py-8">
        <section className="card space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-xl font-bold text-forest-900">Mandi Prices (Agmarknet)</h2>
            {mandi && <QualityBadge status={mandi.quality_status} />}
          </div>
          <div className="flex flex-wrap items-end gap-3">
            <div>
              <label className="label" htmlFor="m-state">State</label>
              <select id="m-state" className="field" value={state} onChange={(e) => setState(e.target.value)}>
                <option>Andhra Pradesh</option>
                <option>Telangana</option>
              </select>
            </div>
            <div>
              <label className="label" htmlFor="m-comm">Commodity Filter</label>
              <input id="m-comm" className="field" placeholder="e.g. Paddy, Maize" value={commodity} onChange={(e) => setCommodity(e.target.value)} />
            </div>
            <button type="button" onClick={loadPrices} className="btn-primary">Fetch Prices</button>
          </div>

          {mandi?.note && <Notice tone="warn"><p>{mandi.note}</p></Notice>}

          {mandi && mandi.prices.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px] text-left text-sm">
                <thead className="border-b border-cream-200 text-xs uppercase text-forest-950/60">
                  <tr>
                    <th className="py-2">Mandi</th>
                    <th>Commodity</th>
                    <th>Variety</th>
                    <th>Min (₹/qtl)</th>
                    <th>Modal (₹/qtl)</th>
                    <th>Max (₹/qtl)</th>
                    <th>Date</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {mandi.prices.map((p, i) => (
                    <tr key={i} className="border-b border-cream-200">
                      <td className="py-2 font-semibold">{p.market}</td>
                      <td>{p.commodity}</td>
                      <td>{p.variety}</td>
                      <td>{p.min_price_inr ?? "—"}</td>
                      <td className="font-bold text-forest-800">{p.modal_price_inr ?? "—"}</td>
                      <td>{p.max_price_inr ?? "—"}</td>
                      <td>{p.price_date}</td>
                      <td><QualityBadge status={p.quality_status} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-sm text-forest-950/70">No mandi records cached yet. Add `DATA_GOV_IN_API_KEY` to `backend/.env` or import an official CSV bulletin below.</p>
          )}

          <details className="rounded-xl border border-cream-200 bg-cream-50 p-3 text-sm">
            <summary className="cursor-pointer font-semibold text-forest-800">Import Official Agmarknet CSV Bulletin</summary>
            <textarea
              className="field mt-2 h-24 font-mono text-xs"
              placeholder="State,District,Market,Commodity,Variety,Min Price,Max Price,Modal Price,Price Date"
              value={csvText}
              onChange={(e) => setCsvText(e.target.value)}
            />
            <div className="mt-2 flex items-center gap-3">
              <button type="button" onClick={uploadCsv} className="btn-ghost">Import CSV</button>
              {csvMsg && <span className="text-xs font-semibold text-forest-800">{csvMsg}</span>}
            </div>
          </details>
        </section>

        <section className="grid gap-6 lg:grid-cols-2">
          <form onSubmit={calcProfit} className="card space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-xl font-bold text-forest-900">Profitability Calculator</h2>
              <QualityBadge status="ESTIMATED" />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div><label className="label" htmlFor="pr-y">Expected Yield (qtl/acre)</label><input id="pr-y" type="number" step="0.1" className="field" value={yieldQtl} onChange={(e) => setYieldQtl(e.target.value)} /></div>
              <div><label className="label" htmlFor="pr-p">Selling Price (₹/qtl)</label><input id="pr-p" type="number" className="field" value={priceInr} onChange={(e) => setPriceInr(e.target.value)} /></div>
              <div><label className="label" htmlFor="pr-c">Cultivation Cost (₹/acre)</label><input id="pr-c" type="number" className="field" value={costInr} onChange={(e) => setCostInr(e.target.value)} /></div>
              <div><label className="label" htmlFor="pr-a">Cultivated Area (acres)</label><input id="pr-a" type="number" step="0.1" className="field" value={area} onChange={(e) => setArea(e.target.value)} /></div>
            </div>
            <button type="submit" className="btn-primary">Calculate Profit Estimate</button>
            <p className="text-xs text-forest-950/60">Formula: Revenue = Yield × Selling Price · Profit = Revenue − Cultivation Cost.</p>
          </form>

          {profit && (
            <div className="card space-y-4">
              <div className="grid grid-cols-2 gap-3">
                <MetricTile label="Total Revenue" value={`₹${profit.estimated_total_revenue_inr.toLocaleString()}`} status="ESTIMATED" />
                <MetricTile label="Total Profit" value={`₹${profit.estimated_total_profit_inr.toLocaleString()}`} sub={profit.roi_pct != null ? `ROI: ${profit.roi_pct}%` : ""} status={profit.estimated_total_profit_inr >= 0 ? "ESTIMATED" : "AUTH_REQUIRED"} />
              </div>
              <div className="h-48">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chartData}>
                    <XAxis dataKey="name" tick={{ fontSize: 12 }} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip formatter={(v: number) => [`₹${v.toLocaleString()}`, "Amount"]} />
                    <Bar dataKey="value" radius={[6, 6, 0, 0]}>
                      {chartData.map((d) => <Cell key={d.name} fill={d.color} />)}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
              <p className="text-xs text-forest-950/60">{profit.disclaimer}</p>
            </div>
          )}
        </section>
      </div>
    </>
  );
}
