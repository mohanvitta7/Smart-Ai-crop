export function LocationSelector({
  states,
  districts,
  cities,
  markets,
  state,
  district,
  city,
  market,
  onStateChange,
  onDistrictChange,
  onCityChange,
  onMarketChange,
}: {
  states: { code: number; name: string; price_record_count: number }[];
  districts: { code: number | null; name: string; price_record_count: number }[];
  cities: string[];
  markets: { market: string; district: string | null; state: string; city: string | null }[];
  state: string;
  district: string;
  city: string;
  market: string;
  onStateChange: (v: string) => void;
  onDistrictChange: (v: string) => void;
  onCityChange: (v: string) => void;
  onMarketChange: (v: string) => void;
}) {
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <div>
        <label className="label" htmlFor="mp-state">State / UT (All India)</label>
        <select id="mp-state" className="field" value={state} onChange={(e) => onStateChange(e.target.value)}>
          <option value="">All India ({states.length} States/UTs)</option>
          {states.map((s) => (
            <option key={s.code} value={s.name}>
              {s.name}{s.price_record_count > 0 ? ` (${s.price_record_count})` : ""}
            </option>
          ))}
        </select>
      </div>
      <div>
        <label className="label" htmlFor="mp-dist">District</label>
        <select id="mp-dist" className="field" value={district} onChange={(e) => onDistrictChange(e.target.value)} disabled={!state}>
          <option value="">{state ? "All Districts" : "Select a State first"}</option>
          {districts.map((d) => (
            <option key={d.name} value={d.name}>
              {d.name}{d.price_record_count > 0 ? ` (${d.price_record_count})` : ""}
            </option>
          ))}
        </select>
      </div>
      <div>
        <label className="label" htmlFor="mp-city">City / Town</label>
        <select id="mp-city" className="field" value={city} onChange={(e) => onCityChange(e.target.value)} disabled={cities.length === 0}>
          <option value="">{cities.length ? "All Mapped Cities" : "No city breakdown"}</option>
          {cities.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
      </div>
      <div>
        <label className="label" htmlFor="mp-mkt">Individual Mandi</label>
        <select id="mp-mkt" className="field" value={market} onChange={(e) => onMarketChange(e.target.value)}>
          <option value="">All Registered Mandis ({markets.length})</option>
          {(state ? markets : markets.slice(0, 150)).map((m) => <option key={`${m.state}-${m.market}`} value={m.market}>{m.market}</option>)}
        </select>
      </div>
    </div>
  );
}
