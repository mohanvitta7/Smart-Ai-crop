import { Link } from "react-router-dom";
import { Bar, BarChart, Cell, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useResult } from "../lib/store";
import { cropTitle } from "../lib/cropMeta";
import { CropImage, EmptyResult, Notice, PageHeader, SampleBadge, StatusPill, STATUS_COLOR, fmtTime } from "../components/ui";

const UNITS: Record<string, string> = { temperature: " °C", humidity: " %", rainfall: " mm" };
const NAMES: Record<string, string> = { N: "Nitrogen (N)", P: "Phosphorus (P)", K: "Potassium (K)", ph: "Soil pH", temperature: "Temperature", humidity: "Humidity", rainfall: "Rainfall" };
const RANK_COLORS = ["#14412A", "#2E8556", "#6DBB82"];

export default function Results() {
  const { result: r } = useResult();
  if (!r) return <><PageHeader title="Results" /><EmptyResult /></>;

  const top = r.recommendations;
  const cropChart = top.map((x) => ({
    name: cropTitle(x.crop),
    score: x.suitability_score_pct ?? x.score_percent,
    mlScore: x.ml_confidence_pct ?? x.score_percent,
  }));
  const soilChart = r.soil_analysis.parameters.map((p) => ({ name: p.label.replace(/ \(.\)/, ""), percent: p.percent, status: p.status, label: p.status_label, value: p.value }));
  const loc = [r.location.village, r.location.subdistrict, r.location.district, r.location.state].filter(Boolean).join(", ");
  const ws = r.weather_source;
  const soilSourceLabel = {
    manual_entry: "Manually entered",
    lab_measured: "Declared as measured by a lab/report",
    external_record: "Declared as an external record",
  }[r.soil_source];

  return (
    <>
      <PageHeader title="Your crop recommendations" subtitle={loc ? `For ${loc}` : "Location not specified"}>
        <div className="flex flex-wrap items-center gap-3">
          {r.is_sample_data && <SampleBadge />}
          <Link to="/recommend" className="btn-ghost">New analysis</Link>
        </div>
      </PageHeader>

      <div className="mx-auto max-w-6xl space-y-8 px-4 py-8">
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          {[
            ["Crop classes supported", String(r.model.n_classes)],
            ["Best match", cropTitle(top[0].crop)],
            ["Low nutrients flagged", String(r.soil_analysis.deficiencies.length)],
            ["Weather", ws.mode === "automatic" ? (ws.source_label ?? ws.provider ?? "Automatic") : "Manual entry"],
          ].map(([k, v]) => (
            <div key={k} className="card !p-4"><p className="text-sm text-forest-950/60">{k}</p><p className="mt-1 font-display text-2xl font-bold text-forest-900">{v}</p></div>
          ))}
        </div>

        <Notice tone="warn" title="How to read the scores">
          <p>{r.model.score_note}</p>
          <p><strong>ML Confidence</strong> is the Random Forest vote share from NPK, pH, temperature, humidity, and rainfall. <strong>Agricultural Suitability</strong> combines ML confidence with your selected Soil Type, Available Water Sources, Growing Season, and regional cultivation data.</p>
        </Notice>
        {r.farm_conditions && (r.farm_conditions.soil_type || r.farm_conditions.growing_season || r.farm_conditions.water_sources?.length > 0) && (
          <div className="card !p-4">
            <p className="text-sm font-semibold text-forest-900">Selected Field Conditions</p>
            <div className="mt-2 flex flex-wrap gap-3 text-sm text-forest-950/80">
              {r.farm_conditions.soil_type && <span className="rounded-lg bg-cream-100 px-3 py-1"><strong>Soil Type:</strong> {r.farm_conditions.soil_type}</span>}
              {r.farm_conditions.growing_season && <span className="rounded-lg bg-cream-100 px-3 py-1"><strong>Season:</strong> {r.farm_conditions.growing_season}</span>}
              {r.farm_conditions.water_sources?.length > 0 && <span className="rounded-lg bg-cream-100 px-3 py-1"><strong>Water Sources:</strong> {r.farm_conditions.water_sources.join(", ")}</span>}
            </div>
          </div>
        )}
        {r.warnings.length > 0 && <Notice tone="error" title="Input outside the training data">{r.warnings.map((w) => <p key={w}>{w}</p>)}</Notice>}

        <section className="space-y-6">
          <div className="grid gap-6 lg:grid-cols-5">
            <div className="space-y-6 lg:col-span-3">
              {[
                {
                  key: "locally_established",
                  title: "A. Locally Established Commercial Crops",
                  subtitle: "Crops documented as cultivated commercially in your district/region with established practices and market access.",
                  items: r.categories?.locally_established ?? top,
                },
                {
                  key: "agronomic_alternatives",
                  title: "B. Agronomically Suitable Alternatives",
                  subtitle: "Crops matching your soil, water, climate, and season even if not major local commercial crops.",
                  items: r.categories?.agronomic_alternatives ?? [],
                },
                {
                  key: "market_opportunities",
                  title: "C. Market Opportunities",
                  subtitle: "Suitable crops with active nearby/state mandi price support.",
                  items: r.categories?.market_opportunities ?? [],
                },
              ].map((group) => (
                <div key={group.key} className="space-y-3">
                  <div>
                    <h2 className="text-xl font-bold text-forest-900">{group.title}</h2>
                    <p className="hint">{group.subtitle}</p>
                  </div>
                  {group.items.length === 0 ? (
                    <div className="card !p-4 text-sm text-forest-950/70">No crops matched this category for the selected conditions.</div>
                  ) : (
                    group.items.map((x, idx) => {
                      const suitPct = x.suitability_score_pct ?? x.score_percent;
                      const agroPct = x.agronomic_suitability_pct ?? suitPct;
                      const commPct = x.commercial_viability_pct ?? suitPct;
                      const mlPct = x.ml_confidence_pct;
                      const compatTone = (st?: string) => st === "High" ? "medium" : st === "Low" ? "low" : "high";
                      return (
                        <article key={`${group.key}-${x.crop}`} className="card space-y-3">
                          <div className="flex items-center gap-4">
                            <CropImage crop={x.crop} />
                            <div className="flex-1">
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <h3 className="text-xl font-bold text-forest-900">{x.display_name ?? cropTitle(x.crop)}</h3>
                                {x.local_commercial_importance && (
                                  <span className="rounded-full bg-leaf-100 px-2.5 py-0.5 text-xs font-semibold text-forest-900">{x.local_commercial_importance}</span>
                                )}
                              </div>
                              <div className="mt-2 flex items-center gap-3">
                                <div className="h-2.5 flex-1 overflow-hidden rounded-full bg-cream-200" role="img" aria-label={`Overall suitability ${suitPct}%`}>
                                  <div className="h-full rounded-full" style={{ width: `${suitPct}%`, background: RANK_COLORS[idx % RANK_COLORS.length] }} />
                                </div>
                                <span className="w-14 text-right text-sm font-bold">{suitPct}%</span>
                              </div>
                              <div className="mt-1 flex flex-wrap gap-3 text-xs text-forest-950/75">
                                <span>Agronomic: <strong>{agroPct}%</strong></span>
                                <span>Commercial: <strong>{commPct}%</strong></span>
                                <span>ML confidence: <strong>{mlPct != null ? `${mlPct}%` : "N/A (regional crop)"}</strong></span>
                              </div>
                            </div>
                          </div>

                          {x.cultivation_evidence && (
                            <p className="rounded-lg bg-cream-100 px-3 py-2 text-xs text-forest-950/85">
                              <strong>Cultivation evidence:</strong> {x.cultivation_evidence}
                            </p>
                          )}

                          <div className="grid gap-2 text-xs sm:grid-cols-2 lg:grid-cols-4">
                            {x.soil_compatibility && (
                              <div className="rounded-lg bg-cream-100 p-2.5">
                                <div className="flex items-center justify-between gap-1"><span className="font-semibold">Soil</span><StatusPill status={compatTone(x.soil_compatibility.status)} label={x.soil_compatibility.status} /></div>
                                <p className="mt-1 text-forest-950/75">{x.soil_compatibility.note}</p>
                              </div>
                            )}
                            {x.water_compatibility && (
                              <div className="rounded-lg bg-cream-100 p-2.5">
                                <div className="flex items-center justify-between gap-1"><span className="font-semibold">Water</span><StatusPill status={compatTone(x.water_compatibility.status)} label={x.water_compatibility.status} /></div>
                                <p className="mt-1 text-forest-950/75">{x.water_compatibility.note}</p>
                              </div>
                            )}
                            {x.season_compatibility && (
                              <div className="rounded-lg bg-cream-100 p-2.5">
                                <div className="flex items-center justify-between gap-1"><span className="font-semibold">Season</span><StatusPill status={compatTone(x.season_compatibility.status)} label={x.season_compatibility.status} /></div>
                                <p className="mt-1 text-forest-950/75">{x.season_compatibility.note}</p>
                              </div>
                            )}
                            {x.climate_compatibility && (
                              <div className="rounded-lg bg-cream-100 p-2.5">
                                <div className="flex items-center justify-between gap-1"><span className="font-semibold">Climate</span><StatusPill status={compatTone(x.climate_compatibility.status)} label={x.climate_compatibility.status} /></div>
                                <p className="mt-1 text-forest-950/75">{x.climate_compatibility.note}</p>
                              </div>
                            )}
                          </div>

                          <div className="grid gap-2 text-xs text-forest-950/85 sm:grid-cols-3">
                            {x.sowing_period && <div><strong>Sowing:</strong> {x.sowing_period}</div>}
                            {x.harvest_period && <div><strong>Harvesting:</strong> {x.harvest_period}</div>}
                            {x.crop_duration && <div><strong>Duration:</strong> {x.crop_duration}</div>}
                          </div>

                          {x.market_info && (
                            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-forest-950/85">
                              <p>
                                <strong>Nearby Markets &amp; Price:</strong>{" "}
                                {x.market_info.available
                                  ? `₹${x.market_info.latest_price_inr_qtl}/qtl (${x.market_info.arrival_date ?? "latest"}, ${x.market_info.scope} level) · Mandis: ${x.market_info.nearby_markets.join(", ")}`
                                  : "No recent mandi price record available for this crop in the selected region."}
                              </p>
                              <Link
                                to={`/mandi-prices?commodity=${encodeURIComponent(x.display_name ?? cropTitle(x.crop))}${r.location.state ? `&state=${encodeURIComponent(r.location.state)}` : ""}${r.location.district ? `&district=${encodeURIComponent(r.location.district)}` : ""}`}
                                className="btn-ghost !px-2.5 !py-1 text-xs shrink-0"
                              >
                                View Market Prices
                              </Link>
                            </div>
                          )}

                          <p className="text-sm text-forest-950/85">{x.recommendation_reason ?? x.explanation.summary}</p>
                          {x.limitations && x.limitations.length > 0 && (
                            <ul className="list-disc pl-5 text-xs text-amber-900">
                              {x.limitations.map((lim) => <li key={lim}>{lim}</li>)}
                            </ul>
                          )}
                          {x.data_sources && x.data_sources.length > 0 && (
                            <p className="text-[11px] text-forest-950/60">Sources: {x.data_sources.join(" · ")}</p>
                          )}
                          {x.explanation.fit.length > 0 && (
                            <details className="text-sm">
                              <summary className="cursor-pointer font-semibold text-forest-800">Compare your inputs with {cropTitle(x.crop)} in the dataset</summary>
                              <div className="mt-2 overflow-x-auto">
                                <table className="w-full min-w-[420px] text-left">
                                  <thead><tr className="text-forest-950/60"><th className="py-1.5">Input</th><th>Your value</th><th>Typical range</th><th>Fit</th></tr></thead>
                                  <tbody>
                                    {x.explanation.fit.map((fi) => (
                                      <tr key={fi.feature} className="border-t border-cream-200">
                                        <td className="py-1.5">{fi.label}</td><td>{fi.value}{fi.unit && ` ${fi.unit}`}</td>
                                        <td>{fi.typical_low} – {fi.typical_high}</td>
                                        <td><StatusPill status={fi.status === "within" ? "medium" : "high"} label={fi.status === "within" ? "Within" : fi.status === "below" ? "Below" : "Above"} /></td>
                                      </tr>
                                    ))}
                                  </tbody>
                                </table>
                              </div>
                            </details>
                          )}
                        </article>
                      );
                    })
                  )}
                </div>
              ))}

              {r.not_recommended_popular && r.not_recommended_popular.length > 0 && (
                <div className="card space-y-2 border-amber-200 bg-amber-50/50">
                  <h2 className="text-lg font-bold text-forest-900">Why some popular / high-ML crops were not recommended</h2>
                  <ul className="space-y-1.5 text-xs text-forest-950/85">
                    {r.not_recommended_popular.map((nr) => (
                      <li key={nr.crop}>
                        <strong>{nr.crop}</strong>{nr.ml_confidence_pct != null ? ` (ML ${nr.ml_confidence_pct}%)` : ""}: {nr.reasons.join(" ")}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
            <div className="card lg:col-span-2 lg:self-start">
              <h2 className="text-xl font-bold text-forest-900">Suitability scores</h2>
            <div className="mt-3 h-56" aria-label="Bar chart of the top 3 model scores">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={cropChart} layout="vertical" margin={{ left: 8, right: 40 }}>
                  <XAxis type="number" domain={[0, 100]} unit="%" tick={{ fontSize: 12 }} />
                  <YAxis type="category" dataKey="name" width={90} tick={{ fontSize: 13 }} />
                  <Tooltip formatter={(v: number) => [`${v}%`, "Model score"]} />
                  <Bar dataKey="score" radius={[0, 6, 6, 0]}>
                    {cropChart.map((_, i) => <Cell key={i} fill={RANK_COLORS[i]} />)}
                    <LabelList dataKey="score" position="right" formatter={(v: number) => `${v}%`} style={{ fontSize: 12 }} />
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
          </div>
        </section>

        <section className="grid gap-6 lg:grid-cols-2">
          <div className="card">
            <div className="flex items-center justify-between"><h2 className="text-xl font-bold text-forest-900">Soil nutrient status</h2><Link to="/soil" className="text-sm font-semibold text-forest-700 underline">Full analysis</Link></div>
            <div className="mt-3 h-56" aria-label="Bar chart of soil parameter positions">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={soilChart} margin={{ left: -10, right: 10 }}>
                  <XAxis dataKey="name" tick={{ fontSize: 12 }} />
                  <YAxis domain={[0, 100]} unit="%" tick={{ fontSize: 12 }} />
                  <Tooltip formatter={(_v: number, _n: string, item) => {
                    const d = (item?.payload ?? {}) as { label?: string; value?: number };
                    return [`${d.label ?? ""} (value ${d.value ?? ""})`, "Status"];
                  }} />
                  <Bar dataKey="percent" radius={[6, 6, 0, 0]}>
                    {soilChart.map((s) => <Cell key={s.name} fill={STATUS_COLOR[s.status]} />)}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
            <div className="mt-2 flex flex-wrap gap-2">{r.soil_analysis.parameters.map((p) => <span key={p.key} className="flex items-center gap-1.5 text-sm">{p.key === "ph" ? "pH" : p.label.split(" ")[0]} <StatusPill status={p.status} label={p.status_label} /></span>)}</div>
            <p className="hint">Bars show where each value sits in its range. N, P, K status is relative to the training dataset; pH uses standard soil-test bands.</p>
          </div>

          <div className="card">
            <div className="flex items-center justify-between"><h2 className="text-xl font-bold text-forest-900">Fertilizer suggestions</h2><Link to="/fertilizer" className="text-sm font-semibold text-forest-700 underline">Details</Link></div>
            <div className="mt-3 space-y-3">
              {r.fertilizer.suggestions.length === 0 && <p className="text-sm text-forest-950/80">{r.fertilizer.notes[0] ?? "No fertilizer type suggested."}</p>}
              {r.fertilizer.suggestions.map((s) => (
                <div key={s.nutrient} className="rounded-xl bg-leaf-100 p-3 text-sm"><p className="font-bold text-forest-900">{s.fertilizer}</p><p className="text-forest-950/80">{s.reason}</p></div>
              ))}
            </div>
            <p className="mt-3 text-xs text-forest-950/70">{r.fertilizer.disclaimer}</p>
          </div>
        </section>

        <section className="grid gap-6 lg:grid-cols-2">
          <div className="card">
            <h2 className="text-xl font-bold text-forest-900">Input summary</h2>
            <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
              {Object.entries(r.inputs).map(([k, v]) => (<div key={k} className="contents"><dt className="text-forest-950/60">{NAMES[k]}</dt><dd className="font-semibold">{v}{UNITS[k] ?? ""}</dd></div>))}
              <dt className="text-forest-950/60">Location</dt><dd className="font-semibold">{loc || "not specified"}</dd>
              <dt className="text-forest-950/60">Soil value source</dt><dd className="font-semibold">{soilSourceLabel}</dd>
            </dl>
          </div>
          <div className="card">
            <h2 className="text-xl font-bold text-forest-900">Weather summary</h2>
            <ul className="mt-3 space-y-1.5 text-sm">
              <li><strong>Temperature and humidity:</strong> {ws.mode === "automatic" ? `fetched from ${ws.source_label}` : "entered manually"}</li>
              {ws.mode === "automatic" && <>
                <li><strong>Data type:</strong> {ws.data_kind}</li>
                <li><strong>Observed:</strong> {fmtTime(ws.observed_at)}</li>
                <li><strong>Retrieved:</strong> {fmtTime(ws.retrieved_at)}</li>
              </>}
              <li><strong>Rainfall:</strong> {r.inputs.rainfall} mm, entered manually (see why on the recommendation form)</li>
              <li><strong>Soil source:</strong> {soilSourceLabel}; this is user-declared and not independently verified.</li>
            </ul>
            <p className="hint">Analysis generated {fmtTime(r.generated_at)}.</p>
          </div>
        </section>
        <p className="text-center text-xs text-forest-950/60">Academic decision-support prototype. Not a substitute for advice from agricultural experts.</p>
      </div>
    </>
  );
}
