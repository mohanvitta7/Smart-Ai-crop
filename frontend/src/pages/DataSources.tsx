import { useEffect, useState } from "react";
import { apiV2 } from "../lib/api";
import { Notice, PageHeader, fmtTime } from "../components/ui";
import { MetricTile, QualityBadge } from "../components/QualityBadge";
import type { DataSourceEntry } from "../types";

export default function DataSources() {
  const [summary, setSummary] = useState<Record<string, number>>({});
  const [sources, setSources] = useState<DataSourceEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadErr, setLoadErr] = useState<string | null>(null);
  const [probing, setProbing] = useState<string | null>(null);
  const [probeResult, setProbeResult] = useState<Record<string, any> | null>(null);
  const [probeErr, setProbeErr] = useState<string | null>(null);

  const load = () => {
    setLoading(true);
    setLoadErr(null);
    apiV2.sources()
      .then((r) => {
        setSummary(r.summary ?? {});
        setSources(r.sources ?? []);
      })
      .catch((e: Error) => {
        setLoadErr(e.message || "Could not load data sources from backend.");
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
  }, []);

  const runProbe = async (id: string) => {
    if (probing !== null) return;
    setProbing(id);
    setProbeResult(null);
    setProbeErr(null);
    try {
      const res = await apiV2.probeSource(id);
      setProbeResult(res);
      load();
    } catch (e) {
      setProbeErr((e as Error).message || "Live probe requires Admin key on /admin/sync.");
    } finally {
      setProbing(null);
    }
  };

  return (
    <>
      <PageHeader
        title="Data Sources & Quality Transparency"
        subtitle="Honest live connectivity status of every official Indian and global agricultural API powering SmartCrop across India."
      />
      <div className="mx-auto max-w-6xl space-y-6 px-4 py-8">
        <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
          <MetricTile label="Total Sources Audited" value={summary.total ?? 0} />
          <MetricTile label="Active / Working" value={summary.live_or_active ?? 0} status="LIVE" />
          <MetricTile label="Auth / Key Required" value={summary.auth_required ?? 0} status="AUTH_REQUIRED" />
          <MetricTile label="Unavailable / Gated" value={summary.unavailable ?? 0} status="UNAVAILABLE" />
        </div>

        <Notice tone="info" title="Zero Fabrication Policy">
          <p>SmartCrop AI never disables TLS checks, never bypasses portal authentication, never generates fake live sensor readings, and strictly labels every value as <strong>LIVE</strong>, <strong>DELAYED</strong>, <strong>HISTORICAL</strong>, <strong>ESTIMATED</strong>, <strong>AUTH REQUIRED</strong>, or <strong>UNAVAILABLE</strong>.</p>
        </Notice>

        {loading && (
          <Notice tone="info" title="Loading live data sources…">
            <p>Connecting to the SmartCrop backend (cloud free-tier cold start may take up to 30 seconds).</p>
          </Notice>
        )}

        {loadErr && (
          <Notice tone="error" title="Could not load data sources">
            <p>{loadErr}</p>
            <button type="button" onClick={load} className="btn-primary mt-2 !py-1.5 text-xs">Retry</button>
          </Notice>
        )}

        {probeErr && (
          <Notice tone="warn" title="Admin Key Required for On-Demand Probing">
            <p>{probeErr} Use the Admin Sync Monitor to run authenticated probes; the cards below display the latest recorded backend probe results.</p>
          </Notice>
        )}

        {probeResult && (
          <Notice tone={probeResult.status === "success" ? "info" : "warn"} title={`Probe Result: ${probeResult.source_id}`}>
            <p>Status: <strong>{probeResult.status}</strong> · HTTP: <strong>{probeResult.http_status ?? "n/a"}</strong> · Latency: <strong>{probeResult.latency_ms ?? "n/a"} ms</strong> {probeResult.error_message ? `· ${probeResult.error_message}` : ""}</p>
          </Notice>
        )}

        <div className="grid gap-4 md:grid-cols-2">
          {sources.map((s) => {
            const li = s.last_ingestion as Record<string, any> | null;
            return (
              <article key={s.id} className="card space-y-2.5 text-sm">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h2 className="text-lg font-bold text-forest-900">{s.name}</h2>
                    <p className="text-xs text-forest-950/60">{s.category.replace(/_/g, " ")} · {s.update_frequency} · {s.auth_required ? "Auth required" : "Public / No key"}</p>
                  </div>
                  <QualityBadge status={s.access_status} />
                </div>
                {s.used_for && (
                  <p className="rounded-lg bg-leaf-100/70 px-3 py-2 text-xs text-forest-900">
                    <strong>Used for:</strong> {s.used_for}
                  </p>
                )}
                <p className="text-xs text-forest-950/80">{s.limitations}</p>
                <p className="text-xs text-forest-950/65">
                  <strong>Resolution:</strong> {s.geo_resolution} · <strong>Endpoint:</strong> <span className="break-all">{s.url}</span>
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {s.parameters.slice(0, 6).map((p) => (
                    <span key={p} className="rounded bg-cream-100 px-2 py-0.5 text-[11px] text-forest-900">{p}</span>
                  ))}
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-cream-200">
                  <div className="text-[11px] text-forest-950/65 space-y-0.5">
                    <div>
                      {li?.status ? `Last attempt: ${li.status} (HTTP ${li.http_status ?? "err"}) · ${fmtTime(li.started_at)}` : "Not probed yet in this DB"}
                    </div>
                    {li?.last_successful_at && (
                      <div>Last success (IST): <strong>{fmtTime(li.last_successful_at)}</strong></div>
                    )}
                    {li?.latest_observation_date && (
                      <div>Latest data date: <strong>{li.latest_observation_date}</strong></div>
                    )}
                  </div>
                  <button
                    type="button"
                    onClick={() => runProbe(s.id)}
                    disabled={probing !== null}
                    className="btn-ghost !px-3 !py-1.5 text-xs shrink-0"
                  >
                    {probing === s.id ? "Probing…" : "Probe Live"}
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      </div>
    </>
  );
}
