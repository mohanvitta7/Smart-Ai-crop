import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { apiV2 } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { Notice, PageHeader, fmtTime } from "../components/ui";
import { MetricTile, QualityBadge } from "../components/QualityBadge";
import type { DashboardSummary, District, Subdistrict } from "../types";

const SOIL_TYPES = ["Clay Loam", "Red Loam", "Red Sandy Loam", "Black Cotton", "Alluvial", "Sandy Loam", "Loam"];
const SEASONS = ["Kharif", "Rabi", "Zaid"] as const;

export default function Dashboard() {
  const { t } = useI18n();
  const [state, setState] = useState("Andhra Pradesh");
  const [districts, setDistricts] = useState<(District & { coord_quality?: string })[]>([]);
  const [district, setDistrict] = useState("Guntur");
  const [mandals, setMandals] = useState<Subdistrict[]>([]);
  const [mandal, setMandal] = useState("");
  const [season, setSeason] = useState<(typeof SEASONS)[number]>("Kharif");
  const [areaAcres, setAreaAcres] = useState("2");
  const [soilType, setSoilType] = useState("");
  const [ph, setPh] = useState("");
  const [nKg, setNKg] = useState("");
  const [pKg, setPKg] = useState("");
  const [kKg, setKKg] = useState("");
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [data, setData] = useState<DashboardSummary | null>(null);

  useEffect(() => {
    apiV2.districts(state).then((res) => {
      setDistricts(res.districts);
      if (!res.districts.some((d) => d.name === district)) {
        setDistrict(res.districts[0]?.name ?? "");
      }
    }).catch((e: Error) => setErr(e.message));
  }, [state]);

  useEffect(() => {
    setMandals([]);
    setMandal("");
    const dObj = districts.find((d) => d.name === district);
    if (!dObj) return;
    apiV2.mandals(dObj.code).then((res) => setMandals(res.mandals)).catch(() => undefined);
  }, [district, districts]);

  const loadDashboard = async (e?: FormEvent) => {
    e?.preventDefault();
    if (!district) return;
    setLoading(true);
    setErr(null);
    try {
      const payload: Record<string, unknown> = {
        state,
        district,
        mandal: mandal || null,
        season,
        area_acres: Number(areaAcres) || 1,
        soil_type: soilType || null,
        ph: ph !== "" ? Number(ph) : null,
        n_kg_ha: nKg !== "" ? Number(nKg) : null,
        p_kg_ha: pKg !== "" ? Number(pKg) : null,
        k_kg_ha: kKg !== "" ? Number(kKg) : null,
        include_live_external: true,
      };
      const res = await Promise.race([
        apiV2.dashboardSummary(payload),
        new Promise<never>((_, reject) =>
          setTimeout(() => reject(new Error("Dashboard request timed out after 25s. Click Retry or refresh.")), 25000)
        ),
      ]);
      setData(res);
    } catch (error) {
      setErr((error as Error).message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (district && !data && !loading) {
      loadDashboard();
    }
  }, [district]);

  const moistureChart =
    (data?.weather?.soil_moisture?.depths ?? [])
      .filter((d: { vwc_pct: number | null }) => d.vwc_pct != null)
      .map((d: { label: string; vwc_pct: number }) => ({ name: d.label.split(" (")[0], pct: d.vwc_pct }));

  const seasonalChart =
    (data?.seasonal_climate?.monthly_breakdown ?? []).map((m: { month: number; precip_mm_month: number; t2m_c: number }) => ({
      name: `M${m.month}`,
      rain: m.precip_mm_month,
      temp: m.t2m_c,
    }));

  const topCrop = data?.recommendations?.recommendations?.[0];

  return (
    <>
      <PageHeader
        title={t("dash.title")}
        subtitle={t("dash.subtitle")}
      >
        <div className="flex flex-wrap gap-2">
          <Link to="/mandi-prices" className="btn-primary">Nationwide Mandi Prices</Link>
          <Link to="/data-sources" className="btn-ghost">{t("dash.dataTransparency")}</Link>
        </div>
      </PageHeader>

      <div className="mx-auto max-w-6xl space-y-6 px-4 py-8">
        {/* 1. Location & Context Selector */}
        <form onSubmit={loadDashboard} className="card space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-xl font-bold text-forest-900">{t("dash.locHeader")}</h2>
            <span className="text-xs font-semibold text-forest-700">AP (28 Districts) · Telangana (33 Districts)</span>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            <div>
              <label className="label" htmlFor="d-state">{t("dash.state")}</label>
              <select id="d-state" className="field" value={state} onChange={(e) => setState(e.target.value)}>
                <option value="Andhra Pradesh">Andhra Pradesh</option>
                <option value="Telangana">Telangana</option>
              </select>
            </div>
            <div>
              <label className="label" htmlFor="d-dist">{t("dash.district")}</label>
              <select id="d-dist" className="field" value={district} onChange={(e) => setDistrict(e.target.value)}>
                {districts.map((d) => <option key={d.code} value={d.name}>{d.name}</option>)}
              </select>
            </div>
            <div>
              <label className="label" htmlFor="d-mandal">{t("dash.mandal")}</label>
              <select id="d-mandal" className="field" value={mandal} onChange={(e) => setMandal(e.target.value)}>
                <option value="">District HQ / Any</option>
                {mandals.map((m) => <option key={m.code} value={m.name}>{m.name}</option>)}
              </select>
            </div>
            <div>
              <label className="label" htmlFor="d-season">{t("dash.season")}</label>
              <select id="d-season" className="field" value={season} onChange={(e) => setSeason(e.target.value as (typeof SEASONS)[number])}>
                {SEASONS.map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            </div>
            <div>
              <label className="label" htmlFor="d-area">{t("dash.area")}</label>
              <input id="d-area" type="number" min="0.1" step="0.1" className="field" value={areaAcres} onChange={(e) => setAreaAcres(e.target.value)} />
            </div>
          </div>

          <details className="rounded-xl border border-cream-200 bg-cream-50 p-3 text-sm">
            <summary className="cursor-pointer font-semibold text-forest-800">Optional: Enter Soil Health Card Lab Values (kg/ha) — never fabricated when blank</summary>
            <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
              <div>
                <label className="label" htmlFor="d-st">Soil Type</label>
                <select id="d-st" className="field" value={soilType} onChange={(e) => setSoilType(e.target.value)}>
                  <option value="">Auto (SoilGrids)</option>
                  {SOIL_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
                </select>
              </div>
              <div><label className="label" htmlFor="d-ph">pH</label><input id="d-ph" type="number" step="0.1" className="field" value={ph} onChange={(e) => setPh(e.target.value)} placeholder="Auto / 6.5" /></div>
              <div><label className="label" htmlFor="d-n">N (kg/ha)</label><input id="d-n" type="number" className="field" value={nKg} onChange={(e) => setNKg(e.target.value)} placeholder="e.g. 240" /></div>
              <div><label className="label" htmlFor="d-p">P (kg/ha)</label><input id="d-p" type="number" className="field" value={pKg} onChange={(e) => setPKg(e.target.value)} placeholder="e.g. 18" /></div>
              <div><label className="label" htmlFor="d-k">K (kg/ha)</label><input id="d-k" type="number" className="field" value={kKg} onChange={(e) => setKKg(e.target.value)} placeholder="e.g. 190" /></div>
            </div>
          </details>

          <div className="flex flex-wrap items-center gap-3">
            <button type="submit" className="btn-primary" disabled={loading}>
              {loading ? "Loading live intelligence…" : t("dash.refresh")}
            </button>
            {data?.location?.nearest_station && (
              <span className="text-xs text-forest-950/70">
                Nearest node: <strong>{data.location.nearest_station.name}</strong> ({data.location.nearest_station.distance_km} km away)
              </span>
            )}
          </div>
        </form>

        {err && <Notice tone="error" title="Dashboard error"><p>{err}</p></Notice>}
        {loading && !data && <div className="card text-center text-sm text-forest-950/70">Fetching live weather, soil moisture, NASA POWER climate normals, and SoilGrids…</div>}

        {data && (
          <>
            {/* DATA UPDATED — Farmer-friendly freshness & schedule indicators */}
            {data.data_updated && (
              <section className="card space-y-3 border-leaf-200 bg-leaf-100/40" aria-label="Data freshness summary">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-lg font-bold text-forest-900">{t("dash.dataUpdated")}</h2>
                  <span className="text-xs text-forest-950/70">
                    Next daily full sync: <strong>{fmtTime(data.data_updated.next_daily_5am_ist)}</strong>
                  </span>
                </div>
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
                  <div className="rounded-xl bg-white p-3 border border-cream-200">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-forest-900">Weather</span>
                      <QualityBadge status={data.data_updated.weather_freshness} />
                    </div>
                    <p className="mt-1 text-forest-950/80">Observed: <strong>{fmtTime(data.data_updated.weather_observed_at)}</strong></p>
                    <p className="text-forest-950/60">
                      {data.data_updated.weather_freshness === "LIVE" ? "Live station/provider: " : "Model-grid estimate (~11 km): "}
                      {data.data_updated.weather_source}
                    </p>
                  </div>
                  <div className="rounded-xl bg-white p-3 border border-cream-200">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-forest-900">Soil Information</span>
                      <QualityBadge status={data.data_updated.soil_freshness} />
                    </div>
                    <p className="mt-1 text-forest-950/80">Lab / map date: <strong>{fmtTime(data.data_updated.soil_recorded_at)}</strong></p>
                    <p className="text-forest-950/60">{data.data_updated.soil_source} (not daily updated)</p>
                  </div>
                  <div className="rounded-xl bg-white p-3 border border-cream-200">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-forest-900">Rainfall</span>
                      <QualityBadge status={data.data_updated.rainfall_freshness} />
                    </div>
                    <p className="mt-1 text-forest-950/80">Latest: <strong>{fmtTime(data.data_updated.rainfall_observed_at)}</strong></p>
                    <p className="text-forest-950/60">Seasonal baseline uses historical climate</p>
                  </div>
                  <div className="rounded-xl bg-white p-3 border border-cream-200">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-forest-900">Market Prices</span>
                      <QualityBadge status={data.data_updated.market_freshness} />
                    </div>
                    <p className="mt-1 text-forest-950/80">Latest date: <strong>{data.data_updated.market_price_date ?? "No recent market arrival"}</strong></p>
                    <p className="text-forest-950/60">Last sync: {fmtTime(data.data_updated.last_successful_sync_ist)}</p>
                  </div>
                </div>
              </section>
            )}

            {/* 2 & 3. Real-Time Weather & Soil Moisture */}
            <section className="grid gap-6 lg:grid-cols-2">
              <div className="card space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-xl font-bold text-forest-900">Real-Time Weather</h2>
                  <QualityBadge status={data.weather.quality_status} />
                </div>
                {data.weather.available ? (
                  <>
                    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                      <MetricTile label="Temperature" value={`${data.weather.current.temperature_c ?? "n/a"} °C`} />
                      <MetricTile label="Humidity" value={`${data.weather.current.humidity_pct ?? "n/a"}%`} />
                      <MetricTile label="Rainfall (cur)" value={`${data.weather.current.rainfall_mm ?? "n/a"} mm`} />
                      <MetricTile label="Wind" value={`${data.weather.current.wind_speed_kph ?? "n/a"} km/h`} sub={data.weather.current.wind_direction_cardinal ?? ""} />
                      <MetricTile label="Pressure" value={`${data.weather.current.pressure_hpa ?? "n/a"} hPa`} />
                      <MetricTile label="FAO ET₀" value={`${data.weather.current.et0_mm_day ?? "n/a"} mm/d`} />
                    </div>
                    <p className="text-xs text-forest-950/65">
                      Source: {data.weather.source_label} ({data.weather.geo_resolution}). Observed: {fmtTime(data.weather.current.observed_at)}. Next 7-day rain: <strong>{data.weather.next_7d_rainfall_mm ?? "n/a"} mm</strong>.
                    </p>
                    {data.weather.fallback_used && <Notice tone="warn"><p>{data.weather.fallback_reason}</p></Notice>}
                    {data.weather.alerts?.length > 0 && (
                      <div className="space-y-2">
                        {data.weather.alerts.map((a: { title: string; message: string }, idx: number) => (
                          <Notice key={idx} tone="warn" title={a.title}><p>{a.message}</p></Notice>
                        ))}
                      </div>
                    )}
                  </>
                ) : <Notice tone="error"><p>{data.weather.message ?? "Weather unavailable."}</p></Notice>}
              </div>

              <div className="card space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-xl font-bold text-forest-900">Soil Moisture & Seasonal Climate</h2>
                  <QualityBadge status={data.weather.soil_moisture?.quality_status} />
                </div>
                {moistureChart.length > 0 ? (
                  <div className="h-44">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={moistureChart} layout="vertical" margin={{ left: 10, right: 20 }}>
                        <XAxis type="number" domain={[0, 60]} unit="%" tick={{ fontSize: 11 }} />
                        <YAxis type="category" dataKey="name" width={85} tick={{ fontSize: 11 }} />
                        <Tooltip formatter={(v: number) => [`${v}% VWC`, "Model estimate"]} />
                        <Bar dataKey="pct" radius={[0, 6, 6, 0]}>
                          {moistureChart.map((_: unknown, i: number) => <Cell key={i} fill={["#6DBB82", "#2E8556", "#14412A"][i] ?? "#2E8556"} />)}
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                ) : <p className="text-sm text-forest-950/70">Model soil moisture unavailable for this coordinate.</p>}
                <p className="text-xs text-forest-950/60">{data.weather.soil_moisture?.source}</p>

                {data.seasonal_climate?.available && (
                  <div className="rounded-xl bg-leaf-100 p-3 text-xs">
                    <div className="flex items-center justify-between">
                      <strong>{season} Historical Climate ({data.seasonal_climate.period})</strong>
                      <QualityBadge status="HISTORICAL" />
                    </div>
                    <p className="mt-1">Avg Temp: <strong>{data.seasonal_climate.avg_temp_c}°C</strong> · Avg Humidity: <strong>{data.seasonal_climate.avg_humidity_pct}%</strong> · Seasonal Rainfall: <strong>{data.seasonal_climate.total_rainfall_mm} mm</strong></p>
                    {seasonalChart.length > 0 && (
                      <div className="mt-2 h-24">
                        <ResponsiveContainer width="100%" height="100%">
                          <BarChart data={seasonalChart}>
                            <XAxis dataKey="name" tick={{ fontSize: 10 }} />
                            <YAxis tick={{ fontSize: 10 }} width={35} />
                            <Tooltip />
                            <Bar dataKey="rain" fill="#2E8556" radius={[4, 4, 0, 0]} name="Monthly Rain (mm)" />
                          </BarChart>
                        </ResponsiveContainer>
                      </div>
                    )}
                  </div>
                )}
              </div>
            </section>

            {/* 4. Soil Health Overview */}
            <section className="card space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-xl font-bold text-forest-900">Soil Health Assessment (ICAR Standards)</h2>
                  <p className="text-xs text-forest-950/65">Texture: <strong>{data.soil.assessment.soil_type}</strong> · Overall: <strong>{data.soil.assessment.overall_health}</strong> ({data.soil.assessment.available_parameter_count}/{data.soil.assessment.total_parameters} parameters available)</p>
                </div>
                <QualityBadge status={data.soil.soilgrids_estimate?.available ? "ESTIMATED" : "UNAVAILABLE"} label={data.soil.soilgrids_estimate?.available ? "SOILGRIDS 250M EST." : "LAB ENTRY NEEDED"} />
              </div>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
                {data.soil.assessment.parameters.map((p) => (
                  <MetricTile
                    key={p.key}
                    label={p.key}
                    value={p.value == null ? "—" : `${p.value} ${p.unit === "pH" ? "" : p.unit}`}
                    sub={p.status_label}
                    status={p.status === "unavailable" ? "UNAVAILABLE" : p.status === "low" ? "AUTH_REQUIRED" : "ESTIMATED"}
                  />
                ))}
              </div>
              {data.soil.assessment.data_completeness_warning && (
                <Notice tone="info"><p>{data.soil.assessment.data_completeness_warning}</p></Notice>
              )}
            </section>

            {/* 5. Top 3 Eligible 4-Month Crop Recommendations */}
            <section className="card space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-2xl font-bold text-forest-900">Top 3 Suitable Short-Duration Crops ({season})</h2>
                  <p className="text-xs text-forest-950/65">Strict ≤120-day window enforced · Engine: {data.recommendations.ml_engine} · Confidence: <strong>{data.recommendations.confidence}</strong></p>
                </div>
                <QualityBadge status="ESTIMATED" label={`CONFIDENCE: ${data.recommendations.confidence}`} />
              </div>

              <div className="grid gap-4 md:grid-cols-3">
                {data.recommendations.recommendations.map((c) => (
                  <article key={c.slug} className="rounded-2xl border border-leaf-200 bg-leaf-100/50 p-4 space-y-2">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <p className="text-xs font-bold uppercase text-forest-700">Rank #{c.rank}</p>
                        <h3 className="text-xl font-bold text-forest-900">{c.crop}</h3>
                      </div>
                      <span className="rounded-full bg-forest-800 px-3 py-1 text-sm font-bold text-white">{c.suitability_score}%</span>
                    </div>
                    <p className="text-xs text-forest-950/75">Duration: <strong>{c.growing_duration_days}</strong> (≤120 days)</p>
                    {c.recommended_variety && (
                      <p className="text-xs text-forest-950/80">Variety: <strong>{c.recommended_variety.name}</strong> ({c.recommended_variety.duration_days}d)</p>
                    )}
                    <div className="grid grid-cols-2 gap-2 pt-1 text-xs">
                      <div className="rounded-lg bg-white p-2">Soil fit: <strong>{c.soil_compatibility_score}%</strong></div>
                      <div className="rounded-lg bg-white p-2">Weather fit: <strong>{c.weather_compatibility_score}%</strong></div>
                    </div>
                    <p className="text-[11px] text-forest-950/60">Harvest: {c.expected_harvest_period}</p>
                    <Link to={`/recommend?state=${encodeURIComponent(state)}&district=${encodeURIComponent(district)}`} className="btn-primary w-full !py-2 text-xs">
                      Run Crop ML Analysis
                    </Link>
                  </article>
                ))}
              </div>

              <details className="rounded-xl border border-cream-200 bg-cream-50 p-3 text-xs">
                <summary className="cursor-pointer font-semibold text-forest-800">
                  View {data.recommendations.excluded_crops.length} excluded crops (exceed 120-day limit or regional filter)
                </summary>
                <div className="mt-2 grid gap-2 sm:grid-cols-2">
                  {data.recommendations.excluded_crops.map((ex) => (
                    <div key={ex.slug} className="rounded-lg bg-white p-2.5 border border-cream-200">
                      <strong>{ex.crop}</strong> ({ex.duration_days} days): {ex.reason}
                    </div>
                  ))}
                </div>
              </details>
            </section>

            {/* 6, 7, 8, 9. Weather Alerts, Irrigation, Disease Risk */}
            <section className="grid gap-6 lg:grid-cols-2">
              <div className="card space-y-3">
                <div className="flex items-center justify-between">
                  <h2 className="text-xl font-bold text-forest-900">Weather Alerts &amp; Sowing Advice</h2>
                  <QualityBadge status={data.weather.available ? "LIVE" : "UNAVAILABLE"} />
                </div>
                <p className="rounded-xl bg-leaf-100 p-3 text-xs text-forest-900">
                  <strong>Sowing Guidance:</strong> {data.weather_alerts?.sowing_advice ?? "Monitor local 7-day forecast before sowing."}
                </p>
                {(data.weather_alerts?.alerts ?? []).length === 0 ? (
                  <p className="text-xs text-forest-950/70">No severe rainfall, heatwave, or dry-spell alerts triggered for the next 7 days.</p>
                ) : (
                  <div className="space-y-2">
                    {(data.weather_alerts?.alerts ?? []).map((al: { type: string; title: string; message: string; severity: string }) => (
                      <div key={al.type} className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs">
                        <strong className="text-amber-950">{al.title}</strong>
                        <p className="mt-0.5 text-amber-900">{al.message}</p>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="card space-y-3">
                <div className="flex items-center justify-between">
                  <h2 className="text-xl font-bold text-forest-900">Irrigation & Disease Risk</h2>
                  <QualityBadge status="ESTIMATED" />
                </div>
                <div className="rounded-xl bg-leaf-100 p-3 text-sm">
                  <p className="font-bold text-forest-900">Irrigation: {data.irrigation.action.replace(/_/g, " ")}</p>
                  <p className="mt-1 text-xs text-forest-950/80">{data.irrigation.summary}</p>
                  <p className="mt-1 text-xs">Weekly need: <strong>{data.irrigation.weekly_crop_demand_mm} mm</strong> · Net irrigation: <strong>{data.irrigation.net_irrigation_7d_mm} mm</strong> (~{data.irrigation.estimated_liters_per_acre_7d?.toLocaleString()} L/acre)</p>
                </div>
                <div className="space-y-2">
                  {data.disease_risk.risks.slice(0, 2).map((rk) => (
                    <div key={rk.disease_or_pest} className="rounded-xl border border-cream-200 p-3 text-xs">
                      <div className="flex items-center justify-between">
                        <strong className="text-forest-900">{rk.disease_or_pest}</strong>
                        <QualityBadge status={rk.risk_level === "HIGH" ? "AUTH_REQUIRED" : rk.risk_level === "MODERATE" ? "DELAYED" : "LIVE"} label={`${rk.risk_level} RISK`} />
                      </div>
                      <p className="mt-1 text-forest-950/75">{rk.preventive_actions}</p>
                    </div>
                  ))}
                </div>
                <p className="text-[11px] text-forest-950/60">{data.disease_risk.disclaimer}</p>
              </div>
            </section>

            {/* 10, 11, 12. Yield, Fertilizer Totals & Market Status */}
            <section className="grid gap-6 md:grid-cols-3">
              <div className="card space-y-2">
                <div className="flex items-center justify-between">
                  <h2 className="text-lg font-bold text-forest-900">Yield Estimate</h2>
                  <QualityBadge status={data.yield_prediction.quality_status} />
                </div>
                {data.yield_prediction.available ? (
                  <>
                    <p className="font-display text-2xl font-bold text-forest-900">
                      {data.yield_prediction.estimated_yield_qtl_per_acre.expected} qtl/acre
                    </p>
                    <p className="text-xs text-forest-950/70">
                      Range: {data.yield_prediction.estimated_yield_qtl_per_acre.min}–{data.yield_prediction.estimated_yield_qtl_per_acre.max} qtl/acre · Total ({areaAcres} ac): <strong>{data.yield_prediction.estimated_total_production_qtl.expected} qtl</strong>
                    </p>
                    <p className="text-[11px] text-forest-950/60">{data.yield_prediction.basis_source}</p>
                  </>
                ) : <p className="text-xs text-forest-950/70">{data.yield_prediction.message}</p>}
              </div>

              <div className="card space-y-2">
                <div className="flex items-center justify-between">
                  <h2 className="text-lg font-bold text-forest-900">Stage-Wise Nutrients</h2>
                  <QualityBadge status="ESTIMATED" />
                </div>
                <p className="text-xs text-forest-950/80">
                  Total for {areaAcres} ac: <strong>N {data.fertilizer.nutrient_totals_kg?.N?.value ?? "—"} kg</strong> · <strong>P₂O₅ {data.fertilizer.nutrient_totals_kg?.P2O5?.value ?? "—"} kg</strong> · <strong>K₂O {data.fertilizer.nutrient_totals_kg?.K2O?.value ?? "—"} kg</strong>
                </p>
                <p className="text-xs text-forest-950/65">{data.fertilizer.stages?.length ?? 0} application stages + organic alternatives available.</p>
                <Link to="/fertilizer" className="text-xs font-semibold text-forest-700 underline">View fertilizer guidance</Link>
              </div>

              <div className="card space-y-2">
                <div className="flex items-center justify-between">
                  <h2 className="text-lg font-bold text-forest-900">Market & Profit</h2>
                  <QualityBadge status={data.market.quality_status} />
                </div>
                {data.market.prices.length > 0 ? (
                  <p className="text-xs">Latest modal price: <strong>₹{data.market.prices[0].modal_price_inr}/qtl</strong> at {data.market.prices[0].market} ({data.market.prices[0].price_date})</p>
                ) : (
                  <p className="text-xs text-forest-950/70">{data.market.note}</p>
                )}
                <Link to={`/market?state=${encodeURIComponent(state)}&crop=${topCrop?.slug ?? ""}`} className="btn-ghost w-full !py-2 text-xs">
                  Open Profit Calculator
                </Link>
              </div>
            </section>

            {/* 13. Monthly Climate Profile (Jan-Dec) & District Agricultural Profile */}
            <section className="grid gap-6 lg:grid-cols-2">
              <div className="card space-y-3">
                <div className="flex items-center justify-between">
                  <h2 className="text-lg font-bold text-forest-900">Monthly Climate Profile (Jan–Dec)</h2>
                  <QualityBadge status={data.climate_profile?.available ? "HISTORICAL" : "UNAVAILABLE"} />
                </div>
                {data.climate_profile?.available && data.climate_profile.months.length > 0 ? (
                  <>
                    <p className="text-xs text-forest-950/70">
                      {data.climate_profile.source} · {data.climate_profile.period} · {data.climate_profile.geo_resolution}
                    </p>
                    <div className="h-52">
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart data={data.climate_profile.months.map((m) => ({
                          m: ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][m.month - 1] ?? String(m.month),
                          rain: m.precip_mm_month ?? 0,
                          temp: m.t2m_c ?? 0,
                        }))}>
                          <XAxis dataKey="m" tick={{ fontSize: 11 }} />
                          <YAxis tick={{ fontSize: 11 }} />
                          <Tooltip />
                          <Bar dataKey="rain" name="Monthly Rainfall (mm)" fill="#2E8556" radius={[4, 4, 0, 0]} />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  </>
                ) : (
                  <p className="text-sm text-forest-950/70">
                    {data.climate_profile?.message ?? "Historical climate data is currently unavailable for this location."}
                  </p>
                )}
              </div>

              <div className="card space-y-3">
                <div className="flex items-center justify-between">
                  <h2 className="text-lg font-bold text-forest-900">District Agricultural Profile ({district})</h2>
                  <QualityBadge status={data.district_agriculture?.major_crops?.length ? "HISTORICAL" : "UNAVAILABLE"} />
                </div>
                {data.district_agriculture?.agro_climatic_zone && (
                  <p className="text-xs text-forest-950/75">
                    <strong>Agro-climatic zone:</strong> {data.district_agriculture.agro_climatic_zone}
                    {data.district_agriculture.major_soil_type ? ` · Major soils: ${data.district_agriculture.major_soil_type}` : ""}
                  </p>
                )}
                {data.district_agriculture?.major_crops && data.district_agriculture.major_crops.length > 0 ? (
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead>
                        <tr className="border-b border-cream-200 text-forest-950/60">
                          <th className="py-1.5">Crop</th><th>Season</th><th>Year</th><th>Benchmark Yield</th>
                        </tr>
                      </thead>
                      <tbody>
                        {data.district_agriculture.major_crops.map((mc, i) => (
                          <tr key={`${mc.crop_slug}-${mc.season}-${i}`} className="border-t border-cream-200">
                            <td className="py-1.5 font-semibold capitalize">{mc.crop_slug}</td>
                            <td>{mc.season}</td>
                            <td>{mc.year}</td>
                            <td>{mc.yield_qtl_per_acre} qtl/ac</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                    <p className="mt-2 text-[11px] text-forest-950/60">
                      Scope: {data.district_agriculture.scope}-level benchmarks ({data.district_agriculture.major_crops[0].source}).
                    </p>
                  </div>
                ) : (
                  <p className="text-sm text-forest-950/70">No district crop benchmark records stored yet for {district}.</p>
                )}
              </div>
            </section>
          </>
        )}
      </div>
    </>
  );
}
