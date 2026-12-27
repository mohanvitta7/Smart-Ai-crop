import { fmtTime } from "../ui";
import { QualityBadge } from "../QualityBadge";
import { useI18n } from "../../lib/i18n";

export function MarketFreshness({ sync }: { sync: Record<string, any> | null }) {
  const { t } = useI18n();
  if (!sync) return null;
  const status = sync.freshness_status || "Awaiting new market data";
  const badge =
    status === "Latest available" ? "LIVE"
      : status === "Awaiting new market data" ? "DELAYED"
      : status === "Delayed market data" ? "HISTORICAL"
      : "AUTH_REQUIRED";

  return (
    <section className="card border-leaf-200 bg-gradient-to-br from-leaf-100/50 to-white shadow-sm space-y-3 text-xs" aria-label="Market data freshness">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-bold text-forest-900">{t("mandi.freshness")}:</span>
          <QualityBadge status={badge} label={status} />
          <span className="rounded-full bg-white/90 border border-cream-200 px-2.5 py-0.5 text-[11px] font-medium text-forest-900">
            3h Sync (IST): {(sync.schedule_ist ?? ["06:00 AM", "09:00 AM", "12:00 PM", "03:00 PM", "06:00 PM"]).join(" · ")}
          </span>
        </div>
        <span className="text-forest-950/70">
          Source: <strong>AGMARKNET (data.gov.in · {sync.resource_id})</strong> · Unit: <strong>INR / quintal</strong>
        </span>
      </div>
      <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl bg-white p-3 border border-cream-200">
          <span className="text-forest-950/60 block">Latest Arrival Date</span>
          <strong className="mt-0.5 block text-sm text-forest-900">{sync.latest_arrival_date ?? "None stored yet"}</strong>
        </div>
        <div className="rounded-xl bg-white p-3 border border-cream-200">
          <span className="text-forest-950/60 block">Last Successful Fetch</span>
          <strong className="mt-0.5 block text-sm text-forest-900">{fmtTime(sync.last_sync_at)}</strong>
        </div>
        <div className="rounded-xl bg-white p-3 border border-cream-200">
          <span className="text-forest-950/60 block">Coverage Stored</span>
          <strong className="mt-0.5 block text-sm text-forest-900">
            {sync.states_covered ?? 0} states · {sync.markets_covered ?? 0} mandis · {sync.commodities_covered ?? 0} crops
          </strong>
        </div>
        <div className="rounded-xl bg-white p-3 border border-cream-200">
          <span className="text-forest-950/60 block">Total Price Records</span>
          <strong className="mt-0.5 block text-sm text-forest-900">{(sync.total_price_records ?? 0).toLocaleString()}</strong>
        </div>
      </div>
      {!sync.api_key_configured && (
        <p className="text-alert-600 font-medium">
          DATA_GOV_IN_API_KEY is not configured on the backend — automated AGMARKNET sync is paused (no prices are fabricated).
        </p>
      )}
    </section>
  );
}
