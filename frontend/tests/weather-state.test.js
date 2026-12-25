import assert from "node:assert/strict";
import test from "node:test";
import { buildWeatherInput, WeatherRequestTracker } from "../src/lib/weatherState.js";

const automaticWeather = {
  provider: "open-meteo",
  source_label: "Open-Meteo Weather API",
  data_kind: "Model-based current conditions.",
  temperature_c: 24,
  humidity_pct: 67,
  observed_at: "2026-12-15T10:00",
  retrieved_at: "2026-12-15T10:01:00Z",
};

test("outdated weather responses are rejected after a newer request or location change", () => {
  const requests = new WeatherRequestTracker();
  const previousLocationRequest = requests.begin();
  const currentLocationRequest = requests.begin();

  assert.equal(requests.isCurrent(previousLocationRequest), false);
  assert.equal(requests.isCurrent(currentLocationRequest), true);

  requests.invalidate();
  assert.equal(requests.isCurrent(currentLocationRequest), false);
});

test("manual inputs stay manual even when automatic weather was fetched earlier", () => {
  const input = buildWeatherInput("manual", "19", "58", automaticWeather);

  assert.deepEqual(input, {
    temperature: 19,
    humidity: 58,
    weather_source: { mode: "manual" },
  });
});

test("automatic inputs use fetched values rather than retained manual values", () => {
  const input = buildWeatherInput("automatic", "19", "58", automaticWeather);

  assert.equal(input.temperature, 24);
  assert.equal(input.humidity, 67);
  assert.equal(input.weather_source.mode, "automatic");
});
