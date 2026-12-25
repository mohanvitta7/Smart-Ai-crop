import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { apiV2 } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { Notice, PageHeader } from "../components/ui";
import { QualityBadge } from "../components/QualityBadge";
import type { PlannerPreview, SavedPlan } from "../types";

export default function Planner() {
  const { t } = useI18n();
  const [params] = useSearchParams();
  const [crops, setCrops] = useState<Record<string, any>[]>([]);
  const [cropSlug, setCropSlug] = useState(params.get("crop") || "rice");
  const [state, setState] = useState(params.get("state") || "Andhra Pradesh");
  const [district] = useState(params.get("district") || "Guntur");
  const [season] = useState(params.get("season") || "Kharif");
  const [sowingDate, setSowingDate] = useState(new Date().toISOString().slice(0, 10));
  const [areaAcres, setAreaAcres] = useState("2");
  const [preview, setPreview] = useState<PlannerPreview | null>(null);
  const [plans, setPlans] = useState<SavedPlan[]>([]);
  const [activePlan, setActivePlan] = useState<SavedPlan | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    apiV2.cropCatalog(true).then((r) => setCrops(r.crops)).catch(() => undefined);
    apiV2.listPlans().then((r) => {
      setPlans(r.plans);
      if (r.plans.length) setActivePlan(r.plans[0]);
    }).catch(() => undefined);
  }, []);

  const loadPreview = async (e?: FormEvent) => {
    e?.preventDefault();
    setErr(null);
    try {
      const p = await apiV2.previewPlan({
        crop_slug: cropSlug,
        sowing_date: sowingDate,
        area_acres: Number(areaAcres) || 1,
      });
      setPreview(p);
    } catch (error) {
      setErr((error as Error).message);
    }
  };

  useEffect(() => {
    if (cropSlug) loadPreview();
  }, [cropSlug, sowingDate]);

  const savePlan = async () => {
    setSaving(true);
    setErr(null);
    try {
      const created = await apiV2.createPlan({
        crop_slug: cropSlug,
        sowing_date: sowingDate,
        state,
        district,
        season,
        area_acres: Number(areaAcres) || 1,
      });
      setPlans((prev) => [created, ...prev]);
      setActivePlan(created);
    } catch (error) {
      setErr((error as Error).message);
    } finally {
      setSaving(false);
    }
  };

  const toggleTask = async (taskId: number, completed: boolean) => {
    try {
      const updated = await apiV2.updateTask(taskId, completed);
      setActivePlan(updated);
      setPlans((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
    } catch (error) {
      setErr((error as Error).message);
    }
  };

  return (
    <>
      <PageHeader
        title={t("plan.title")}
        subtitle={t("plan.subtitle")}
      />
      <div className="mx-auto max-w-6xl space-y-6 px-4 py-8">
        {err && <Notice tone="error"><p>{err}</p></Notice>}

        <form onSubmit={loadPreview} className="card grid gap-3 sm:grid-cols-2 lg:grid-cols-6 items-end">
          <div className="lg:col-span-2">
            <label className="label" htmlFor="p-crop">Eligible 4-Month Crop (≤120 days)</label>
            <select id="p-crop" className="field" value={cropSlug} onChange={(e) => setCropSlug(e.target.value)}>
              {crops.map((c) => (
                <option key={c.slug} value={c.slug}>
                  {c.display_name} ({c.duration_min_days}–{c.duration_max_days}d)
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="label" htmlFor="p-sow">Sowing Date</label>
            <input id="p-sow" type="date" className="field" value={sowingDate} onChange={(e) => setSowingDate(e.target.value)} />
          </div>
          <div>
            <label className="label" htmlFor="p-state">State</label>
            <select id="p-state" className="field" value={state} onChange={(e) => setState(e.target.value)}>
              <option>Andhra Pradesh</option>
              <option>Telangana</option>
            </select>
          </div>
          <div>
            <label className="label" htmlFor="p-area">Area (ac)</label>
            <input id="p-area" type="number" min="0.1" step="0.1" className="field" value={areaAcres} onChange={(e) => setAreaAcres(e.target.value)} />
          </div>
          <button type="button" onClick={savePlan} className="btn-primary" disabled={saving}>
            {saving ? "Saving…" : t("plan.save")}
          </button>
        </form>

        {preview && (
          <section className="space-y-4">
            <div className="card flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-2xl font-bold text-forest-900">{preview.crop_name}</h2>
                <p className="text-sm text-forest-950/75">
                  Variety: <strong>{preview.variety_name ?? "Regional standard"}</strong> · Duration: <strong>{preview.duration_days} days</strong> · Seed rate: <strong>{preview.seed_rate_kg_acre ?? "Check KVK"}</strong>
                </p>
              </div>
              <div className="text-right text-sm">
                <p className="text-forest-950/60">Expected harvest window</p>
                <p className="font-bold text-forest-900">{preview.expected_harvest_start} → {preview.expected_harvest_end}</p>
              </div>
            </div>

            <div className="grid gap-4 md:grid-cols-2">
              {preview.months.map((m) => (
                <article key={m.month_number} className="card space-y-3">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <p className="text-xs font-bold uppercase text-forest-700">Month {m.month_number} · {m.stage_name}</p>
                      <h3 className="text-lg font-bold text-forest-900">{m.title}</h3>
                    </div>
                    <QualityBadge status="HISTORICAL" label={`${m.start_date.slice(5)} → ${m.end_date.slice(5)}`} />
                  </div>
                  <ul className="space-y-1.5 text-sm">
                    {m.tasks.map((t, idx) => (
                      <li key={idx} className="flex items-start gap-2 rounded-lg bg-cream-50 p-2">
                        <span className="mt-0.5 text-forest-700 font-bold">•</span>
                        <span className="flex-1">{t.title}</span>
                        <span className="text-[11px] text-forest-950/55 whitespace-nowrap">{t.due_date.slice(5)}</span>
                      </li>
                    ))}
                  </ul>
                  <div className="grid gap-2 rounded-xl bg-leaf-100/70 p-3 text-xs">
                    <p><strong>Irrigation:</strong> {m.irrigation_note}</p>
                    <p><strong>Nutrients:</strong> {m.nutrient_note}</p>
                    <p><strong>Monitoring:</strong> {m.monitoring_note}</p>
                  </div>
                </article>
              ))}
            </div>
          </section>
        )}

        {/* Saved Plans Interactive Tracker */}
        <section className="card space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-xl font-bold text-forest-900">Your Saved Plans & Task Tracker</h2>
            <span className="text-xs text-forest-950/60">{plans.length} saved plan(s)</span>
          </div>
          {plans.length === 0 ? (
            <p className="text-sm text-forest-950/70">Click <strong>Save &amp; Track Plan</strong> above to start tracking real cultivation tasks and upcoming alerts in the database.</p>
          ) : (
            <div className="grid gap-4 lg:grid-cols-3">
              <div className="space-y-2">
                {plans.map((p) => (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => setActivePlan(p)}
                    className={`w-full rounded-xl border p-3 text-left text-sm transition-colors ${activePlan?.id === p.id ? "border-forest-700 bg-leaf-100" : "border-cream-200 bg-cream-50 hover:bg-leaf-100/50"}`}
                  >
                    <p className="font-bold text-forest-900">{p.crop_name}</p>
                    <p className="text-xs text-forest-950/70">{p.location.district ?? p.location.state} · {p.area_acres} ac · Sown {p.sowing_date}</p>
                    <div className="mt-2 h-2 overflow-hidden rounded-full bg-cream-200">
                      <div className="h-full bg-forest-700" style={{ width: `${p.progress_pct}%` }} />
                    </div>
                    <p className="mt-1 text-[11px] font-semibold">{p.completed_tasks}/{p.total_tasks} tasks ({p.progress_pct}%)</p>
                  </button>
                ))}
              </div>
              {activePlan && (
                <div className="lg:col-span-2 space-y-3">
                  {activePlan.upcoming_alerts.length > 0 && (
                    <Notice tone="warn" title="Upcoming / Due Tasks">
                      <ul className="list-disc pl-4 text-xs">
                        {activePlan.upcoming_alerts.map((a) => (
                          <li key={a.id}>{a.due_date}: {a.title}</li>
                        ))}
                      </ul>
                    </Notice>
                  )}
                  <div className="max-h-96 space-y-1.5 overflow-y-auto pr-1">
                    {activePlan.tasks.map((t) => (
                      <label key={t.id} className={`flex cursor-pointer items-start gap-3 rounded-lg border p-2.5 text-sm ${t.completed ? "border-leaf-200 bg-leaf-100/50 line-through text-forest-950/60" : "border-cream-200 bg-white"}`}>
                        <input
                          type="checkbox"
                          className="mt-1 h-4 w-4 accent-forest-700"
                          checked={t.completed}
                          onChange={(e) => toggleTask(t.id, e.target.checked)}
                        />
                        <div className="flex-1">
                          <span className="block font-medium">{t.title}</span>
                          <span className="text-[11px] text-forest-950/60">Month {t.month_number} · {t.due_date} · {t.category}</span>
                        </div>
                      </label>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </section>
      </div>
    </>
  );
}
