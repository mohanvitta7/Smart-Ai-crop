import { useEffect, useState, type FormEvent } from "react";
import { apiV2 } from "../lib/api";
import { Notice, PageHeader, fmtTime } from "../components/ui";
import { MetricTile, QualityBadge } from "../components/QualityBadge";

const ADMIN_KEY_STORAGE = "smartcrop:admin-key";

export default function AdminMonitoring() {
  const [adminKey, setAdminKey] = useState(() => sessionStorage.getItem(ADMIN_KEY_STORAGE) || "");
  const [keyInput, setKeyInput] = useState(() => sessionStorage.getItem(ADMIN_KEY_STORAGE) || "");
  const [authErr, setAuthErr] = useState<string | null>(null);
  const [sync, setSync] = useState<Record<string, any> | null>(null);
  const [sources, setSources] = useState<Record<string, any> | null>(null);
  const [runningJob, setRunningJob] = useState<string | null>(null);
  const [runMsg, setRunMsg] = useState<string | null>(null);

  const load = (key = adminKey) => {
    apiV2.sources().then(setSources).catch(() => undefined);
    if (!key.trim()) {
      setSync(null);
      return;
    }
    setAuthErr(null);
    apiV2
      .adminSyncStatus(key.trim())
      .then((res) => {
        setSync(res);
        setAuthErr(null);
      })
      .catch((e: Error) => {
        setSync(null);
        setAuthErr(e.message);
      });
  };

  useEffect(() => {
    load();
  }, [adminKey]);

  const submitKey = (e: FormEvent) => {
    e.preventDefault();
    const cleaned = keyInput.trim();
    sessionStorage.setItem(ADMIN_KEY_STORAGE, cleaned);
    setAdminKey(cleaned);
  };

  const logout = () => {
    sessionStorage.removeItem(ADMIN_KEY_STORAGE);
    setAdminKey("");
    setKeyInput("");
    setSync(null);
    setAuthErr(null);
  };

  const triggerSync = async (jobId: string) => {
    if (!adminKey.trim()) return;
    setRunningJob(jobId);
    setRunMsg(null);
    try {
      const res = await apiV2.adminSyncRun(jobId, adminKey.trim());
      setRunMsg(res.summary || `Completed ${jobId} (${res.status})`);
      load();
    } catch (e) {
      setRunMsg((e as Error).message);
    } finally {
      setRunningJob(null);
    }
  };

  const jobs = (sync?.jobs ?? []) as Record<string, any>[];
  const reports = (sync?.recent_reports ?? []) as Record<string, any>[];
  const srcList = (sources?.sources ?? []) as Record<string, any>[];
  const workingCount = srcList.filter((s) => ["LIVE", "HISTORICAL", "ESTIMATED", "DELAYED"].includes(s.access_status)).length;
  const failedCount = srcList.length - workingCount;

  return (
    <>
      <PageHeader
        title="Admin Data Synchronisation Monitor"
        subtitle="Restricted technical console for Asia/Kolkata (IST) scheduler health, daily 5:00 AM IST sync audit trail, and provider recovery."
      >
        {sync && (
          <div className="flex items-center gap-2">
            <button
              type="button"
              className="btn-primary"
              disabled={runningJob !== null}
              onClick={() => triggerSync("daily_full_sync_5am_ist")}
            >
              {runningJob === "daily_full_sync_5am_ist" ? "Running Daily Sync…" : "Run Full Sync Now"}
            </button>
            <button type="button" className="btn-ghost" onClick={logout}>Lock</button>
          </div>
        )}
      </PageHeader>

      <div className="mx-auto max-w-6xl space-y-6 px-4 py-8">
        {!sync && (
          <form onSubmit={submitKey} className="card max-w-md space-y-3">
            <h2 className="text-lg font-bold text-forest-900">Administrator Authentication Required</h2>
            <p className="text-xs text-forest-950/70">
              Ordinary farmers cannot view or trigger administrative sync jobs. Enter the server <code>ADMIN_API_KEY</code> to unlock.
            </p>
            <input
              type="password"
              className="field"
              placeholder="Enter ADMIN_API_KEY"
              value={keyInput}
              onChange={(e) => setKeyInput(e.target.value)}
            />
            {authErr && <Notice tone="error"><p>{authErr}</p></Notice>}
            <button type="submit" className="btn-primary">Unlock Admin Monitor</button>
          </form>
        )}

        {sync && (
          <>
            <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
              <MetricTile
                label="Scheduler Status"
                value={sync.scheduler_alive ? "ACTIVE" : sync.scheduler_enabled ? "STANDBY" : "DISABLED"}
                sub={`Timezone: ${sync.timezone ?? "Asia/Kolkata"}`}
                status={sync.scheduler_alive ? "LIVE" : "DELAYED"}
              />
              <MetricTile label="Working Sources" value={workingCount} sub={`of ${srcList.length} total sources`} status="LIVE" />
              <MetricTile label="Gated / Unavailable" value={failedCount} sub="Auth or TLS restricted" status="AUTH_REQUIRED" />
              <MetricTile
                label="Next 5:00 AM IST Sync"
                value={sync.next_daily_5am_ist ? new Date(sync.next_daily_5am_ist).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "05:00 IST"}
                sub={sync.last_successful_sync_ist ? `Last success: ${fmtTime(sync.last_successful_sync_ist)}` : "No sync run recorded yet"}
              />
            </div>

            <div className="grid grid-cols-2 gap-4 md:grid-cols-2">
              <MetricTile label="Mandi Price Records" value={(sync.mandi_records_count ?? 0).toLocaleString()} sub="AGMARKNET stored observations" />
              <MetricTile label="Database Engine" value={String(sync.db_dialect ?? "sqlite").toUpperCase()} sub="Active backend storage" />
            </div>

            {runMsg && <Notice tone="info" title="Synchronisation Result"><p>{runMsg}</p></Notice>}

            <section className="card space-y-3">
              <h2 className="text-xl font-bold text-forest-900">Automated Update Schedules (All 61 AP &amp; Telangana Districts)</h2>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[720px] text-left text-xs">
                  <thead className="border-b border-cream-200 uppercase text-forest-950/60">
                    <tr>
                      <th className="py-2">Job</th>
                      <th>Cadence</th>
                      <th>Status</th>
                      <th>Last Run (IST)</th>
                      <th>Next Run (IST)</th>
                      <th>New / Dup</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {jobs.map((j) => (
                      <tr key={j.job_id} className="border-b border-cream-200">
                        <td className="py-2 font-semibold text-forest-900">{j.label}</td>
                        <td>{j.cadence_label}</td>
                        <td>
                          <QualityBadge
                            status={j.last_status === "success" ? "LIVE" : j.last_status === "partial" ? "DELAYED" : j.last_status === "failed" ? "AUTH_REQUIRED" : "HISTORICAL"}
                            label={String(j.last_status).toUpperCase()}
                          />
                        </td>
                        <td>{fmtTime(j.last_run_ist)}</td>
                        <td>{fmtTime(j.next_run_ist)}</td>
                        <td>{j.last_new_records} / {j.last_duplicates_skipped}</td>
                        <td>
                          <button
                            type="button"
                            className="btn-ghost !px-2.5 !py-1 text-[11px]"
                            disabled={runningJob !== null}
                            onClick={() => triggerSync(j.job_id)}
                          >
                            {runningJob === j.job_id ? "…" : "Run"}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            <section className="card space-y-3">
              <h2 className="text-xl font-bold text-forest-900">Synchronisation Audit History &amp; Quality Warnings</h2>
              {reports.length === 0 ? (
                <p className="text-sm text-forest-950/70">No synchronisation runs recorded yet.</p>
              ) : (
                <div className="space-y-2">
                  {reports.map((r) => (
                    <article key={r.id} className="rounded-xl border border-cream-200 bg-cream-50 p-3 text-xs space-y-1">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <strong className="text-forest-900">{r.job_id} ({r.trigger_type})</strong>
                        <div className="flex items-center gap-2">
                          <span>{fmtTime(r.started_at_ist)}</span>
                          <QualityBadge status={r.status === "success" ? "LIVE" : r.status === "partial" ? "DELAYED" : "AUTH_REQUIRED"} label={String(r.status).toUpperCase()} />
                        </div>
                      </div>
                      <p>{r.summary}</p>
                      {r.failed_sources?.length > 0 && (
                        <p className="text-alert-600"><strong>Failed / Gated:</strong> {r.failed_sources.join(" | ")}</p>
                      )}
                      {r.quality_warnings?.length > 0 && (
                        <p className="text-bark-600"><strong>Warnings:</strong> {r.quality_warnings.join(" | ")}</p>
                      )}
                    </article>
                  ))}
                </div>
              )}
            </section>
          </>
        )}
      </div>
    </>
  );
}
