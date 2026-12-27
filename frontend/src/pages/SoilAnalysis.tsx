import { Link } from "react-router-dom";
import { useResult } from "../lib/store";
import { EmptyResult, Notice, PageHeader, SampleBadge, StatusPill, STATUS_COLOR } from "../components/ui";

export default function SoilAnalysis() {
  const { result: r } = useResult();
  if (!r) return <><PageHeader title="Soil Analysis" /><EmptyResult /></>;
  const s = r.soil_analysis;
  return (
    <>
      <PageHeader title="Soil Analysis" subtitle="What your nitrogen, phosphorus, potassium and pH values suggest, in plain language.">
        <div className="flex flex-wrap items-center gap-2">
          {r.is_sample_data && <SampleBadge />}
          <button type="button" onClick={() => window.print()} className="btn-ghost print:hidden">
            Download / Print Soil Report (PDF)
          </button>
        </div>
      </PageHeader>
      <div className="mx-auto max-w-6xl space-y-6 px-4 py-8">
        <Notice tone="warn" title="Read this first">
          <p>Soil values were declared as: <strong>{r.soil_source.replace(/_/g, " ")}</strong>. This is not independently verified, and the app does not fetch soil measurements for the selected location.</p>
          <p>The N, P and K values come from the dataset’s own scale, not from kg/ha lab results, so Soil Health Card kg/ha thresholds cannot be applied to them. They are shown as <strong>low, adequate or high compared with the training dataset</strong>. Soil pH uses standard soil-test bands.</p>
          <p>{s.disclaimer}</p>
        </Notice>

        <div className="grid gap-5 md:grid-cols-2">
          {s.parameters.map((p) => (
            <article key={p.key} className="card">
              <div className="flex items-start justify-between gap-3">
                <div><h2 className="text-xl font-bold text-forest-900">{p.label}</h2><p className="text-2xl font-display font-bold">{p.value}</p></div>
                <StatusPill status={p.status} label={p.status_label} />
              </div>
              <div className="relative mt-4 h-3 rounded-full bg-cream-200" role="img" aria-label={`${p.label} position ${p.percent}% of range`}>
                <div className="absolute left-0 top-0 h-3 rounded-full" style={{ width: `${Math.max(p.percent, 3)}%`, background: STATUS_COLOR[p.status] }} />
              </div>
              <p className="hint">Bands: below {p.band.low_below} is {p.key === "ph" ? "acidic" : "low"}, above {p.band.high_above} is {p.key === "ph" ? "alkaline" : "high"}.</p>
              <p className="mt-3 text-sm">{p.explanation}</p>
              <p className="mt-2 text-xs text-forest-950/60">Basis: {p.basis}</p>
            </article>
          ))}
        </div>

        <section className="card">
          <h2 className="text-xl font-bold text-forest-900">Possible deficiencies</h2>
          {s.deficiencies.length === 0 ? <p className="mt-2 text-sm">No low nitrogen, phosphorus or potassium was flagged.</p> : (
            <ul className="mt-3 space-y-2 text-sm">{s.deficiencies.map((d) => <li key={d.nutrient} className="rounded-xl bg-alert-100 p-3">{d.message}</li>)}</ul>
          )}
          <Link to="/fertilizer" className="btn-primary mt-4">See fertilizer types</Link>
        </section>
      </div>
    </>
  );
}
