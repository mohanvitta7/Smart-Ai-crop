export interface CommodityOption {
  commodity: string;
  normalized_name: string;
  varieties: string[];
  grades: string[];
  record_count: number;
}

export function CropSelector({
  commodities,
  search,
  selected,
  onSearchChange,
  onSelect,
}: {
  commodities: CommodityOption[];
  search: string;
  selected: string;
  onSearchChange: (v: string) => void;
  onSelect: (v: string) => void;
}) {
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <div>
        <label className="label" htmlFor="mp-crop-search">Search Crop / Commodity</label>
        <input
          id="mp-crop-search"
          className="field"
          placeholder="Search e.g. Tomato, Paddy, Cotton, Onion..."
          value={search}
          onChange={(e) => onSearchChange(e.target.value)}
        />
      </div>
      <div>
        <label className="label" htmlFor="mp-crop">Commodity (Government Name)</label>
        <select id="mp-crop" className="field" value={selected} onChange={(e) => onSelect(e.target.value)}>
          <option value="">All Commodities ({commodities.length})</option>
          {commodities.map((c) => (
            <option key={c.commodity} value={c.commodity}>
              {c.commodity} ({c.normalized_name}) · {c.record_count}
            </option>
          ))}
        </select>
      </div>
    </div>
  );
}
