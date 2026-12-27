import { useState } from "react";
import { PageHeader } from "../components/ui";
import { QualityBadge } from "../components/QualityBadge";

export default function Expenses() {
  const [area, setArea] = useState("2");
  const [seeds, setSeeds] = useState("3500");
  const [fertilizer, setFertilizer] = useState("6500");
  const [pesticide, setPesticide] = useState("2500");
  const [labour, setLabour] = useState("14000");
  const [irrigation, setIrrigation] = useState("3000");
  const [transport, setTransport] = useState("2500");
  const [yieldPerAcre, setYieldPerAcre] = useState("20");
  const [pricePerQtl, setPricePerQtl] = useState("2300");

  const acres = Math.max(0.1, Number(area) || 0);
  const totalCost =
    (Number(seeds) || 0) +
    (Number(fertilizer) || 0) +
    (Number(pesticide) || 0) +
    (Number(labour) || 0) +
    (Number(irrigation) || 0) +
    (Number(transport) || 0);
  const totalYield = acres * (Number(yieldPerAcre) || 0);
  const grossRev = totalYield * (Number(pricePerQtl) || 0);
  const netReturn = grossRev - totalCost;
  const perAcreProfit = netReturn / acres;

  return (
    <>
      <PageHeader
        title="Farming Expense & Return Calculator"
        subtitle="Plan total cultivation costs across seeds, fertilizers, labour, irrigation, and transport against expected yield and mandi price."
      />
      <div className="mx-auto max-w-5xl space-y-6 px-4 py-8">
        <section className="card space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-xl font-bold text-forest-900">Cultivation Cost &amp; Revenue Inputs</h2>
            <QualityBadge status="ESTIMATED" />
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            <div><label className="label" htmlFor="ex-area">Land Area (Acres)</label><input id="ex-area" type="number" step="0.1" className="field" value={area} onChange={(e) => setArea(e.target.value)} /></div>
            <div><label className="label" htmlFor="ex-seed">Seeds Cost (₹ total)</label><input id="ex-seed" type="number" className="field" value={seeds} onChange={(e) => setSeeds(e.target.value)} /></div>
            <div><label className="label" htmlFor="ex-fert">Fertilizer Cost (₹ total)</label><input id="ex-fert" type="number" className="field" value={fertilizer} onChange={(e) => setFertilizer(e.target.value)} /></div>
            <div><label className="label" htmlFor="ex-pest">Pesticide / Protection (₹ total)</label><input id="ex-pest" type="number" className="field" value={pesticide} onChange={(e) => setPesticide(e.target.value)} /></div>
            <div><label className="label" htmlFor="ex-lab">Labour Cost (₹ total)</label><input id="ex-lab" type="number" className="field" value={labour} onChange={(e) => setLabour(e.target.value)} /></div>
            <div><label className="label" htmlFor="ex-irr">Irrigation &amp; Power (₹ total)</label><input id="ex-irr" type="number" className="field" value={irrigation} onChange={(e) => setIrrigation(e.target.value)} /></div>
            <div><label className="label" htmlFor="ex-trn">Transport &amp; Mandi Fees (₹ total)</label><input id="ex-trn" type="number" className="field" value={transport} onChange={(e) => setTransport(e.target.value)} /></div>
            <div><label className="label" htmlFor="ex-yld">Expected Yield (qtl / acre)</label><input id="ex-yld" type="number" step="0.5" className="field" value={yieldPerAcre} onChange={(e) => setYieldPerAcre(e.target.value)} /></div>
            <div><label className="label" htmlFor="ex-prc">Expected Selling Price (₹ / qtl)</label><input id="ex-prc" type="number" className="field" value={pricePerQtl} onChange={(e) => setPricePerQtl(e.target.value)} /></div>
          </div>
          <div className="grid gap-3 sm:grid-cols-4 rounded-xl bg-leaf-100/60 p-4 text-sm">
            <div><span className="text-xs text-forest-950/65 block">Total Cultivation Cost</span><strong className="text-lg text-bark-600">₹{totalCost.toLocaleString()}</strong></div>
            <div><span className="text-xs text-forest-950/65 block">Expected Revenue ({totalYield.toFixed(1)} qtl)</span><strong className="text-lg text-forest-900">₹{grossRev.toLocaleString()}</strong></div>
            <div><span className="text-xs text-forest-950/65 block">Estimated Net Return</span><strong className={`text-lg ${netReturn >= 0 ? "text-forest-800" : "text-alert-600"}`}>₹{netReturn.toLocaleString()}</strong></div>
            <div><span className="text-xs text-forest-950/65 block">Estimated Profit / Acre</span><strong className={`text-lg ${perAcreProfit >= 0 ? "text-forest-800" : "text-alert-600"}`}>₹{Math.round(perAcreProfit).toLocaleString()}</strong></div>
          </div>
          <p className="text-xs text-forest-950/60">Projection estimate only — actual yields and mandi prices vary by weather, grade, and arrival volume.</p>
        </section>
      </div>
    </>
  );
}
