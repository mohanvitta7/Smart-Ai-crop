import { useEffect, useState } from "react";
import { mandiApi } from "../../lib/api";
import { Notice } from "../ui";
import { MarketFreshness } from "./MarketFreshness";
import { MarketFilters } from "./MarketFilters";
import { CurrentPriceTable } from "./CurrentPriceTable";
import { IndiaTopMarkets, StateTopMarkets } from "./TopMarketsTables";
import { PriceHistoryChart } from "./PriceHistoryChart";
import { MarketComparison } from "./MarketComparison";
import { TransportProfitCalculator } from "./TransportProfitCalculator";
import type { CommodityOption } from "./CropSelector";

export function MarketDashboard() {
  const [states, setStates] = useState<{ code: number; name: string; price_record_count: number }[]>([]);
  const [districts, setDistricts] = useState<{ code: number | null; name: string; price_record_count: number }[]>([]);
  const [cities, setCities] = useState<string[]>([]);
  const [markets, setMarkets] = useState<{ market: string; district: string | null; state: string; city: string | null }[]>([]);
  const [commodities, setCommodities] = useState<CommodityOption[]>([]);

  const [state, setState] = useState("");
  const [district, setDistrict] = useState("");
  const [city, setCity] = useState("");
  const [market, setMarket] = useState("");
  const [cropSearch, setCropSearch] = useState("");
  const [commodity, setCommodity] = useState("");
  const [variety, setVariety] = useState("");
  const [grade, setGrade] = useState("");
  const [sortBy, setSortBy] = useState("date_desc");
  const [page, setPage] = useState(1);
  const [days, setDays] = useState<7 | 30 | 90>(30);

  const [sync, setSync] = useState<Record<string, any> | null>(null);
  const [prices, setPrices] = useState<Record<string, any> | null>(null);
  const [topState, setTopState] = useState<Record<string, any> | null>(null);
  const [topIndia, setTopIndia] = useState<Record<string, any> | null>(null);
  const [history, setHistory] = useState<Record<string, any> | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    mandiApi.states().then((r) => setStates(r.states)).catch(() => undefined);
    mandiApi.syncStatus().then(setSync).catch(() => undefined);
  }, []);

  useEffect(() => {
    mandiApi.commodities(cropSearch || undefined).then((r) => setCommodities(r.commodities)).catch(() => undefined);
  }, [cropSearch]);

  useEffect(() => {
    setDistrict("");
    setCity("");
    setMarket("");
    if (state) {
      mandiApi.districts(state).then((r) => setDistricts(r.districts)).catch(() => setDistricts([]));
    } else {
      setDistricts([]);
    }
    mandiApi.cities(state || undefined).then((r) => setCities(r.cities)).catch(() => setCities([]));
    mandiApi.markets(state || undefined).then((r) => setMarkets(r.markets)).catch(() => setMarkets([]));
  }, [state]);

  useEffect(() => {
    setCity("");
    setMarket("");
    if (state) {
      mandiApi.cities(state, district || undefined).then((r) => setCities(r.cities)).catch(() => setCities([]));
      mandiApi.markets(state, district || undefined).then((r) => setMarkets(r.markets)).catch(() => setMarkets([]));
    }
  }, [district, state]);

  useEffect(() => {
    setLoading(true);
    setErr(null);
    const baseFilters = {
      state: state || undefined,
      district: district || undefined,
      city: city || undefined,
      market: market || undefined,
      commodity: commodity || undefined,
      variety: variety || undefined,
      grade: grade || undefined,
    };
    Promise.all([
      mandiApi.prices({ ...baseFilters, sort_by: sortBy, page, page_size: 20 }),
      state ? mandiApi.topState(state, commodity || undefined, variety || undefined, grade || undefined) : Promise.resolve(null),
      mandiApi.topIndia(commodity || undefined, variety || undefined, grade || undefined),
      mandiApi.history({ ...baseFilters, days }),
    ])
      .then(([p, ts, ti, h]) => {
        setPrices(p);
        setTopState(ts);
        setTopIndia(ti);
        setHistory(h);
      })
      .catch((e: Error) => setErr(e.message))
      .finally(() => setLoading(false));
  }, [state, district, city, market, commodity, variety, grade, sortBy, page, days]);

  const reset = () => {
    setState(""); setDistrict(""); setCity(""); setMarket("");
    setCropSearch(""); setCommodity(""); setVariety(""); setGrade("");
    setSortBy("date_desc"); setPage(1);
  };

  const quickCrops = ["Tomato", "Onion", "Potato", "Wheat", "Maize", "Cotton", "Groundnut", "Turmeric", "Soyabean"];
  const items = (prices?.items ?? []) as Record<string, any>[];
  const modalNums = items.map((r) => r.modal_price_inr).filter((v): v is number => typeof v === "number");
  const firstModal = modalNums[0] ?? null;
  const avgModal = modalNums.length ? Math.round(modalNums.reduce((a, b) => a + b, 0) / modalNums.length) : null;
  const maxModal = modalNums.length ? Math.max(...modalNums) : null;
  const minModal = modalNums.length ? Math.min(...modalNums) : null;

  return (
    <div className="mx-auto max-w-6xl space-y-6 overflow-x-hidden px-4 py-8">
      <MarketFreshness sync={sync} />
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs font-semibold uppercase tracking-wide text-forest-950/60">Quick Crops:</span>
        <button
          type="button"
          onClick={() => { setCommodity(""); setVariety(""); setGrade(""); setPage(1); }}
          className={`rounded-full border px-3 py-1 text-xs font-semibold transition-colors ${!commodity ? "border-forest-800 bg-forest-800 text-white" : "border-cream-200 bg-white text-forest-900 hover:bg-leaf-100"}`}
        >
          All
        </button>
        {quickCrops.map((c) => (
          <button
            key={c}
            type="button"
            onClick={() => { setCommodity(c); setVariety(""); setGrade(""); setPage(1); }}
            className={`rounded-full border px-3 py-1 text-xs font-semibold transition-colors ${commodity.toLowerCase() === c.toLowerCase() ? "border-forest-800 bg-forest-800 text-white" : "border-cream-200 bg-white text-forest-900 hover:bg-leaf-100"}`}
          >
            {c}
          </button>
        ))}
      </div>
      {err && <Notice tone="error" title="Error loading mandi data"><p>{err}</p></Notice>}
      <MarketFilters
        states={states}
        districts={districts}
        cities={cities}
        markets={markets}
        commodities={commodities}
        state={state}
        district={district}
        city={city}
        market={market}
        cropSearch={cropSearch}
        commodity={commodity}
        variety={variety}
        grade={grade}
        sortBy={sortBy}
        onStateChange={(v) => { setState(v); setPage(1); }}
        onDistrictChange={(v) => { setDistrict(v); setPage(1); }}
        onCityChange={(v) => { setCity(v); setPage(1); }}
        onMarketChange={(v) => { setMarket(v); setPage(1); }}
        onCropSearchChange={setCropSearch}
        onCommodityChange={(v) => { setCommodity(v); setVariety(""); setGrade(""); setPage(1); }}
        onVarietyChange={(v) => { setVariety(v); setPage(1); }}
        onGradeChange={(v) => { setGrade(v); setPage(1); }}
        onSortChange={setSortBy}
        onReset={reset}
      />
      {modalNums.length > 0 && (
        <div className="grid gap-3 sm:grid-cols-3">
          <div className="card !p-4 border-leaf-200 bg-leaf-100/35">
            <span className="text-xs font-semibold text-forest-950/60">Highest Modal (Current View)</span>
            <p className="mt-1 text-2xl font-bold text-forest-900">₹{maxModal?.toLocaleString()}<span className="text-xs font-normal text-forest-950/65"> /qtl</span></p>
          </div>
          <div className="card !p-4">
            <span className="text-xs font-semibold text-forest-950/60">Average Modal (Current View)</span>
            <p className="mt-1 text-2xl font-bold text-forest-800">₹{avgModal?.toLocaleString()}<span className="text-xs font-normal text-forest-950/65"> /qtl</span></p>
          </div>
          <div className="card !p-4">
            <span className="text-xs font-semibold text-forest-950/60">Lowest Modal (Current View)</span>
            <p className="mt-1 text-2xl font-bold text-bark-600">₹{minModal?.toLocaleString()}<span className="text-xs font-normal text-forest-950/65"> /qtl</span></p>
          </div>
        </div>
      )}
      <div className="grid gap-6 lg:grid-cols-2">
        <StateTopMarkets data={topState} selectedState={state} />
        <IndiaTopMarkets data={topIndia} />
      </div>
      <CurrentPriceTable data={prices} loading={loading} page={page} onPageChange={setPage} />
      <PriceHistoryChart history={history} days={days} onDaysChange={setDays} />
      <MarketComparison availableMarkets={markets} commodity={commodity} variety={variety} days={days} />
      <TransportProfitCalculator defaultModalPrice={firstModal} />
    </div>
  );
}
