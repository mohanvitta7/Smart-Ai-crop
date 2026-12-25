export class WeatherRequestTracker {
  #latestRequestId = 0;

  begin() {
    this.#latestRequestId += 1;
    return this.#latestRequestId;
  }

  invalidate() {
    this.#latestRequestId += 1;
  }

  isCurrent(requestId) {
    return requestId === this.#latestRequestId;
  }
}

export function buildWeatherInput(mode, manualTemperature, manualHumidity, automaticWeather) {
  if (mode === "manual") {
    return {
      temperature: Number(manualTemperature),
      humidity: Number(manualHumidity),
      weather_source: { mode: "manual" },
    };
  }

  if (!automaticWeather) return null;

  return {
    temperature: automaticWeather.temperature_c,
    humidity: automaticWeather.humidity_pct,
    weather_source: {
      mode: "automatic",
      provider: automaticWeather.provider,
      source_label: automaticWeather.source_label,
      retrieved_at: automaticWeather.retrieved_at,
      observed_at: automaticWeather.observed_at,
      data_kind: automaticWeather.data_kind,
    },
  };
}
