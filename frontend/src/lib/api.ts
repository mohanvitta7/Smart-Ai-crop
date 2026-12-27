import type {
  DashboardSummary,
  DataSourceEntry,
  District,
  Health,
  HybridRecommendResult,
  LocationCandidate,
  MandiPricesResult,
  PlannerPreview,
  PriorityStateSummary,
  ProfitabilityResult,
  RecommendResult,
  SavedPlan,
  StateEntry,
  StateName,
  Subdistrict,
  WeatherResult,
} from "../types";

const BASE = (import.meta.env.VITE_API_URL ?? "").replace(/\/+$/, "");

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(BASE + path, init);
  } catch {
    throw new Error("Cannot reach the Smart Crop backend. Make sure it is running (uvicorn app.main:app --port 8000).");
  }
  if (!res.ok) {
    let msg = `Request failed (HTTP ${res.status}).`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") msg = body.detail;
      else if (Array.isArray(body.detail))
        msg = body.detail.map((d: { loc?: string[]; msg: string }) => `${(d.loc ?? []).slice(-1)[0] ?? "input"}: ${d.msg}`).join("; ");
    } catch { /* keep generic message */ }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => request<Health>("/api/health"),
  districts: () => request<{ states: Record<StateName, District[]> }>("/api/districts"),
  states: () => request<{ country: string; states: StateEntry[] }>("/api/locations/states"),
  districtsForState: (state: string) =>
    request<{ state: string; districts: District[] }>(`/api/districts?${new URLSearchParams({ state })}`),
  subdistricts: (districtCode: number) =>
    request<{ district_code: number; district: string; subdistricts: Subdistrict[] }>(
      `/api/locations/subdistricts?${new URLSearchParams({ district_code: String(districtCode) })}`,
    ),
  searchLocations: (
    query: string,
    filters: { state?: string; district?: string; subdistrict?: string },
  ) => {
    const params = new URLSearchParams({ query });
    if (filters.state) params.set("state", filters.state);
    if (filters.district) params.set("district", filters.district);
    if (filters.subdistrict) params.set("subdistrict", filters.subdistrict);
    return request<{ query: string; results: LocationCandidate[]; source: string }>(
      `/api/locations/search?${params}`,
    );
  },
  agriculturalSources: () => request<Record<string, unknown>>("/api/agriculture/sources"),
  weather: (
    state: string,
    district: string,
    village: string,
    provider: string,
    options?: {
      latitude?: number;
      longitude?: number;
      refresh?: boolean;
      subdistrict?: string;
      locationMethod?: "browser_geolocation" | "geocoded_place";
    },
  ) => {
    const q = new URLSearchParams({ provider });
    if (state) q.set("state", state);
    if (district) q.set("district", district);
    if (options?.subdistrict) q.set("subdistrict", options.subdistrict);
    if (village.trim()) q.set("village", village.trim());
    if (options?.latitude != null && options.longitude != null) {
      q.set("latitude", String(options.latitude));
      q.set("longitude", String(options.longitude));
      if (options.locationMethod) q.set("location_method", options.locationMethod);
    }
    if (options?.refresh) q.set("refresh", "true");
    return request<WeatherResult>(`/api/weather?${q}`);
  },
  recommend: (payload: unknown) =>
    request<RecommendResult>("/api/recommend", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
    }),
};

export const apiV2 = {
  health: () => request<Record<string, any>>("/api/v2/health"),
  sources: () =>
    request<{ checked_at: string; summary: Record<string, number>; sources: DataSourceEntry[] }>("/api/v2/sources"),
  probeSource: (id: string, adminKey?: string) =>
    request<Record<string, any>>(`/api/v2/sources/${encodeURIComponent(id)}/probe`, {
      method: "POST",
      headers: adminKey ? { "X-Admin-Key": adminKey } : undefined,
    }),
  mlComparison: () => request<Record<string, any>>("/api/v2/ml/comparison"),
  priorityStates: () => request<{ states: PriorityStateSummary[] }>("/api/v2/geography/priority-states"),
  districts: (state: string) =>
    request<{ state: string; count: number; districts: (District & { coord_quality?: string; coord_source?: string })[] }>(
      `/api/v2/geography/districts?${new URLSearchParams({ state })}`,
    ),
  mandals: (districtCode: number, refresh = false) =>
    request<{ district_code: number; district: string; source: string; quality_status: string; mandals: Subdistrict[] }>(
      `/api/v2/geography/mandals?${new URLSearchParams({ district_code: String(districtCode), ...(refresh ? { refresh: "true" } : {}) })}`,
    ),
  cropCatalog: (fits4Month?: boolean) =>
    request<{ count: number; eligible_4_month_count: number; excluded_count: number; crops: Record<string, any>[] }>(
      `/api/v2/crops/catalog${fits4Month == null ? "" : `?fits_4_month=${fits4Month}`}`,
    ),
  recommendHybrid: (payload: Record<string, unknown>) =>
    request<HybridRecommendResult>("/api/v2/recommend/hybrid", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
    }),
  dashboardSummary: (payload: Record<string, unknown>) =>
    request<DashboardSummary>("/api/v2/dashboard/summary", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
    }),
  saveSoilObservation: (payload: Record<string, unknown>) =>
    request<{ id: number; duplicate: boolean; quality_status: string }>("/api/v2/soil/observations", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
    }),
  previewPlan: (payload: { crop_slug: string; sowing_date: string; variety_name?: string; area_acres?: number }) =>
    request<PlannerPreview>("/api/v2/planner/preview", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
    }),
  createPlan: (payload: Record<string, unknown>) =>
    request<SavedPlan>("/api/v2/planner/plans", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
    }),
  listPlans: () => request<{ plans: SavedPlan[] }>("/api/v2/planner/plans"),
  updateTask: (taskId: number, completed: boolean, farmerNote?: string) =>
    request<SavedPlan>(`/api/v2/planner/tasks/${taskId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ completed, farmer_note: farmerNote }),
    }),
  marketPrices: (state: string, commodity?: string, district?: string) => {
    const q = new URLSearchParams({ state });
    if (commodity) q.set("commodity", commodity);
    if (district) q.set("district", district);
    return request<MandiPricesResult>(`/api/v2/market/prices?${q}`);
  },
  importMarketCsv: (csvText: string, sourceLabel?: string) =>
    request<{ inserted: number; skipped: number }>("/api/v2/market/import-csv", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ csv_text: csvText, source_label: sourceLabel }),
    }),
  profitability: (payload: {
    expected_yield_qtl_per_acre: number;
    selling_price_inr_per_qtl: number;
    cultivation_cost_inr_per_acre: number;
    area_acres: number;
    price_source?: string;
  }) =>
    request<ProfitabilityResult>("/api/v2/market/profitability", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
    }),
  adminSyncStatus: (adminKey: string) =>
    request<Record<string, any>>("/api/v2/admin/sync/status", {
      headers: { "X-Admin-Key": adminKey },
    }),
  adminSyncRun: (jobId = "daily_full_sync_5am_ist", adminKey: string) =>
    request<Record<string, any>>(`/api/v2/admin/sync/run?${new URLSearchParams({ job_id: jobId })}`, {
      method: "POST",
      headers: { "X-Admin-Key": adminKey },
    }),
};

export const mandiApi = {
  states: () => request<{ states: { code: number; name: string; type: string; price_record_count: number }[] }>("/api/market-prices/states"),
  districts: (state: string) =>
    request<{ state: string; districts: { code: number | null; name: string; price_record_count: number }[] }>(
      `/api/market-prices/districts?${new URLSearchParams({ state })}`,
    ),
  cities: (state?: string, district?: string) => {
    const q = new URLSearchParams();
    if (state) q.set("state", state);
    if (district) q.set("district", district);
    return request<{ cities: string[] }>(`/api/market-prices/cities?${q}`);
  },
  markets: (state?: string, district?: string, city?: string) => {
    const q = new URLSearchParams();
    if (state) q.set("state", state);
    if (district) q.set("district", district);
    if (city) q.set("city", city);
    return request<{ markets: { market: string; district: string | null; state: string; city: string | null }[] }>(
      `/api/market-prices/markets?${q}`,
    );
  },
  commodities: (search?: string) => {
    const q = new URLSearchParams();
    if (search) q.set("search", search);
    return request<{
      count: number;
      commodities: {
        commodity: string;
        normalized_name: string;
        aliases: string[];
        category: string;
        varieties: string[];
        grades: string[];
        record_count: number;
      }[];
    }>(`/api/market-prices/commodities?${q}`);
  },
  prices: (params: Record<string, string | number | undefined>) => {
    const q = new URLSearchParams();
    for (const [k, v] of Object.entries(params)) {
      if (v !== undefined && v !== "") q.set(k, String(v));
    }
    return request<Record<string, any>>(`/api/market-prices?${q}`);
  },
  topState: (state: string, commodity?: string, variety?: string, grade?: string) => {
    const q = new URLSearchParams({ state });
    if (commodity) q.set("commodity", commodity);
    if (variety) q.set("variety", variety);
    if (grade) q.set("grade", grade);
    return request<Record<string, any>>(`/api/market-prices/top-state?${q}`);
  },
  topIndia: (commodity?: string, variety?: string, grade?: string) => {
    const q = new URLSearchParams();
    if (commodity) q.set("commodity", commodity);
    if (variety) q.set("variety", variety);
    if (grade) q.set("grade", grade);
    return request<Record<string, any>>(`/api/market-prices/top-india?${q}`);
  },
  history: (params: Record<string, string | number | undefined>) => {
    const q = new URLSearchParams();
    for (const [k, v] of Object.entries(params)) {
      if (v !== undefined && v !== "") q.set(k, String(v));
    }
    return request<Record<string, any>>(`/api/market-prices/history?${q}`);
  },
  compare: (markets: string[], commodity?: string, variety?: string, days = 30) => {
    const q = new URLSearchParams({ markets: markets.join(","), days: String(days) });
    if (commodity) q.set("commodity", commodity);
    if (variety) q.set("variety", variety);
    return request<Record<string, any>>(`/api/market-prices/compare?${q}`);
  },
  syncStatus: () => request<Record<string, any>>("/api/market-prices/sync-status"),
};
