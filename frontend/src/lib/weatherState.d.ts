import type { WeatherResult } from "../types";

export class WeatherRequestTracker {
  begin(): number;
  invalidate(): void;
  isCurrent(requestId: number): boolean;
}

export type WeatherMode = "automatic" | "manual";

export type WeatherInput = {
  temperature: number;
  humidity: number;
  weather_source:
    | { mode: "manual" }
    | {
        mode: "automatic";
        provider: WeatherResult["provider"];
        source_label: string;
        retrieved_at: string;
        observed_at: string | null;
        data_kind: string;
      };
};

export function buildWeatherInput(
  mode: WeatherMode,
  manualTemperature: string,
  manualHumidity: string,
  automaticWeather: WeatherResult | null,
): WeatherInput | null;
