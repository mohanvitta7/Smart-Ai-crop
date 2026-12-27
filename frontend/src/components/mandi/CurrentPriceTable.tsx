import { fmtTime } from "../ui";
import { useI18n } from "../../lib/i18n";

export function CurrentPriceTable({
  data,
  loading,
  page,
  onPageChange,
}: {
  data: Record<string, any> | null;
  loading: boolean;
  page: number;
  onPageChange: (p: number) => void;
}) {
  const { t } = useI18n();
  const items = (data?.items ?? []) as Record<string, any>[];
  const totalPages = data?.total_pages ?? 1;

  return (
    <section className="card min-w-0 shadow-sm space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-xl font-bold text-forest-900">{t("mandi.tableTitle")}</h2>
        <span className="text-xs text-forest-950/65">{data?.total ?? 0} record(s) · Page {page} of {totalPages}</span>
      </div>
      {loading ? (
        <p className="text-sm text-forest-950/70">Loading mandi prices…</p>
      ) : items.length === 0 ? (
        <p className="text-sm text-forest-950/70">No mandi price records match these filters.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[920px] text-left text-xs">
            <thead className="border-b border-cream-200 uppercase text-forest-950/60">
              <tr>
                <th className="py-2">State</th>
                <th>District</th>
                <th>Market</th>
                <th>Commodity</th>
                <th>Variety / Grade</th>
                <th>Min (₹)</th>
                <th>Max (₹)</th>
                <th>Modal (₹/qtl)</th>
                <th>Arrival Date</th>
                <th>Fetched / Source</th>
              </tr>
            </thead>
            <tbody>
              {items.map((r) => (
                <tr key={r.id} className="border-b border-cream-200">
                  <td className="py-2">{r.state}</td>
                  <td>{r.district ?? "—"}</td>
                  <td className="font-semibold text-forest-900">{r.market}</td>
                  <td>{r.commodity}</td>
                  <td>{r.variety} · {r.grade}</td>
                  <td>{r.min_price_inr ?? "—"}</td>
                  <td>{r.max_price_inr ?? "—"}</td>
                  <td className="font-bold text-forest-800">
                    {r.modal_price_inr ?? "—"}
                    {r.msp_inr != null && (
                      <span className="block text-[10px] font-medium text-forest-950/65">
                        MSP ₹{r.msp_inr} ({r.msp_diff_inr >= 0 ? "+" : ""}{r.msp_diff_inr})
                      </span>
                    )}
                  </td>
                  <td>
                    {r.arrival_date}
                    {r.is_stale && <span className="ml-1 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-bold text-amber-900">Stale</span>}
                  </td>
                  <td className="text-forest-950/65">{fmtTime(r.fetched_at)} · {r.source}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {totalPages > 1 && (
        <div className="flex items-center justify-end gap-2">
          <button type="button" className="btn-ghost !py-1 text-xs" disabled={page <= 1} onClick={() => onPageChange(page - 1)}>Previous</button>
          <button type="button" className="btn-ghost !py-1 text-xs" disabled={page >= totalPages} onClick={() => onPageChange(page + 1)}>Next</button>
        </div>
      )}
    </section>
  );
}
