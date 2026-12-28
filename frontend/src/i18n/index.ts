import en from "./locales/en/translation.json";
import te from "./locales/te/translation.json";
import hi from "./locales/hi/translation.json";

export type Lang = "en" | "te" | "hi";

export const SUPPORTED_LANGUAGES: { code: Lang; label: string }[] = [
  { code: "en", label: "English" },
  { code: "te", label: "తెలుగు" },
  { code: "hi", label: "हिन्दी" },
];

type NestedDict = Record<string, any>;

const DICTIONARIES: Record<Lang, NestedDict> = { en, te, hi };

function lookup(dict: NestedDict, key: string): string | undefined {
  const parts = key.split(".");
  let cur: any = dict;
  for (const p of parts) {
    if (cur == null || typeof cur !== "object") return undefined;
    cur = cur[p];
  }
  return typeof cur === "string" ? cur : undefined;
}

export function translate(lang: Lang, key: string): string {
  return lookup(DICTIONARIES[lang], key) ?? lookup(DICTIONARIES.en, key) ?? key;
}
