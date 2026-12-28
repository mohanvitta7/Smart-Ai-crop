import { LocationSelector } from "./LocationSelector";
import { CropSelector, type CommodityOption } from "./CropSelector";
import { VarietySelector } from "./VarietySelector";
import { useI18n } from "../../lib/i18n";

export function MarketFilters(props: {
  states: { code: number; name: string; price_record_count: number }[];
  districts: { code: number | null; name: string; price_record_count: number }[];
  cities: string[];
  markets: { market: string; district: string | null; state: string; city: string | null }[];
  commodities: CommodityOption[];
  state: string;
  district: string;
  city: string;
  market: string;
  cropSearch: string;
  commodity: string;
  variety: string;
  grade: string;
  dateRange: string;
  startDate: string;
  endDate: string;
  sortBy: string;
  onStateChange: (v: string) => void;
  onDistrictChange: (v: string) => void;
  onCityChange: (v: string) => void;
  onMarketChange: (v: string) => void;
  onCropSearchChange: (v: string) => void;
  onCommodityChange: (v: string) => void;
  onVarietyChange: (v: string) => void;
  onGradeChange: (v: string) => void;
  onDateRangeChange: (v: string) => void;
  onStartDateChange: (v: string) => void;
  onEndDateChange: (v: string) => void;
  onSortChange: (v: string) => void;
  onReset: () => void;
}) {
  const { t } = useI18n();
  const activeComm = props.commodities.find((c) => c.commodity === props.commodity);
  const varieties = activeComm?.varieties ?? [];
  const grades = activeComm?.grades ?? [];

  return (
    <section className="card min-w-0 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-xl font-bold text-forest-900">{t("mandi.filterTitle")}</h2>
        <button type="button" onClick={props.onReset} className="btn-ghost !py-1.5 text-xs">{t("mandi.resetFilters")}</button>
      </div>
      <LocationSelector
        states={props.states}
        districts={props.districts}
        cities={props.cities}
        markets={props.markets}
        state={props.state}
        district={props.district}
        city={props.city}
        market={props.market}
        onStateChange={props.onStateChange}
        onDistrictChange={props.onDistrictChange}
        onCityChange={props.onCityChange}
        onMarketChange={props.onMarketChange}
      />
      <div className="grid gap-3 lg:grid-cols-5 items-end">
        <div className="lg:col-span-2">
          <CropSelector
            commodities={props.commodities}
            search={props.cropSearch}
            selected={props.commodity}
            onSearchChange={props.onCropSearchChange}
            onSelect={props.onCommodityChange}
          />
        </div>
        <div className="lg:col-span-2">
          <VarietySelector
            varieties={varieties}
            grades={grades}
            variety={props.variety}
            grade={props.grade}
            onVarietyChange={props.onVarietyChange}
            onGradeChange={props.onGradeChange}
          />
        </div>
        <div>
          <label className="label" htmlFor="mp-sort">{t("mandi.sortByLabel")}</label>
          <select id="mp-sort" className="field" value={props.sortBy} onChange={(e) => props.onSortChange(e.target.value)}>
            <option value="date_desc">Latest arrival date</option>
            <option value="modal_desc">Highest modal price</option>
            <option value="modal_asc">Lowest modal price</option>
            <option value="market_asc">Market name (A–Z)</option>
          </select>
        </div>
      </div>
      <div className="grid gap-3 sm:grid-cols-3 items-end">
        <div>
          <label className="label" htmlFor="mp-daterange">{t("mandi.dateRangeLabel")}</label>
          <select id="mp-daterange" className="field" value={props.dateRange} onChange={(e) => props.onDateRangeChange(e.target.value)}>
            <option value="all">All Available Dates</option>
            <option value="latest">Latest Available Date</option>
            <option value="7d">Last 7 Days</option>
            <option value="30d">Last 30 Days</option>
            <option value="90d">Last 90 Days</option>
            <option value="custom">Custom Date Range</option>
          </select>
        </div>
        {props.dateRange === "custom" && (
          <>
            <div>
              <label className="label" htmlFor="mp-start">Start Date</label>
              <input id="mp-start" type="date" className="field" value={props.startDate} onChange={(e) => props.onStartDateChange(e.target.value)} />
            </div>
            <div>
              <label className="label" htmlFor="mp-end">End Date</label>
              <input id="mp-end" type="date" className="field" value={props.endDate} onChange={(e) => props.onEndDateChange(e.target.value)} />
            </div>
          </>
        )}
      </div>
    </section>
  );
}
