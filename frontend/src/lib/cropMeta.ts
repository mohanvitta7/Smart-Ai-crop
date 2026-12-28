import type { Lang } from "../i18n";

// Emoji fallback for each of the 22 dataset crops. To use real photos, drop files named
// <crop>.jpg (e.g. rice.jpg) into frontend/public/crops/ – they are picked up automatically.
export const CROP_EMOJI: Record<string, string> = {
  rice: "🌾", maize: "🌽", chickpea: "🫛", kidneybeans: "🫘", pigeonpeas: "🫛", mothbeans: "🫘",
  mungbean: "🫛", blackgram: "🫘", lentil: "🫘", pomegranate: "🍎", banana: "🍌", mango: "🥭",
  grapes: "🍇", watermelon: "🍉", muskmelon: "🍈", apple: "🍎", orange: "🍊", papaya: "🥭",
  coconut: "🥥", cotton: "☁️", jute: "🌿", coffee: "☕", chilli: "🌶️", tomato: "🍅", onion: "🧅",
  groundnut: "🥜", soybean: "🫘", sunflower: "🌻", sesame: "🌾", wheat: "🌾",
};

const CROP_NAMES_I18N: Record<string, { en: string; te: string; hi: string }> = {
  rice: { en: "Paddy / Rice", te: "వరి", hi: "धान" },
  paddy: { en: "Paddy", te: "వరి", hi: "धान" },
  chilli: { en: "Chilli", te: "మిర్చి", hi: "मिर्च" },
  groundnut: { en: "Groundnut", te: "వేరుశనగ", hi: "मूंगफली" },
  cotton: { en: "Cotton", te: "పత్తి", hi: "कपास" },
  chickpea: { en: "Bengal Gram", te: "శనగ", hi: "चना" },
  tomato: { en: "Tomato", te: "టమాటా", hi: "टमाटर" },
  onion: { en: "Onion", te: "ఉల్లిపాయ", hi: "प्याज" },
  maize: { en: "Maize", te: "మొక్కజొన్న", hi: "मक्का" },
  pigeonpeas: { en: "Red Gram", te: "కందులు", hi: "अरहर / तूर" },
  mungbean: { en: "Green Gram", te: "పెసలు", hi: "मूंग" },
  blackgram: { en: "Black Gram", te: "మినుములు", hi: "उड़द" },
  soybean: { en: "Soybean", te: "సోయాబీన్", hi: "सोयाबीन" },
  sunflower: { en: "Sunflower", te: "పొద్దుతిరుగుడు", hi: "सूरजमुखी" },
  sesame: { en: "Sesame", te: "నువ్వులు", hi: "तिल" },
  wheat: { en: "Wheat", te: "గోధుమ", hi: "गेहूं" },
  banana: { en: "Banana", te: "అరటి", hi: "केला" },
  mango: { en: "Mango", te: "మామిడి", hi: "आम" },
  papaya: { en: "Papaya", te: "బొప్పాయి", hi: "पपीता" },
  coconut: { en: "Coconut", te: "కొబ్బరి", hi: "नारियल" },
  watermelon: { en: "Watermelon", te: "పుచ్చకాయ", hi: "तरबूज" },
  muskmelon: { en: "Muskmelon", te: "కర్బూజా", hi: "खरबूजा" },
  grapes: { en: "Grapes", te: "ద్రాక్ష", hi: "अंगूर" },
  orange: { en: "Orange", te: "నారింజ", hi: "संतरा" },
  pomegranate: { en: "Pomegranate", te: "దానిమ్మ", hi: "अनार" },
  apple: { en: "Apple", te: "ఆపిల్", hi: "सेब" },
  lentil: { en: "Lentil", te: "మసూర్ పప్పు", hi: "मसूर" },
  kidneybeans: { en: "Kidney Beans", te: "రాజ్మా", hi: "राजमा" },
  mothbeans: { en: "Moth Beans", te: "మొత్ బీన్స్", hi: "मोठ" },
  jute: { en: "Jute", te: "జనపనార", hi: "जूट" },
  coffee: { en: "Coffee", te: "కాఫీ", hi: "कॉफ़ी" },
};

export const cropTitle = (c: string, lang: Lang = "en"): string => {
  const key = c.toLowerCase();
  if (CROP_NAMES_I18N[key]) return CROP_NAMES_I18N[key][lang];
  return c.charAt(0).toUpperCase() + c.slice(1).replace(/beans$/, " beans").replace(/peas$/, " peas");
};

export const cropEmoji = (c: string) => CROP_EMOJI[c.toLowerCase()] ?? "🌱";
