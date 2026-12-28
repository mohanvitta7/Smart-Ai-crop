import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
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

  const [searchParams] = useSearchParams();
  const [state, setState] = useState(() => searchParams.get("state") ?? "");
  const [district, setDistrict] = useState(() => searchParams.get("district") ?? "");
  const [city, setCity] = useState("");
  const [market, setMarket] = useState("");
  const [cropSearch, setCropSearch] = useState("");
  const [commodity, setCommodity] = useState(() => searchParams.get("commodity") ?? "");
  const [variety, setVariety] = useState("");
  const [grade, setGrade] = useState("");
  const [dateRange, setDateRange] = useState("all");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [sortBy, setSortBy] = useState("date_desc");
  const [page, setPage] = useState(1);
  const [days, setDays] = useState<7 | 30 | 90>(30);
  const [selectedMandi, setSelectedMandi] = useState<Record<string, any> | null>(null);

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
      mandiApi.prices({
        ...baseFilters,
        date_range: dateRange !== "all" ? dateRange : undefined,
        start_date: dateRange === "custom" && startDate ? startDate : undefined,
        end_date: dateRange === "custom" && endDate ? endDate : undefined,
        sort_by: sortBy,
        page,
        page_size: 20,
      }),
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
  }, [state, district, city, market, commodity, variety, grade, dateRange, startDate, endDate, sortBy, page, days]);

  const reset = () => {
    setState(""); setDistrict(""); setCity(""); setMarket("");
    setCropSearch(""); setCommodity(""); setVariety(""); setGrade("");
    setDateRange("all"); setStartDate(""); setEndDate("");
    setSortBy("date_desc"); setPage(1); setSelectedMandi(null);
  };

  const quickCrops = ["Chilli", "Tomato", "Onion", "Paddy", "Groundnut", "Cotton", "Bengal Gram", "Maize", "Wheat"];
  const items = (prices?.items ?? []) as Record<string, any>[];
  const summary = prices?.summary as Record<string, number | null> | undefined;
  const firstModal = items[0]?.modal_price_inr ?? null;
  const maxModal = summary?.highest_modal_price ?? null;
  const minModal = summary?.lowest_modal_price ?? null;
  const localModal = summary?.local_district_price ?? null;
  const priceDiff = summary?.price_difference ?? null;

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
        dateRange={dateRange}
        startDate={startDate}
        endDate={endDate}
        sortBy={sortBy}
        onStateChange={(v) => { setState(v); setDistrict(""); setPage(1); }}
        onDistrictChange={(v) => { setDistrict(v); setPage(1); }}
        onCityChange={(v) => { setCity(v); setPage(1); }}
        onMarketChange={(v) => { setMarket(v); setPage(1); }}
        onCropSearchChange={setCropSearch}
        onCommodityChange={(v) => { setCommodity(v); setVariety(""); setGrade(""); setPage(1); }}
        onVarietyChange={(v) => { setVariety(v); setPage(1); }}
        onGradeChange={(v) => { setGrade(v); setPage(1); }}
        onDateRangeChange={(v) => { setDateRange(v); setPage(1); }}
        onStartDateChange={(v) => { setStartDate(v); setPage(1); }}
        onEndDateChange={(v) => { setEndDate(v); setPage(1); }}
        onSortChange={setSortBy}
        onReset={reset}
      />
      <Notice tone="info" title="Wholesale Mandi Price Note">
        <p>These prices are wholesale mandi prices. The actual price received by a farmer may vary depending on crop quality, variety, grade, transportation, commission and other market charges.</p>
      </Notice>
      {maxModal != null && (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="card !p-4 border-leaf-200 bg-leaf-100/35">
            <span className="text-xs font-semibold text-forest-950/60">Highest Modal Price</span>
            <p className="mt-1 text-2xl font-bold text-forest-900">₹{maxModal.toLocaleString()}<span className="text-xs font-normal text-forest-950/65"> /qtl</span></p>
          </div>
          <div className="card !p-4">
            <span className="text-xs font-semibold text-forest-950/60">Lowest Modal Price</span>
            <p className="mt-1 text-2xl font-bold text-bark-600">₹{minModal?.toLocaleString() ?? "—"}<span className="text-xs font-normal text-forest-950/65"> /qtl</span></p>
          </div>
          <div className="card !p-4">
            <span className="text-xs font-semibold text-forest-950/60">{district ? `${district} Market Price` : "Selected District Price"}</span>
            <p className="mt-1 text-2xl font-bold text-forest-800">{localModal != null ? `₹${localModal.toLocaleString()}` : "Select district"}<span className="text-xs font-normal text-forest-950/65">{localModal != null ? " /qtl" : ""}</span></p>
          </div>
          <div className="card !p-4">
            <span className="text-xs font-semibold text-forest-950/60">Spread vs Highest Mandi</span>
            <p className="mt-1 text-2xl font-bold text-forest-900">{priceDiff != null ? `₹${priceDiff.toLocaleString()}` : "—"}<span className="text-xs font-normal text-forest-950/65">{priceDiff != null ? " /qtl" : ""}</span></p>
          </div>
        </div>
      )}
      <div className="grid gap-6 lg:grid-cols-2">
        <StateTopMarkets data={topState} selectedState={state} onSelectMarket={setSelectedMandi} />
        <IndiaTopMarkets data={topIndia} onSelectMarket={setSelectedMandi} />
      </div>
      {selectedMandi && (
        <section className="card border-forest-600/30 bg-leaf-100/40 space-y-2 text-sm">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-lg font-bold text-forest-900">Mandi Details: {selectedMandi.market}</h3>
            <button type="button" onClick={() => setSelectedMandi(null)} className="btn-ghost !py-1 text-xs">Close</button>
          </div>
          <p className="text-xs text-forest-950/80">
            <strong>Location:</strong> {selectedMandi.district}, {selectedMandi.state} · <strong>Commodity:</strong> {selectedMandi.commodity} ({selectedMandi.variety}, {selectedMandi.grade})
          </p>
          <p className="text-xs text-forest-950/85">
            <strong>Modal Price:</strong> ₹{selectedMandi.modal_price_inr}/qtl · <strong>Min–Max:</strong> ₹{selectedMandi.min_price_inr ?? "—"}–₹{selectedMandi.max_price_inr ?? "—"}/qtl · <strong>Reported:</strong> {selectedMandi.arrival_date}
          </p>
          <button type="button" onClick={() => { setMarket(selectedMandi.market); setPage(1); }} className="btn-primary !py-1.5 text-xs">
            Filter Historical Chart &amp; Table to {selectedMandi.market}
          </button>
        </section>
      )}
      {!loading && items.length === 0 && (
        <Notice tone="warn" title="No price records found">
          <p>No verified mandi price information is currently available for this crop and location.</p>
        </Notice>
      )}
      <CurrentPriceTable data={prices} loading={loading} page={page} onPageChange={setPage} />
      <PriceHistoryChart
        history={history}
        days={days}
        onDaysChange={setDays}
        state={state}
        district={district}
        commodity={commodity}
        market={market}
        availableMarkets={markets.map((m) => m.market)}
        onMarketChange={(m) => { setMarket(m); setPage(1); }}
      />
      <MarketComparison availableMarkets={markets} commodity={commodity} variety={variety} days={days} />
      <TransportProfitCalculator defaultModalPrice={firstModal} />
    </div>
  );
}
