import { Link } from "react-router-dom";
import HeroArt from "../components/HeroArt";
import { useI18n } from "../lib/i18n";
import { Notice, SdgBadges } from "../components/ui";

const STEPS = [
  ["Enter soil values", "Type in nitrogen, phosphorus, potassium and soil pH for your field."],
  ["Add weather", "Fetch temperature and humidity automatically, or type the weather in yourself."],
  ["Get the top 3 crops", "A Random Forest model ranks the crops that best match your conditions."],
  ["Read the soil advice", "See low nutrients in plain language, with fertilizer types to discuss with an expert."],
];
const FEATURES = [
  ["Top 3 crop suggestions", "Scores come from the Random Forest’s predict_proba() vote shares for 22 crops."],
  ["Soil nutrient analysis", "Nitrogen, phosphorus, potassium and pH are checked against documented reference bands."],
  ["Fertilizer types", "Urea, DAP and MOP are suggested by simple rules. No quantities are ever calculated."],
  ["Automatic weather", "Open-Meteo supplies temperature and humidity for the district you pick."],
  ["Manual weather", "Prefer your own readings? Enter temperature, humidity and rainfall directly."],
  ["Honest by design", "Every result says what it is: a benchmark-based decision aid, not a field prescription."],
];

export default function Home() {
  const { t } = useI18n();
  return (
    <>
      <section className="relative isolate overflow-hidden bg-forest-950 text-white">
        <HeroArt />
        <div className="absolute inset-0 bg-gradient-to-r from-forest-950 via-forest-950/80 to-transparent" />
        <div className="relative mx-auto max-w-6xl px-4 py-20 sm:py-28 lg:py-36">
          <p className="text-sm font-semibold text-leaf-200">{t("home.region")}</p>
          <h1 className="mt-3 text-5xl font-bold sm:text-7xl">SMART CROP</h1>
          <p className="mt-3 font-display text-xl text-wheat-400 sm:text-2xl">{t("home.tagline")}</p>
          <p className="mt-6 max-w-xl text-lg text-cream-100/90">
            Tell us about your soil and the weather. SMART CROP suggests the three crops that fit best, flags nutrients that look low, and names the fertilizer types worth asking an expert about.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link to="/dashboard" className="btn-gold px-7 py-3 text-base">{t("home.ctaDashboard")}</Link>
            <Link to="/recommend" className="btn bg-white/15 px-7 py-3 text-base text-white hover:bg-white/25">{t("home.ctaStart")}</Link>
            <Link to="/about" className="btn bg-white/10 px-7 py-3 text-base text-white hover:bg-white/20">{t("home.ctaAbout")}</Link>
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 py-16">
        <h2 className="text-3xl font-bold text-forest-900">{t("home.howTitle")}</h2>
        <ol className="mt-8 grid gap-6 md:grid-cols-4">
          {STEPS.map(([t, d], i) => (
            <li key={t} className="relative">
              <span className="flex h-10 w-10 items-center justify-center rounded-full bg-forest-800 font-display text-lg font-bold text-white">{i + 1}</span>
              <h3 className="mt-4 text-lg font-bold text-forest-900">{t}</h3>
              <p className="mt-1 text-sm text-forest-950/70">{d}</p>
            </li>
          ))}
        </ol>
      </section>

      <section className="bg-cream-50 py-16">
        <div className="mx-auto max-w-6xl px-4">
          <h2 className="text-3xl font-bold text-forest-900">What you get</h2>
          <dl className="mt-8 grid gap-x-10 gap-y-7 md:grid-cols-2 lg:grid-cols-3">
            {FEATURES.map(([t, d]) => (
              <div key={t} className="border-l-4 border-leaf-500 pl-4">
                <dt className="font-display text-lg font-bold text-forest-900">{t}</dt>
                <dd className="mt-1 text-sm text-forest-950/70">{d}</dd>
              </div>
            ))}
          </dl>
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 py-16">
        <h2 className="text-3xl font-bold text-forest-900">Supported regions</h2>
        <div className="mt-6 grid gap-5 md:grid-cols-2">
          <div className="card"><h3 className="text-xl font-bold text-forest-900">All Indian states and UTs</h3><p className="mt-1 text-sm text-forest-950/70">28 states and 8 Union Territories, with 790 districts from the Local Government Directory snapshot.</p></div>
          <div className="card"><h3 className="text-xl font-bold text-forest-900">Location-aware weather</h3><p className="mt-1 text-sm text-forest-950/70">Choose a district, search a village or town, or use browser coordinates. Locality coordinates depend on geocoder coverage.</p></div>
        </div>
        <div className="mt-5"><Notice tone="warn" title="Regional validation not done">
          Nationwide location coverage does not validate the generic Kaggle model for any Indian region. Its recommendations are not region-specific agricultural advice.
        </Notice></div>
      </section>

      <section className="bg-forest-900 py-16 text-cream-100">
        <div className="mx-auto grid max-w-6xl gap-8 px-4 md:grid-cols-[auto,1fr] md:items-center">
          <SdgBadges />
          <div>
            <h2 className="text-3xl font-bold text-white">Sustainable Development Goals</h2>
            <p className="mt-3"><strong>SDG 2 – Zero Hunger:</strong> supports crop choices suited to soil and climate.</p>
            <p className="mt-1"><strong>SDG 12 – Responsible Consumption and Production:</strong> highlights nutrient needs before fertilizer is used.</p>
            <p className="mt-3 text-sm text-cream-200/80">These contributions are supportive and have not been measured.</p>
          </div>
        </div>
      </section>
    </>
  );
}
