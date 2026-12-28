export interface District { code: number; name: string; lat: number | null; lon: number | null }
export interface StateEntry { code: number; name: string; type: "state" | "union_territory" }
export interface Subdistrict { code: number; name: string }
export interface LocationCandidate {
  name: string; label: string; latitude: number; longitude: number; feature_code: string | null;
  district: string | null; state: string | null; district_match: boolean; subdistrict_match: boolean; source: string;
}
export type StateName = string;
export type SoilSource = "manual_entry" | "lab_measured" | "external_record";

export interface Health {
  status: string; model_loaded: boolean; crop_classes: number; openweather_configured: boolean; weatherapi_configured: boolean;
  model_info: null | {
    algorithm: string; n_estimators: number; n_rows: number; n_features: number; n_classes: number;
    split: string; n_train: number; n_test: number; test_accuracy: number; trained_at: string; note: string;
    scikit_learn_version: string;
    test_precision_macro: number; test_recall_macro: number; test_f1_macro: number; test_f1_weighted: number;
    per_class_metrics: Record<string, { precision: number; recall: number; f1_score: number; support: number }>;
    confusion_matrix_labels: string[]; confusion_matrix: number[][];
    feature_importances: Record<string, number>;
  };
}

export interface WeatherResult {
  provider: "open-meteo" | "openweather" | "weatherapi"; source_label: string; data_kind: string;
  temperature_c: number; humidity_pct: number; observed_at: string | null; observed_timezone: string;
  retrieved_at: string; wind_speed_kph: number | null; cloud_cover_pct: number | null;
  weather_description: string | null; weather_icon_url: string | null;
  daily_forecast: {
    date: string; max_temp_c: number | null; min_temp_c: number | null; humidity_pct: number | null;
    precipitation_mm: number | null; rain_probability_pct: number | null;
  }[];
  reference_precipitation: {
    current_hour_mm: number | null; current_precipitation_mm: number | null; past_7_days_mm: number | null;
    today_and_next_6_days_forecast_mm: number | null;
    current_value_description: string; forecast_value_description: string; note: string;
  };
  rainfall_usable_for_model: boolean; rainfall_note: string;
  location: { label: string; lat: number; lon: number; method: string; note: string };
}

export interface FitItem {
  feature: string; label: string; unit: string; value: number; status: "within" | "below" | "above";
  typical_low: number; typical_high: number; median: number;
}
export interface CompatibilityBadge {
  status: "High" | "Moderate" | "Low" | "Neutral";
  score_pct: number;
  note: string;
}
export interface MarketQuickInfo {
  available: boolean;
  nearby_markets: string[];
  latest_price_inr_qtl: number | null;
  arrival_date: string | null;
  scope: string | null;
}
export interface Recommendation {
  rank: number; crop: string; display_name?: string; score: number; score_percent: number;
  ml_confidence_pct?: number | null;
  agronomic_suitability_pct?: number;
  commercial_viability_pct?: number;
  suitability_score_pct?: number;
  overall_confidence_pct?: number;
  local_commercial_importance?: string;
  cultivation_evidence?: string;
  is_locally_established?: boolean;
  soil_compatibility?: CompatibilityBadge;
  water_compatibility?: CompatibilityBadge;
  season_compatibility?: CompatibilityBadge;
  climate_compatibility?: CompatibilityBadge;
  sowing_period?: string;
  harvest_period?: string;
  crop_duration?: string;
  varieties?: string[];
  market_info?: MarketQuickInfo;
  recommendation_reason?: string;
  limitations?: string[];
  data_sources?: string[];
  explanation: { summary: string; fit: FitItem[] };
}
export interface SoilParam {
  key: string; label: string; value: number; status: string; status_label: string; percent: number;
  explanation: string; basis: string; band: { low_below: number; high_above: number };
}
export interface SoilAnalysis {
  parameters: SoilParam[]; deficiencies: { nutrient: string; label: string; message: string }[];
  ph_concern: boolean; disclaimer: string;
}
export interface FertilizerAdvice {
  suggestions: { nutrient: string; nutrient_label: string; fertilizer: string; contains: string; reason: string }[];
  notes: string[]; disclaimer: string;
}
export interface RecommendResult {
  inputs: Record<string, number>;
  location: { state: string | null; district: string | null; subdistrict: string | null; village: string | null };
  farm_conditions?: {
    soil_type: string | null;
    water_sources: string[];
    water_availability?: string | null;
    irrigation_frequency?: string | null;
    seasonal_water_shortage?: boolean;
    growing_season: string | null;
  };
  soil_source: SoilSource;
  weather_source: {
    mode: "manual" | "automatic"; provider?: string | null; source_label?: string | null;
    retrieved_at?: string | null; observed_at?: string | null; data_kind?: string | null;
  };
  is_sample_data: boolean; recommendations: Recommendation[];
  categories?: {
    locally_established: Recommendation[];
    agronomic_alternatives: Recommendation[];
    market_opportunities: Recommendation[];
  };
  not_recommended_popular?: { crop: string; ml_confidence_pct: number | null; reasons: string[] }[];
  climate_context?: {
    historical_available: boolean;
    source: string | null;
    period: string | null;
    geo_resolution: string | null;
    message: string | null;
  };
  soil_analysis: SoilAnalysis;
  fertilizer: FertilizerAdvice; warnings: string[];
  model: { algorithm: string; n_classes: number; test_accuracy: number | null; score_note: string };
  generated_at: string;
}

/* --------------------------------------------------------------------------
 * SmartCrop AI v2 Platform Types (AP & Telangana)
 * ------------------------------------------------------------------------ */
export interface PriorityStateSummary {
  code: number;
  name: string;
  type: string;
  district_count: number;
  cached_mandal_count: number;
  imported_village_count: number;
  source: string;
}

export interface DataSourceEntry {
  id: string;
  name: string;
  category: string;
  url: string;
  access_status: string;
  auth_required: boolean;
  key_configured: boolean | null;
  parameters: string[];
  geo_resolution: string;
  update_frequency: string;
  used_for?: string;
  limitations: string;
  last_ingestion: null | {
    status: string;
    records_ingested: number;
    http_status: number | null;
    latency_ms: number | null;
    error_message: string | null;
    started_at: string | null;
  };
}

export interface HybridCropRec {
  rank: number;
  slug: string;
  crop: string;
  scientific_name?: string | null;
  category: string;
  source_type: string;
  suitability_score: number;
  soil_compatibility_score: number;
  weather_compatibility_score: number;
  ml_vote_share_pct: number | null;
  growing_duration_days: string;
  duration_min_days: number;
  duration_max_days: number;
  fits_4_month_window: boolean;
  water_need_level: string;
  recommended_variety: null | {
    name: string;
    duration_days: number;
    traits: string;
    yield_range_qtl_acre: (number | null)[];
    source: string;
  };
  sowing_period: string;
  expected_harvest_period: string;
  soil_notes: string[];
  weather_notes: string[];
  estimated_cost_inr_acre: number | null;
  base_yield_qtl_acre: (number | null)[];
  agmarknet_commodity: string | null;
  source_reference: string;
}

export interface HybridRecommendResult {
  location: { state: string; district: string | null };
  season: string;
  strict_4_month: boolean;
  ml_engine: string;
  confidence: "HIGH" | "MODERATE" | "LOW";
  missing_inputs: string[];
  recommendations: HybridCropRec[];
  all_eligible_count: number;
  excluded_crops: {
    slug: string;
    crop: string;
    duration_days: string;
    reason: string;
    ml_vote_share_pct: number | null;
  }[];
  data_quality_limitations: string[];
}

export interface PlannerMonth {
  month_number: number;
  stage_name: string;
  title: string;
  start_date: string;
  end_date: string;
  irrigation_note: string;
  nutrient_note: string;
  monitoring_note: string;
  tasks: { title: string; category: string; due_date: string; completed: boolean }[];
  source_reference: string;
}

export interface PlannerPreview {
  crop_slug: string;
  crop_name: string;
  variety_name: string | null;
  duration_days: string;
  seed_rate_kg_acre: string | null;
  area_acres: number;
  sowing_date: string;
  expected_harvest_start: string;
  expected_harvest_end: string;
  months: PlannerMonth[];
  source_reference: string;
}

export interface SavedTask {
  id: number;
  month_number: number;
  stage_name: string;
  title: string;
  category: string;
  due_date: string;
  completed: boolean;
  completed_at: string | null;
  farmer_note: string | null;
  is_upcoming: boolean;
  is_overdue: boolean;
}

export interface SavedPlan {
  id: number;
  crop_slug: string;
  crop_name: string;
  variety_name: string | null;
  location: { state: string; district: string | null; mandal: string | null; village: string | null };
  season: string;
  sowing_date: string;
  expected_harvest_start: string;
  expected_harvest_end: string;
  area_acres: number;
  status: string;
  notes: string | null;
  progress_pct: number;
  completed_tasks: number;
  total_tasks: number;
  upcoming_alerts: SavedTask[];
  tasks: SavedTask[];
  created_at: string | null;
}

export interface MarketPriceRow {
  state: string;
  district: string | null;
  market: string;
  commodity: string;
  variety: string;
  min_price_inr: number | null;
  max_price_inr: number | null;
  modal_price_inr: number | null;
  unit: string;
  price_date: string;
  source: string;
  quality_status: string;
  retrieved_at: string | null;
}

export interface MandiPricesResult {
  state: string;
  district: string | null;
  commodity_filter: string | null;
  api_status: string;
  ingested_now: number;
  quality_status: string;
  source: string;
  note: string | null;
  prices: MarketPriceRow[];
}

export interface ProfitabilityResult {
  area_acres: number;
  expected_yield_qtl_per_acre: number;
  selling_price_inr_per_qtl: number;
  cultivation_cost_inr_per_acre: number;
  estimated_revenue_per_acre_inr: number;
  estimated_profit_per_acre_inr: number;
  estimated_total_revenue_inr: number;
  estimated_total_cost_inr: number;
  estimated_total_profit_inr: number;
  roi_pct: number | null;
  price_source: string;
  quality_status: string;
  disclaimer: string;
}

export interface DashboardSummary {
  location: {
    state: string;
    district: string;
    mandal: string | null;
    village: string | null;
    lat: number;
    lon: number;
    nearest_station: null | {
      station_code: string;
      name: string;
      provider: string;
      station_type: string;
      distance_km: number;
      quality_status: string;
    };
  };
  data_updated?: {
    weather_observed_at: string | null;
    weather_source: string;
    weather_freshness: string;
    soil_recorded_at: string | null;
    soil_source: string;
    soil_freshness: string;
    rainfall_observed_at: string | null;
    rainfall_freshness: string;
    market_price_date: string | null;
    market_freshness: string;
    last_successful_sync_ist: string | null;
    next_scheduled_sync_ist: string | null;
    next_daily_5am_ist: string | null;
  };
  soil: {
    assessment: {
      overall_health: string;
      soil_type: string;
      available_parameter_count: number;
      total_parameters: number;
      parameters: { key: string; label: string; value: number | null; unit: string; status: string; status_label: string; basis: string }[];
      deficiencies: { parameter: string; label: string; value: number; unit: string; message: string }[];
      improvements: string[];
      basis: string;
      data_completeness_warning: string | null;
    };
    soilgrids_estimate: Record<string, any>;
    latest_stored_observation: Record<string, any> | null;
  };
  weather_alerts?: {
    alerts: { type: string; severity: string; title: string; message: string }[];
    sowing_advice: string;
    rain_7d_mm?: number;
  };
  weather: Record<string, any>;
  seasonal_climate: Record<string, any>;
  climate_profile?: {
    available: boolean;
    quality_status: string;
    source?: string;
    period?: string;
    geo_resolution?: string;
    annual_rainfall_mm?: number | null;
    peak_max_temp_c?: number | null;
    dry_months_count?: number;
    message?: string;
    months: { month: number; t2m_c: number | null; t2m_max_c: number | null; t2m_min_c: number | null; rh2m_pct: number | null; precip_mm_month: number | null }[];
  };
  district_agriculture?: {
    agro_climatic_zone: string | null;
    major_soil_type: string | null;
    scope: string;
    major_crops: { crop_slug: string; season: string; year: string; yield_qtl_per_acre: number; area_ha: number | null; source: string }[];
  };
  recommendations: HybridRecommendResult;
  planner_preview: PlannerPreview;
  fertilizer: Record<string, any>;
  irrigation: Record<string, any>;
  disease_risk: {
    crop_slug: string;
    growth_month: number;
    quality_status: string;
    disclaimer: string;
    risks: { disease_or_pest: string; risk_level: string; score: number; max_score: number; symptoms_to_monitor: string; preventive_actions: string }[];
  };
  yield_prediction: Record<string, any>;
  market: MandiPricesResult;
}
