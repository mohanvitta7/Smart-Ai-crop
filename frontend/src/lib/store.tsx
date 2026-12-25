import { createContext, useContext, useState, type ReactNode } from "react";
import type { RecommendResult } from "../types";

interface Ctx { result: RecommendResult | null; setResult: (r: RecommendResult | null) => void }
const KEY = "smartcrop:last-result";
const StoreCtx = createContext<Ctx>({ result: null, setResult: () => {} });

function load(): RecommendResult | null {
  try { const raw = sessionStorage.getItem(KEY); return raw ? (JSON.parse(raw) as RecommendResult) : null; }
  catch { return null; }
}

export function StoreProvider({ children }: { children: ReactNode }) {
  const [result, setState] = useState<RecommendResult | null>(load);
  const setResult = (r: RecommendResult | null) => {
    setState(r);
    try { r ? sessionStorage.setItem(KEY, JSON.stringify(r)) : sessionStorage.removeItem(KEY); } catch { /* ignore */ }
  };
  return <StoreCtx.Provider value={{ result, setResult }}>{children}</StoreCtx.Provider>;
}
export const useResult = () => useContext(StoreCtx);
