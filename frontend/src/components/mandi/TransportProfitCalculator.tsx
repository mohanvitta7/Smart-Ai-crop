import { useEffect, useState } from "react";
import { QualityBadge } from "../QualityBadge";
import { useI18n } from "../../lib/i18n";

export function TransportProfitCalculator({ defaultModalPrice }: { defaultModalPrice?: number | null }) {
  const { t } = useI18n();
  const [modalPrice, setModalPrice] = useState(String(defaultModalPrice ?? 2400));
  const [edited, setEdited] = useState(false);
  const [qtyQtl, setQtyQtl] = useState("20");
  const [transport, setTransport] = useState("2500");
  const [loadingCost, setLoadingCost] = useState("800");
  const [otherCost, setOtherCost] = useState("500");

  useEffect(() => {
    if (defaultModalPrice != null && !edited) {
      setModalPrice(String(defaultModalPrice));
    }
  }, [defaultModalPrice, edited]);

  const gross = (Number(modalPrice) || 0) * (Number(qtyQtl) || 0);
  const totalExp = (Number(transport) || 0) + (Number(loadingCost) || 0) + (Number(otherCost) || 0);
  const netReturn = gross - totalExp;

  return (
    <section className="card shadow-sm space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-xl font-bold text-forest-900">{t("mandi.calcTitle")}</h2>
          <p className="text-xs text-forest-950/65">Estimate only — not a guaranteed selling price.</p>
        </div>
        <div className="flex items-center gap-2">
          {defaultModalPrice != null && edited && (
            <button
              type="button"
              onClick={() => { setModalPrice(String(defaultModalPrice)); setEdited(false); }}
              className="btn-ghost !py-1 !px-2.5 text-xs"
            >
              Use filtered ₹{defaultModalPrice.toLocaleString()}/qtl
            </button>
          )}
          <QualityBadge status="ESTIMATED" />
        </div>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <div><label className="label" htmlFor="tc-p">Modal Price (₹/qtl)</label><input id="tc-p" type="number" className="field" value={modalPrice} onChange={(e) => { setModalPrice(e.target.value); setEdited(true); }} /></div>
        <div><label className="label" htmlFor="tc-q">Quantity (quintals)</label><input id="tc-q" type="number" step="0.5" className="field" value={qtyQtl} onChange={(e) => setQtyQtl(e.target.value)} /></div>
        <div><label className="label" htmlFor="tc-t">Transport Cost (₹)</label><input id="tc-t" type="number" className="field" value={transport} onChange={(e) => setTransport(e.target.value)} /></div>
        <div><label className="label" htmlFor="tc-l">Loading/Unloading (₹)</label><input id="tc-l" type="number" className="field" value={loadingCost} onChange={(e) => setLoadingCost(e.target.value)} /></div>
        <div><label className="label" htmlFor="tc-o">Other Expenses (₹)</label><input id="tc-o" type="number" className="field" value={otherCost} onChange={(e) => setOtherCost(e.target.value)} /></div>
      </div>
      <div className="grid gap-3 sm:grid-cols-3 rounded-xl bg-leaf-100/60 p-4 text-sm">
        <div><span className="text-xs text-forest-950/65 block">Gross Value</span><strong className="text-lg text-forest-900">₹{gross.toLocaleString()}</strong></div>
        <div><span className="text-xs text-forest-950/65 block">Total Marketing Expenses</span><strong className="text-lg text-bark-600">₹{totalExp.toLocaleString()}</strong></div>
        <div><span className="text-xs text-forest-950/65 block">Estimated Net Return</span><strong className={`text-lg ${netReturn >= 0 ? "text-forest-800" : "text-alert-600"}`}>₹{netReturn.toLocaleString()}</strong></div>
      </div>
    </section>
  );
}
