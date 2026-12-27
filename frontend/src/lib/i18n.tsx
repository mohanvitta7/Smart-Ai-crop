import { createContext, useContext, useState, type ReactNode } from "react";

export type Lang = "en" | "te";

const STORAGE_KEY = "smartcrop:lang";

const TRANSLATIONS: Record<string, { en: string; te: string }> = {
  // Navigation
  "nav.dashboard": { en: "Dashboard", te: "డ్యాష్‌బోర్డ్" },
  "nav.planner": { en: "4-Month Planner", te: "4-నెలల ప్రణాళిక" },
  "nav.recommend": { en: "Crop ML", te: "పంట సిఫార్సు" },
  "nav.market": { en: "Market & Profit", te: "మార్కెట్ & లాభం" },
  "nav.mandi": { en: "Mandi Prices", te: "మండి ధరలు" },
  "nav.expenses": { en: "Expenses", te: "ఖర్చులు" },
  "nav.sources": { en: "Data Sources", te: "డేటా వనరులు" },
  "nav.about": { en: "About", te: "ప్రాజెక్ట్ వివరాలు" },
  "nav.adminSync": { en: "Admin Sync Monitor", te: "అడ్మిన్ సింక్ మానిటర్" },
  "nav.menu": { en: "Menu", te: "మెనూ" },
  "nav.close": { en: "Close", te: "మూసివేయి" },

  // Home
  "home.tagline": {
    en: "Smart Farming Starts With Smart Decisions.",
    te: "తెలివైన నిర్ణయాలతో స్మార్ట్ వ్యవసాయం ప్రారంభమవుతుంది.",
  },
  "home.region": {
    en: "Andhra Pradesh & Telangana Decision-Support Platform",
    te: "ఆంధ్రప్రదేశ్ & తెలంగాణ వ్యవసాయ నిర్ణయ వేదిక",
  },
  "home.ctaDashboard": { en: "Open Live Dashboard", te: "లైవ్ డ్యాష్‌బోర్డ్ తెరవండి" },
  "home.ctaStart": { en: "Get Started", te: "ప్రారంభించండి" },
  "home.ctaAbout": { en: "About the project", te: "ప్రాజెక్ట్ గురించి" },
  "home.howTitle": { en: "How it works", te: "ఇది ఎలా పనిచేస్తుంది" },

  // Dashboard
  "dash.title": { en: "SmartCrop AI Dashboard", te: "స్మార్ట్‌క్రాప్ AI డ్యాష్‌బోర్డ్" },
  "dash.subtitle": {
    en: "Real-time decision support for Andhra Pradesh & Telangana — verified 4-month crops, live weather, soil moisture, historical climate, and farm advisories.",
    te: "ఆంధ్రప్రదేశ్ & తెలంగాణ రైతుల కోసం 4-నెలల పంటలు, వాతావరణం, నేల తేమ, మరియు వ్యవసాయ సలహాలు.",
  },
  "dash.openPlanner": { en: "Open 4-Month Planner", te: "4-నెలల ప్రణాళిక తెరవండి" },
  "dash.dataTransparency": { en: "Data Transparency", te: "డేటా పారదర్శకత" },
  "dash.locHeader": {
    en: "1. Location, Season & Optional Soil Health Card",
    te: "1. ప్రాంతం, సీజన్ & నేల ఆరోగ్య కార్డు వివరాలు",
  },
  "dash.state": { en: "State", te: "రాష్ట్రం" },
  "dash.district": { en: "District", te: "జిల్లా" },
  "dash.mandal": { en: "Mandal (LGD)", te: "మండలం (LGD)" },
  "dash.season": { en: "Season", te: "సీజన్" },
  "dash.area": { en: "Area (Acres)", te: "విస్తీర్ణం (ఎకరాలు)" },
  "dash.refresh": { en: "Refresh Dashboard", te: "డ్యాష్‌బోర్డ్ రిఫ్రెష్" },
  "dash.dataUpdated": { en: "DATA UPDATED (Asia/Kolkata IST)", te: "డేటా నవీకరణ వివరాలు (IST)" },
  "dash.weather": { en: "Real-Time Weather", te: "ప్రస్తుత వాతావరణం" },
  "dash.soilMoisture": { en: "Soil Moisture & Seasonal Climate", te: "నేల తేమ & సీజనల్ వాతావరణం" },
  "dash.soilHealth": { en: "Soil Health Assessment (ICAR Standards)", te: "నేల ఆరోగ్య విశ్లేషణ (ICAR)" },
  "dash.topCrops": { en: "Top 3 Suitable 4-Month Crops", te: "అనువైన టాప్ 3 పంటలు (4 నెలలు)" },
  "dash.irrigationRisk": { en: "Irrigation & Disease Risk", te: "నీటిపారుదల & తెగుళ్ల ముప్పు" },
  "dash.yieldEst": { en: "Yield Estimate", te: "దిగుబడి అంచనా" },
  "dash.marketProfit": { en: "Market & Profit", te: "మార్కెట్ & లాభం" },

  // Planner
  "plan.title": { en: "4-Month Cultivation Planner", te: "4-నెలల సాగు ప్రణాళిక" },
  "plan.subtitle": {
    en: "Strict sowing-to-harvest schedule (Month 1 Sowing → Month 2 Vegetative → Month 3 Flowering/Fruiting → Month 4 Harvesting). Only verified ≤120-day crops allowed.",
    te: "విత్తనం నుండి కోత వరకు 4-నెలల సాగు షెడ్యూల్ (≤120 రోజుల పంటలు మాత్రమే).",
  },
  "plan.save": { en: "Save & Track Plan", te: "ప్రణాళిక సేవ్ చేయండి" },

  // Market
  "mkt.title": { en: "Market Prices & Profitability", te: "మార్కెట్ ధరలు & లాభదాయకత" },
  "mkt.subtitle": {
    en: "Official Agmarknet (data.gov.in) mandi integration, CSV bulletin import, and transparent profit estimation.",
    te: "అధికారిక ఆగ్మార్క్‌నెట్ మండి ధరలు, CSV దిగుమతి, మరియు లాభ అంచనా.",
  },
  "mkt.fetch": { en: "Fetch Prices", te: "ధరలు పొందండి" },
  "mkt.calc": { en: "Calculate Profit Estimate", te: "లాభం లెక్కించండి" },

  // Recommend
  "rec.title": { en: "Crop Recommendation", te: "పంట సిఫార్సు (ML)" },
  "rec.submit": { en: "Get crop recommendations", te: "పంట సిఫార్సులు పొందండి" },
  "rec.sample": { en: "Use sample data", te: "నమూనా డేటా ఉపయోగించండి" },

  // Data Sources & About
  "src.title": { en: "Data Sources & Quality Transparency", te: "డేటా వనరులు & నాణ్యత" },
  "about.title": { en: "About the project", te: "ప్రాజెక్ట్ వివరాలు" },

  // Nationwide Mandi Prices
  "mandi.title": { en: "Nationwide Mandi Prices", te: "దేశవ్యాప్త మండి ధరలు" },
  "mandi.subtitle": {
    en: "Official AGMARKNET variety-wise daily market prices across India, state & all-India Top 5 rankings, 7/30/90-day daily charts, multi-mandi comparison, and transport-adjusted return estimates.",
    te: "భారతదేశవ్యాప్తంగా అధికారిక ఆగ్మార్క్‌నెట్ మండి ధరలు, రాష్ట్ర & దేశ టాప్ 5 మార్కెట్లు, 7/30/90-రోజుల చార్టులు, మరియు రవాణా ఖర్చుతో కూడిన రాబడి అంచనా.",
  },
  "mandi.freshness": { en: "Data Freshness", te: "డేటా తాజాదనం" },
  "mandi.filterTitle": { en: "Filter by Location, Crop & Variety", te: "ప్రాంతం, పంట & రకం ద్వారా వడపోత" },
  "mandi.topState": { en: "Top 5 Markets in", te: "టాప్ 5 మార్కెట్లు:" },
  "mandi.topIndia": { en: "Top 5 Markets Across India", te: "భారతదేశవ్యాప్తంగా టాప్ 5 మార్కెట్లు" },
  "mandi.tableTitle": { en: "Current Mandi Price Table", te: "ప్రస్తుత మండి ధరల పట్టిక" },
  "mandi.historyTitle": { en: "Historical Price Trends (Daily Observations)", te: "చారిత్రక ధరల ధోరణి (రోజువారీ)" },
  "mandi.compareTitle": { en: "Compare Multiple Mandis (up to 5)", te: "బహుళ మండీల పోలిక (గరిష్టంగా 5)" },
  "mandi.calcTitle": { en: "Transport-Adjusted Net Return Calculator", te: "రవాణా ఖర్చుతో నికర రాబడి లెక్కింపు" },
};

interface I18nCtx {
  lang: Lang;
  setLang: (l: Lang) => void;
  t: (key: string) => string;
}

const Ctx = createContext<I18nCtx>({
  lang: "en",
  setLang: () => {},
  t: (k) => TRANSLATIONS[k]?.en ?? k,
});

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setState] = useState<Lang>(() => {
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      return saved === "te" ? "te" : "en";
    } catch {
      return "en";
    }
  });

  const setLang = (l: Lang) => {
    setState(l);
    try {
      localStorage.setItem(STORAGE_KEY, l);
    } catch {
      /* ignore */
    }
  };

  const t = (key: string) => TRANSLATIONS[key]?.[lang] ?? TRANSLATIONS[key]?.en ?? key;

  return <Ctx.Provider value={{ lang, setLang, t }}>{children}</Ctx.Provider>;
}

export const useI18n = () => useContext(Ctx);
