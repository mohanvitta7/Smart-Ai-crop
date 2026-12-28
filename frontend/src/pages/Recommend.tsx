import { useEffect, useRef, useState, type ChangeEvent, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api, apiV2 } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { SAMPLE } from "../lib/sample";
import { useResult } from "../lib/store";
import { Notice, PageHeader, fmtTime } from "../components/ui";
import type {
  District,
  Health,
  LocationCandidate,
  SoilSource,
  StateEntry,
  Subdistrict,
  WeatherResult,
} from "../types";
import { buildWeatherInput, WeatherRequestTracker } from "../lib/weatherState.js";

type Mode = "automatic" | "manual";
const SOIL_TYPES = [
  "Black Soil",
  "Red Soil",
  "Sandy Soil",
  "Sandy Loam",
  "Clay Soil",
  "Alluvial Soil",
  "Laterite Soil",
  "Mixed Soil",
  "Other / Don't Know",
] as const;

const WATER_SOURCES = [
  "Borewell",
  "Open Well",
  "Canal Irrigation",
  "River / Lift Irrigation",
  "Farm Pond / Tank",
  "Rainwater Only",
  "Other",
] as const;

const GROWING_SEASONS = [
  "Kharif (June – October)",
  "Rabi (November – February)",
  "Summer (March – May)",
] as const;

const EMPTY = { state: "", district: "", subdistrict: "", village: "", N: "", P: "", K: "", ph: "", temperature: "", humidity: "", rainfall: "" };
type Form = typeof EMPTY;

const LIMITS: Record<string, [string, number, number]> = {
  N: ["Nitrogen (N)", 0, 300], P: ["Phosphorus (P)", 0, 300], K: ["Potassium (K)", 0, 400], ph: ["Soil pH", 0, 14],
  temperature: ["Temperature (°C)", -10, 60], humidity: ["Humidity (%)", 0, 100], rainfall: ["Rainfall (mm)", 0, 3000],
};

function extractAutoRainfall(weather: WeatherResult | null): { value: number | null; label: string | null } {
  if (!weather) return { value: null, label: null };
  const ref = weather.reference_precipitation;
  if (ref.past_7_days_mm != null) return { value: ref.past_7_days_mm, label: "Past 7 days precipitation" };
  if (ref.today_and_next_6_days_forecast_mm != null) return { value: ref.today_and_next_6_days_forecast_mm, label: "7-day forecast precipitation" };
  if (ref.current_precipitation_mm != null) return { value: ref.current_precipitation_mm, label: "Current precipitation" };
  if (ref.current_hour_mm != null) return { value: ref.current_hour_mm, label: "Current hour precipitation" };
  return { value: null, label: null };
}

export default function Recommend() {
  const { t } = useI18n();
  const nav = useNavigate();
  const { setResult } = useResult();
  const [states, setStates] = useState<StateEntry[]>([]);
  const [districts, setDistricts] = useState<District[]>([]);
  const [subdistricts, setSubdistricts] = useState<Subdistrict[]>([]);
  const [health, setHealth] = useState<Health | null>(null);
  const [loadErr, setLoadErr] = useState<string | null>(null);
  const [subdistrictErr, setSubdistrictErr] = useState<string | null>(null);
  const [f, setF] = useState<Form>(EMPTY);
  const [soilType, setSoilType] = useState("");
  const [waterSources, setWaterSources] = useState<string[]>([]);
  const [waterAvailability, setWaterAvailability] = useState("");
  const [irrigationFrequency, setIrrigationFrequency] = useState("");
  const [seasonalWaterShortage, setSeasonalWaterShortage] = useState(false);
  const [growingSeason, setGrowingSeason] = useState("");
  const [mode, setMode] = useState<Mode>("automatic");
  const [rainfallMode, setRainfallMode] = useState<Mode>("manual");
  const [provider, setProvider] = useState("open-meteo");
  const [weather, setWeather] = useState<WeatherResult | null>(null);
  const [weatherCoordinates, setWeatherCoordinates] = useState<{ latitude: number; longitude: number } | null>(null);
  const [coordinateSource, setCoordinateSource] = useState<"browser" | "search" | null>(null);
  const [locationCandidates, setLocationCandidates] = useState<LocationCandidate[]>([]);
  const [locationSearchErr, setLocationSearchErr] = useState<string | null>(null);
  const [locationSearching, setLocationSearching] = useState(false);
  const [searchEnabled, setSearchEnabled] = useState(false);
  const [soilSource, setSoilSource] = useState<SoilSource>("manual_entry");
  const locationSearchRequests = useRef(0);
  const weatherRequests = useRef(new WeatherRequestTracker());
  const [wLoading, setWLoading] = useState(false);
  const [wErr, setWErr] = useState<string | null>(null);
  const [errors, setErrors] = useState<string[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [isSample, setIsSample] = useState(false);

  useEffect(() => {
    apiV2.priorityStates().then((value) => setStates(value.states.map((s) => ({
      code: s.code,
      name: s.name,
      type: s.type as "state" | "union_territory",
    })))).catch((e: Error) => setLoadErr(e.message));
    api.health().then(setHealth).catch(() => undefined);
    return () => weatherRequests.current.invalidate();
  }, []);

  useEffect(() => {
    let cancelled = false;
    setDistricts([]);
    if (!states.some((state) => state.name === f.state)) return;
    api.districtsForState(f.state).then(({ districts: next }) => {
      if (!cancelled) setDistricts(next);
    }).catch((e: Error) => {
      if (!cancelled) setLoadErr(e.message);
    });
    return () => { cancelled = true; };
  }, [f.state, states]);

  useEffect(() => {
    let cancelled = false;
    setSubdistricts([]);
    setSubdistrictErr(null);
    const district = districts.find((item) => item.name === f.district);
    if (!district) return;
    api.subdistricts(district.code).then(({ subdistricts: next }) => {
      if (!cancelled) setSubdistricts(next);
    }).catch(() => {
      if (!cancelled) setSubdistrictErr("Official subdistrict data is temporarily unavailable; locality search is still available.");
    });
    return () => { cancelled = true; };
  }, [f.district, districts]);

  useEffect(() => {
    const query = f.village.trim();
    if (!searchEnabled || query.length < 2) {
      setLocationCandidates([]);
      setLocationSearchErr(null);
      setLocationSearching(false);
      return;
    }
    setLocationSearching(true);
    const requestId = ++locationSearchRequests.current;
    let cancelled = false;
    const timer = window.setTimeout(() => {
      api.searchLocations(query, { state: f.state, district: f.district, subdistrict: f.subdistrict })
        .then(({ results }) => {
          if (!cancelled && requestId === locationSearchRequests.current) {
            setLocationCandidates(results);
            setLocationSearchErr(null);
            setLocationSearching(false);
          }
        })
        .catch((e: Error) => {
          if (!cancelled && requestId === locationSearchRequests.current) {
            setLocationCandidates([]);
            setLocationSearchErr(e.message);
            setLocationSearching(false);
          }
        });
    }, 350);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [f.village, f.state, f.district, f.subdistrict, searchEnabled]);

  const clearAutomaticWeather = () => {
    weatherRequests.current.invalidate();
    setWeather(null);
    setWLoading(false);
    setWErr(null);
  };

  const set = (k: keyof Form) => (e: ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
    const value = e.target.value;
    setIsSample(false);
    setF((p) => {
      const next = { ...p, [k]: value };
      if (k === "state") {
        next.district = "";
        next.subdistrict = "";
      }
      if (k === "district") next.subdistrict = "";
      return next;
    });
    if (k === "state" || k === "district" || k === "subdistrict" || k === "village") {
      setWeatherCoordinates(null);
      setCoordinateSource(null);
      setLocationCandidates([]);
      clearAutomaticWeather();
    }
    if (k === "village") {
      setSearchEnabled(value.trim().length >= 2);
      setLocationSearchErr(null);
    }
  };

  const selectLocation = (candidate: LocationCandidate) => {
    setF((p) => ({ ...p, village: candidate.name }));
    setWeatherCoordinates({ latitude: candidate.latitude, longitude: candidate.longitude });
    setCoordinateSource("search");
    setSearchEnabled(false);
    setLocationCandidates([]);
    setLocationSearchErr(null);
    setLocationSearching(false);
    clearAutomaticWeather();
  };

  const useSample = () => {
    setF({ ...EMPTY, ...SAMPLE });
    setSoilType("Black Soil");
    setWaterSources(["Borewell"]);
    setGrowingSeason("Kharif (June – October)");
    setMode("manual");
    setRainfallMode("manual");
    setWeatherCoordinates(null);
    setCoordinateSource(null);
    setSearchEnabled(false);
    setSoilSource("manual_entry");
    clearAutomaticWeather();
    setErrors([]);
    setIsSample(true);
  };

  const switchToManual = () => {
    setMode("manual");
    clearAutomaticWeather();
  };

  const fetchWeather = async (coordinates = weatherCoordinates, refresh = false) => {
    if (!coordinates && (!f.state || !f.district)) {
      clearAutomaticWeather();
      setWErr("Choose a state and district first.");
      return;
    }
    const requestId = weatherRequests.current.begin();
    setWLoading(true); setWErr(null); setWeather(null);
    try {
      const locationMethod: "browser_geolocation" | "geocoded_place" =
        coordinateSource === "search" ? "geocoded_place" : "browser_geolocation";
      const options = {
        ...(coordinates ?? {}),
        refresh,
        subdistrict: f.subdistrict || undefined,
        locationMethod,
      };
      const w = await api.weather(f.state, f.district, f.village, provider, options);
      if (!weatherRequests.current.isCurrent(requestId)) return;
      setWeather(w);
    } catch (e) {
      if (!weatherRequests.current.isCurrent(requestId)) return;
      setWErr((e as Error).message);
    } finally {
      if (weatherRequests.current.isCurrent(requestId)) setWLoading(false);
    }
  };

  const useBrowserLocation = () => {
    clearAutomaticWeather();
    setWeatherCoordinates(null);
    setCoordinateSource(null);
    if (!navigator.geolocation) {
      setWErr("Browser location is not available. Choose a district or use manual weather entry.");
      return;
    }
    const requestId = weatherRequests.current.begin();
    setWLoading(true); setWErr(null); setWeather(null);
    navigator.geolocation.getCurrentPosition(async ({ coords }) => {
      if (!weatherRequests.current.isCurrent(requestId)) return;
      const coordinates = { latitude: coords.latitude, longitude: coords.longitude };
      setWeatherCoordinates(coordinates);
      setCoordinateSource("browser");
      try {
        const w = await api.weather(f.state, f.district, f.village, provider, {
          ...coordinates,
          subdistrict: f.subdistrict || undefined,
          locationMethod: "browser_geolocation",
        });
        if (!weatherRequests.current.isCurrent(requestId)) return;
        setWeather(w);
      } catch (e) {
        if (!weatherRequests.current.isCurrent(requestId)) return;
        setWErr((e as Error).message);
      } finally {
        if (weatherRequests.current.isCurrent(requestId)) setWLoading(false);
      }
    }, (error) => {
      if (!weatherRequests.current.isCurrent(requestId)) return;
      const message = error.code === 1
        ? "Location permission was denied. Choose a district or use manual weather entry."
        : error.code === 3
          ? "Browser location timed out. Try again or choose a district."
          : "Browser location is unavailable. Choose a district or use manual weather entry.";
      setWErr(message);
      setWLoading(false);
    }, { enableHighAccuracy: false, maximumAge: 60_000, timeout: 10_000 });
  };

  const autoRainfall = extractAutoRainfall(weather);

  const validate = (): string[] => {
    const out: string[] = [];
    const values = {
      ...f,
      ...(mode === "automatic" && weather
        ? { temperature: String(weather.temperature_c), humidity: String(weather.humidity_pct) }
        : {}),
      ...(rainfallMode === "automatic"
        ? { rainfall: autoRainfall.value != null ? String(autoRainfall.value) : "" }
        : {}),
    };
    if (!soilType) out.push("Select a Soil Type (choose 'Other / Don't Know' if unsure).");
    if (waterSources.length === 0) out.push("Select at least one Available Water Source.");
    if (!growingSeason) out.push("Select a Growing Season.");
    for (const [key, [label, lo, hi]] of Object.entries(LIMITS)) {
      if (key === "rainfall" && rainfallMode === "automatic" && autoRainfall.value == null) continue;
      const raw = values[key as keyof Form].trim();
      const v = Number(raw);
      if (raw === "" || Number.isNaN(v) || v < lo || v > hi) out.push(`${label} must be a number between ${lo} and ${hi}.`);
    }
    if (mode === "automatic" && !weather) out.push("Fetch the weather first, or switch to manual weather entry.");
    if (rainfallMode === "automatic" && autoRainfall.value == null) {
      out.push("Fetch weather first to auto-fill rainfall (or switch rainfall to manual entry).");
    }
    if (mode === "automatic" && !weatherCoordinates && (!f.state || !f.district)) out.push("Choose a state and district, or use browser location for automatic weather.");
    return out;
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const problems = validate();
    setErrors(problems);
    if (problems.length) return;
    const weatherInput = buildWeatherInput(mode, f.temperature, f.humidity, weather);
    if (!weatherInput) {
      setErrors(["Fetch the weather first, or switch to manual weather entry."]);
      return;
    }
    setSubmitting(true);
    try {
      const result = await api.recommend({
        N: Number(f.N), P: Number(f.P), K: Number(f.K), ph: Number(f.ph),
        temperature: weatherInput.temperature,
        humidity: weatherInput.humidity,
        rainfall: rainfallMode === "automatic" && autoRainfall.value != null ? autoRainfall.value : Number(f.rainfall),
        state: f.state || null, district: f.district || null, subdistrict: f.subdistrict || null, village: f.village.trim() || null,
        soil_type: soilType,
        water_sources: waterSources,
        water_availability: waterAvailability || null,
        irrigation_frequency: irrigationFrequency || null,
        seasonal_water_shortage: seasonalWaterShortage,
        growing_season: growingSeason,
        soil_source: soilSource,
        weather_source: weatherInput.weather_source, is_sample_data: isSample,
      });
      setResult(result);
      nav("/results");
    } catch (err) {
      setErrors([(err as Error).message]);
    } finally {
      setSubmitting(false);
    }
  };

  const list = districts;
  const autoLocked = mode === "automatic";
  const num = (k: keyof Form, step = "any") => ({ type: "number", inputMode: "decimal" as const, step, value: f[k], onChange: set(k), className: "field" });

  return (
    <>
      <PageHeader title={t("rec.title")} subtitle="Fill in your location, soil and weather. The result comes from the trained Random Forest model on the server.">
        <button type="button" className="btn-ghost" onClick={useSample}>{t("rec.sample")}</button>
      </PageHeader>
      <form onSubmit={submit} noValidate className="mx-auto grid max-w-6xl gap-6 px-4 py-8 lg:grid-cols-2">
        {loadErr && <div className="lg:col-span-2"><Notice tone="error" title="Location data unavailable">{loadErr}</Notice></div>}
        {isSample && <div className="lg:col-span-2"><Notice tone="warn" title="Sample data loaded">These are demonstration values chosen to show every feature, not measurements. Results will be marked as sample data.</Notice></div>}

        <section className="card lg:col-span-2 space-y-4">
          <h2 className="text-xl font-bold text-forest-900">Location</h2>
          <div>
            <label className="label" htmlFor="country">Country</label>
            <select id="country" className="field" value="India" disabled><option>India</option></select>
          </div>
          <div>
            <label className="label" htmlFor="state">State (Andhra Pradesh &amp; Telangana)</label>
            <select id="state" className="field" value={f.state} onChange={set("state")}>
              <option value="">Select state…</option>
              {states.map((state) => <option key={state.code} value={state.name}>{state.name}</option>)}
            </select>
          </div>
          <div>
            <label className="label" htmlFor="district">District</label>
            <input id="district" className="field" list="india-districts" value={f.district} onChange={set("district")} disabled={!f.state} placeholder={f.state ? "Search districts" : "Choose a state first"} autoComplete="address-level2" />
            <datalist id="india-districts">{list.map((district) => <option key={district.code} value={district.name} />)}</datalist>
          </div>
          <div>
            <label className="label" htmlFor="subdistrict">Subdistrict / taluk (optional)</label>
            <input id="subdistrict" className="field" list="india-subdistricts" value={f.subdistrict} onChange={set("subdistrict")} disabled={!f.district} placeholder={f.district ? "Search available subdistricts" : "Choose a district first"} />
            <datalist id="india-subdistricts">{subdistricts.map((subdistrict) => <option key={subdistrict.code} value={subdistrict.name} />)}</datalist>
            {subdistrictErr && <p className="hint">{subdistrictErr}</p>}
          </div>
          <div>
            <label className="label" htmlFor="village">Village or town (optional)</label>
            <input id="village" className="field" value={f.village} onChange={set("village")} placeholder="Search a village or town" maxLength={80} autoComplete="off" />
            <p className="hint">Search results use Open-Meteo geocoding. If no result is selected, weather is resolved from the entered place and official district.</p>
            {locationSearchErr && <p className="text-sm text-red-800" role="status">{locationSearchErr}</p>}
            {locationCandidates.length > 0 && (
              <ul className="mt-2 max-h-56 space-y-1 overflow-y-auto rounded-xl border border-cream-300 bg-white p-2" role="listbox" aria-label="Location search results">
                {locationCandidates.map((candidate) => (
                  <li key={`${candidate.latitude},${candidate.longitude},${candidate.name}`}>
                    <button type="button" className="w-full rounded-lg px-3 py-2 text-left hover:bg-leaf-100 focus:bg-leaf-100" role="option" aria-selected="false" onClick={() => selectLocation(candidate)}>
                      <span className="block font-semibold">{candidate.label}</span>
                      <span className="block text-xs text-forest-950/60">
                        {candidate.district_match || !f.district ? candidate.source : `${candidate.source}; selected district was not identified by the geocoder`}
                        {f.subdistrict && !candidate.subdistrict_match && "; selected subdistrict was not identified by the geocoder"}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
            {locationSearching && <p className="hint" role="status">Searching for matching locations…</p>}
            {searchEnabled && !locationSearching && locationCandidates.length === 0 && !locationSearchErr && f.village.trim().length >= 2 && <p className="hint">No matching geocoding results found. Try removing the optional subdistrict filter or enter the locality manually.</p>}
          </div>
          <p className="rounded-lg bg-leaf-100 p-3 text-sm text-forest-900">
            Selected: {[f.village, f.subdistrict, f.district, f.state, "India"].filter(Boolean).join(", ")}
            {coordinateSource === "search" && " · Coordinates from selected search result"}
          </p>
        </section>

        <section className="card lg:col-span-2 space-y-5">
          <div>
            <h2 className="text-xl font-bold text-forest-900">Field Conditions (Soil Type, Water &amp; Season)</h2>
            <p className="hint">These practical field conditions are combined with the ML prediction to rank locally suitable crops.</p>
          </div>
          <div className="grid gap-5 md:grid-cols-2">
            <div>
              <label className="label" htmlFor="soil_type">Soil Type *</label>
              <select id="soil_type" className="field" value={soilType} onChange={(e) => setSoilType(e.target.value)} required>
                <option value="">Select soil type…</option>
                {SOIL_TYPES.map((st) => <option key={st} value={st}>{st}</option>)}
              </select>
              <p className="hint">Choose &ldquo;Other / Don&rsquo;t Know&rdquo; if you are not sure of your soil type.</p>
            </div>

            <div>
              <span className="label block">Growing Season *</span>
              <div className="mt-1 space-y-2" role="radiogroup" aria-label="Growing Season">
                {GROWING_SEASONS.map((season) => (
                  <label key={season} className={`flex cursor-pointer items-center gap-3 rounded-xl border px-3 py-2.5 text-sm transition ${growingSeason === season ? "border-forest-700 bg-leaf-100 font-semibold text-forest-900" : "border-cream-300 bg-white text-forest-950"}`}>
                    <input
                      type="radio"
                      name="growing_season"
                      value={season}
                      checked={growingSeason === season}
                      onChange={(e) => setGrowingSeason(e.target.value)}
                      className="h-4 w-4 accent-forest-700"
                    />
                    <span>{season}</span>
                  </label>
                ))}
              </div>
            </div>
          </div>

          <div>
            <span className="label block">Available Water Sources *</span>
            <p className="hint mb-2">Select all irrigation or water sources available on your farm.</p>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
              {WATER_SOURCES.map((source) => {
                const checked = waterSources.includes(source);
                return (
                  <label key={source} className={`flex cursor-pointer items-center gap-2.5 rounded-xl border px-3 py-2.5 text-sm transition ${checked ? "border-forest-700 bg-leaf-100 font-semibold text-forest-900" : "border-cream-300 bg-white text-forest-950"}`}>
                    <input
                      type="checkbox"
                      value={source}
                      checked={checked}
                      onChange={() => setWaterSources((prev) => prev.includes(source) ? prev.filter((item) => item !== source) : [...prev, source])}
                      className="h-4 w-4 rounded accent-forest-700"
                    />
                    <span>{source}</span>
                  </label>
                );
              })}
            </div>
            <div className="mt-4 grid gap-4 md:grid-cols-3">
              <div>
                <label className="label" htmlFor="water_availability">Water availability (optional)</label>
                <select id="water_availability" className="field" value={waterAvailability} onChange={(e) => setWaterAvailability(e.target.value)}>
                  <option value="">Not specified</option>
                  <option value="Year-round assured">Year-round assured</option>
                  <option value="Seasonal (Kharif/Rabi only)">Seasonal (Kharif/Rabi only)</option>
                  <option value="Scarce / Uncertain">Scarce / Uncertain</option>
                </select>
              </div>
              <div>
                <label className="label" htmlFor="irrigation_frequency">Irrigation frequency (optional)</label>
                <select id="irrigation_frequency" className="field" value={irrigationFrequency} onChange={(e) => setIrrigationFrequency(e.target.value)}>
                  <option value="">Not specified</option>
                  <option value="Regular (weekly or on-demand)">Regular (weekly or on-demand)</option>
                  <option value="Moderate (10–15 days)">Moderate (10–15 days)</option>
                  <option value="Life-saving / Limited">Life-saving / Limited</option>
                </select>
              </div>
              <div className="flex items-end pb-2">
                <label className="flex cursor-pointer items-center gap-2 text-sm text-forest-900">
                  <input
                    type="checkbox"
                    checked={seasonalWaterShortage}
                    onChange={(e) => setSeasonalWaterShortage(e.target.checked)}
                    className="h-4 w-4 rounded accent-forest-700"
                  />
                  <span>Seasonal groundwater / canal shortage occurs</span>
                </label>
              </div>
            </div>
          </div>
        </section>

        <section className="card lg:col-span-2 space-y-4">
          <h2 className="text-xl font-bold text-forest-900">Soil information</h2>
          <div>
            <label className="label" htmlFor="soil-source">Soil value source</label>
            <select id="soil-source" className="field" value={soilSource} onChange={(e) => setSoilSource(e.target.value as SoilSource)}>
              <option value="manual_entry">Manually entered</option>
              <option value="lab_measured">Measured by soil lab / report</option>
              <option value="external_record">External record</option>
            </select>
            <p className="hint">This records your declared source only; the app does not verify or retrieve soil measurements.</p>
          </div>
          <div className="grid grid-cols-2 gap-4">
            <div><label className="label" htmlFor="N">Nitrogen (N)</label><input id="N" {...num("N")} /></div>
            <div><label className="label" htmlFor="P">Phosphorus (P)</label><input id="P" {...num("P")} /></div>
            <div><label className="label" htmlFor="K">Potassium (K)</label><input id="K" {...num("K")} /></div>
            <div><label className="label" htmlFor="ph">Soil pH</label><input id="ph" {...num("ph", "0.1")} /></div>
          </div>
          <p className="hint">N, P and K use the same scale as the training dataset (roughly 0–140, 5–145 and 5–205). They are not kg/ha values from a Soil Health Card.</p>
        </section>

        <section className="card space-y-4 lg:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-xl font-bold text-forest-900">Weather information</h2>
            <div className="inline-flex rounded-xl bg-cream-100 p-1" role="group" aria-label="Weather mode">
              {(["automatic", "manual"] as Mode[]).map((m) => (
                <button key={m} type="button" aria-pressed={mode === m} onClick={() => {
                  if (m !== mode) clearAutomaticWeather();
                  setMode(m);
                }}
                  className={`rounded-lg px-4 py-2 text-sm font-semibold ${mode === m ? "bg-forest-800 text-white" : "text-forest-900"}`}>
                  {m === "automatic" ? "Automatic weather" : "Manual weather"}
                </button>
              ))}
            </div>
          </div>

          {mode === "automatic" && (
            <div className="space-y-3">
              <div className="flex flex-wrap items-end gap-3">
                {(health?.openweather_configured || health?.weatherapi_configured) && (
                  <div>
                    <label className="label" htmlFor="prov">Provider</label>
                    <select id="prov" className="field" value={provider} onChange={(e) => { setProvider(e.target.value); clearAutomaticWeather(); }}>
                      <option value="open-meteo">Open-Meteo (default)</option>
                      {health?.weatherapi_configured && <option value="weatherapi">WeatherAPI.com</option>}
                      {health?.openweather_configured && <option value="openweather">OpenWeather (current conditions)</option>}
                    </select>
                  </div>
                )}
                <button type="button" className="btn-ghost" onClick={useBrowserLocation} disabled={wLoading}>
                  Use my location
                </button>
                <button type="button" className="btn-primary" onClick={() => fetchWeather(weatherCoordinates, Boolean(weather))} disabled={wLoading}>
                  {wLoading ? "Fetching weather…" : weather ? "Refresh weather" : "Fetch weather"}
                </button>
                <button type="button" className="btn-ghost" onClick={switchToManual}>Enter weather manually instead</button>
              </div>
              {coordinateSource === "browser" && <p className="hint">Using browser-provided coordinates independently of the selected agricultural location.</p>}
              {coordinateSource === "search" && <p className="hint">Using coordinates from the selected village or town result.</p>}
              {wLoading && <p className="text-sm text-forest-950/70" role="status">Contacting the weather service…</p>}
              {wErr && (
                <Notice tone="error" title="Weather could not be retrieved">
                  <p>{wErr}</p>
                  <button type="button" className="btn-ghost mt-2" onClick={switchToManual}>Switch to manual weather entry</button>
                </Notice>
              )}
              {weather && (
                <div className="space-y-4 rounded-xl border border-leaf-400/50 bg-leaf-100 p-4 text-sm">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <p className="font-semibold text-forest-900">{weather.location.label}</p>
                      <p className="text-forest-950/70">{weather.source_label} · {weather.data_kind}</p>
                    </div>
                    {weather.weather_icon_url && <img src={weather.weather_icon_url} width="56" height="56" alt={weather.weather_description ?? "Weather condition"} />}
                  </div>
                  <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                    <div className="rounded-lg bg-white/70 p-3"><p className="hint">Temperature</p><p className="text-lg font-bold">{weather.temperature_c} °C</p></div>
                    <div className="rounded-lg bg-white/70 p-3"><p className="hint">Humidity</p><p className="text-lg font-bold">{weather.humidity_pct}%</p></div>
                    <div className="rounded-lg bg-white/70 p-3"><p className="hint">Wind speed</p><p className="text-lg font-bold">{weather.wind_speed_kph ?? "n/a"} km/h</p></div>
                    <div className="rounded-lg bg-white/70 p-3"><p className="hint">Cloud cover</p><p className="text-lg font-bold">{weather.cloud_cover_pct ?? "n/a"}{weather.cloud_cover_pct == null ? "" : "%"}</p></div>
                    <div className="rounded-lg bg-white/70 p-3"><p className="hint">Conditions</p><p className="text-lg font-bold capitalize">{weather.weather_description ?? "Not provided"}</p></div>
                    <div className="rounded-lg bg-white/70 p-3"><p className="hint">Current precipitation (reference)</p><p className="text-lg font-bold">{weather.reference_precipitation.current_precipitation_mm ?? "n/a"} mm</p><p className="hint">{weather.reference_precipitation.current_value_description}</p></div>
                  </div>
                  <p className="text-forest-950/80">Observed: {fmtTime(weather.observed_at)} ({weather.observed_timezone}). Last retrieved: {fmtTime(weather.retrieved_at)}. {weather.location.note}</p>
                  <div>
                    <h3 className="font-semibold text-forest-900">7-day forecast</h3>
                    {weather.daily_forecast.length > 0 ? (
                      <div className="mt-2 grid grid-flow-col auto-cols-[minmax(145px,1fr)] gap-2 overflow-x-auto pb-2">
                        {weather.daily_forecast.map((day) => (
                          <article key={day.date} className="rounded-lg bg-white/70 p-3">
                            <p className="font-semibold">{day.date}</p>
                            <p>{day.max_temp_c ?? "n/a"}° / {day.min_temp_c ?? "n/a"}°C</p>
                            <p>Humidity: {day.humidity_pct ?? "n/a"}%</p>
                            <p>Precipitation: {day.precipitation_mm ?? "n/a"} mm</p>
                            <p>Rain probability: {day.rain_probability_pct ?? "n/a"}%</p>
                          </article>
                        ))}
                      </div>
                    ) : <p className="hint mt-1">This provider did not return a daily forecast.</p>}
                  </div>
                </div>
              )}
            </div>
          )}

          <div className="grid gap-4 sm:grid-cols-3">
            <div>
              <label className="label" htmlFor="temperature">Temperature (°C)</label>
              <input id="temperature" {...num("temperature")} value={autoLocked ? String(weather?.temperature_c ?? "") : f.temperature} readOnly={autoLocked} placeholder={autoLocked ? "Fetched automatically" : ""} />
            </div>
            <div>
              <label className="label" htmlFor="humidity">Humidity (%)</label>
              <input id="humidity" {...num("humidity")} value={autoLocked ? String(weather?.humidity_pct ?? "") : f.humidity} readOnly={autoLocked} placeholder={autoLocked ? "Fetched automatically" : ""} />
            </div>
            <div>
              <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
                <label className="label mb-0" htmlFor="rainfall">Rainfall (mm)</label>
                <div className="inline-flex rounded-lg bg-cream-100 p-0.5 text-xs" role="group" aria-label="Rainfall input mode">
                  <button type="button" aria-pressed={rainfallMode === "manual"} onClick={() => setRainfallMode("manual")}
                    className={`rounded-md px-2 py-1 font-semibold ${rainfallMode === "manual" ? "bg-forest-800 text-white" : "text-forest-900"}`}>
                    Manual (Preferable)
                  </button>
                  <button type="button" aria-pressed={rainfallMode === "automatic"} onClick={() => setRainfallMode("automatic")}
                    className={`rounded-md px-2 py-1 font-semibold ${rainfallMode === "automatic" ? "bg-forest-800 text-white" : "text-forest-900"}`}>
                    Fetch auto
                  </button>
                </div>
              </div>
              <input
                id="rainfall"
                {...num("rainfall")}
                value={rainfallMode === "automatic" ? (autoRainfall.value != null ? String(autoRainfall.value) : "") : f.rainfall}
                readOnly={rainfallMode === "automatic"}
                placeholder={rainfallMode === "automatic" ? "Fetch weather first" : "e.g. 120"}
              />
              {rainfallMode === "automatic" && (
                <p className="hint mt-1">
                  {autoRainfall.value != null
                    ? `Auto-filled from ${autoRainfall.label}: ${autoRainfall.value} mm`
                    : mode === "manual"
                      ? "Switch Weather information to Automatic and fetch weather to populate rainfall."
                      : "Click Fetch weather above to populate available API precipitation."}
                </p>
              )}
            </div>
          </div>
          <Notice tone="warn" title="Rainfall input: manual entry is preferable">
            <p>It is preferable to enter rainfall manually. The Kaggle training data does not state the period its rainfall values cover, so a live weather-API figure (current, 7-day past, or 7-day forecast precipitation) may not match the model’s expected seasonal scale. You can use <strong>Fetch auto</strong> to populate the API’s available precipitation in mm, or enter your expected seasonal rainfall manually.</p>
          </Notice>
        </section>

        {errors.length > 0 && (
          <div className="lg:col-span-2">
            <Notice tone="error" title="Please fix the following">
              <ul className="list-disc pl-5">{errors.map((e) => <li key={e}>{e}</li>)}</ul>
            </Notice>
          </div>
        )}
        <div className="lg:col-span-2 flex flex-wrap items-center gap-4">
          <button type="submit" className="btn-primary px-8 py-3 text-base" disabled={submitting}>{submitting ? "Analysing…" : t("rec.submit")}</button>
          <button type="button" className="btn-ghost" onClick={() => {
            setF(EMPTY);
            setSoilType("");
            setWaterSources([]);
            setWaterAvailability("");
            setIrrigationFrequency("");
            setSeasonalWaterShortage(false);
            setGrowingSeason("");
            setWeatherCoordinates(null);
            setCoordinateSource(null);
            setSearchEnabled(false);
            setLocationCandidates([]);
            setLocationSearchErr(null);
            setLocationSearching(false);
            setSoilSource("manual_entry");
            clearAutomaticWeather();
            setErrors([]);
            setIsSample(false);
          }}>Clear form</button>
        </div>
      </form>
    </>
  );
}
