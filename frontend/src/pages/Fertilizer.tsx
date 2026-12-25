import { Link } from "react-router-dom";
import { useResult } from "../lib/store";
import { EmptyResult, Notice, PageHeader, SampleBadge } from "../components/ui";

export default function Fertilizer() {
  const { result: r } = useResult();
  if (!r) return <><PageHeader title="Fertilizer Recommendations" /><EmptyResult /></>;
  const f = r.fertilizer;
  return (
    <>
      <PageHeader title="Fertilizer Recommendations" subtitle="Rule-based suggestions for fertilizer types. These are options to discuss, not prescriptions.">
        {r.is_sample_data && <SampleBadge />}
      </PageHeader>
      <div className="mx-auto max-w-6xl space-y-6 px-4 py-8">
        <Notice tone="warn" title="No application rates"><p>{f.disclaimer}</p></Notice>
        {f.suggestions.length > 0 ? (
          <div className="grid gap-5 md:grid-cols-3">
            {f.suggestions.map((s) => (
              <article key={s.nutrient} className="card">
                <p className="text-sm font-semibold text-forest-700">{s.nutrient_label} is low</p>
                <h2 className="mt-1 text-2xl font-bold text-forest-900">{s.fertilizer}</h2>
                <p className="mt-1 text-sm font-medium text-bark-600">{s.contains}</p>
                <p className="mt-3 text-sm">{s.reason}</p>
              </article>
            ))}
          </div>
        ) : <div className="card"><p>{f.notes[0]}</p></div>}
        {f.notes.slice(f.suggestions.length === 0 ? 1 : 0).map((n) => <Notice key={n} tone="info"><p>{n}</p></Notice>)}
        <section className="card text-sm">
          <h2 className="text-xl font-bold text-forest-900">How the rules work</h2>
          <ul className="mt-2 list-disc space-y-1 pl-5">
            <li>Nitrogen low, so Urea is suggested as a nitrogen source.</li>
            <li>Phosphorus low, so DAP is suggested as a phosphorus source (it also supplies nitrogen).</li>
            <li>Potassium low, so MOP is suggested as a potassium source.</li>
          </ul>
          <p className="mt-3">The flags come from the <Link className="font-semibold text-forest-700 underline" to="/soil">soil analysis</Link>. Before buying fertilizer, get a laboratory soil test and ask your local agriculture officer or Krishi Vigyan Kendra for crop-specific recommendations.</p>
        </section>
      </div>
    </>
  );
}
