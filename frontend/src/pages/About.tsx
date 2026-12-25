import { useEffect, useState, type ReactNode } from "react";
import { api, apiV2 } from "../lib/api";
import { Notice, PageHeader, SdgBadges } from "../components/ui";
import type { Health } from "../types";

function Section({ title, children }: { title: string; children: ReactNode }) {
  return <section className="card"><h2 className="text-2xl font-bold text-forest-900">{title}</h2><div className="mt-3 space-y-2 text-sm leading-relaxed text-forest-950/85">{children}</div></section>;
}
const FLOW = ["User", "React interface", "FastAPI backend", "Random Forest + predict_proba()", "Soil analysis", "Fertilizer rules", "Results dashboard"];
const STACK = [
  ["Frontend", "React, TypeScript, Tailwind CSS, Recharts"],
  ["Backend", "Python, FastAPI, Pandas, NumPy, Scikit-learn, Joblib"],
  ["Machine learning", "RandomForestClassifier on the Kaggle Crop Recommendation Dataset"],
  ["Weather and location", "Local Government Directory, Open-Meteo Weather/Geocoding, optional WeatherAPI.com and OpenWeather"],
];

export default function About() {
  const [h, setH] = useState<Health | null>(null);
  const [comp, setComp] = useState<Record<string, any> | null>(null);
  useEffect(() => {
    api.health().then(setH).catch(() => undefined);
    apiV2.mlComparison().then(setComp).catch(() => undefined);
  }, []);
  const m = h?.model_info;
  return (
    <>
      <PageHeader title="About the project" subtitle="Smart Crop Recommendation System Using Soil and Weather Data" />
      <div className="mx-auto max-w-4xl space-y-6 px-4 py-8">
        <Section title="Introduction"><p>Agriculture supports livelihoods and food security throughout India. SMART CROP supports location selection across all 28 states, 8 Union Territories and the 790 districts in its LGD snapshot. Nitrogen, phosphorus, potassium, pH, temperature, humidity and rainfall are used as model inputs; results remain generic benchmark-based suggestions.</p></Section>
        <Section title="Problem statement"><ul className="list-disc pl-5"><li>Crops may be selected without enough soil and weather analysis.</li><li>Unsuitable crop selection can affect productivity.</li><li>Improper fertilizer use can raise costs and environmental impact.</li><li>A data-driven recommendation system can support better decisions.</li></ul></Section>
        <Section title="Objectives"><ol className="list-decimal pl-5"><li>Recommend the top three suitable crops using a Random Forest classifier.</li><li>Analyze soil nutrients and pH to identify possible nutrient concerns.</li><li>Suggest rule-based fertilizer options.</li><li>Support manual and automatic (Open-Meteo) weather entry.</li></ol></Section>
        <Section title="Methodology">
          <p>Training: load the CSV with Pandas, check missing values and duplicates, explore the data, use seven features (N, P, K, temperature, humidity, pH, rainfall) with the crop label as target, split 80:20, train a RandomForestClassifier and save it with Joblib.</p>
          <p>Inference: collect the seven inputs, load the model, call predict_proba(), sort in descending order and return the top three crops. Scores are vote shares, not guaranteed probabilities of success.</p>
          <p>Soil and fertilizer modules are rule-based. They suggest fertilizer types only; no application quantities are calculated.</p>
        </Section>
        <Section title="System architecture">
          <div className="flex flex-wrap items-center gap-2">{FLOW.map((x, i) => <span key={x} className="flex items-center gap-2"><span className="rounded-lg bg-forest-800 px-3 py-1.5 text-white">{x}</span>{i < FLOW.length - 1 && <span aria-hidden="true">→</span>}</span>)}</div>
          <p>Location names/codes come from the Local Government Directory; subdistricts are looked up on demand and village/town candidates come from Open-Meteo geocoding. Weather can use selected coordinates, browser geolocation or district lookup, with Open-Meteo as the default provider. Rainfall is always entered manually because the dataset’s aggregation period is undocumented.</p>
        </Section>
        <Section title="Technology stack"><dl className="grid gap-2 sm:grid-cols-2">{STACK.map(([k, v]) => <div key={k}><dt className="font-semibold">{k}</dt><dd>{v}</dd></div>)}</dl>
          <Notice tone="info" title="Change from the proposal"><p>The proposal and Review 1 specify a Streamlit interface. This implementation uses React with a FastAPI backend instead; the algorithm, dataset, scope and modules are unchanged.</p></Notice></Section>
        <Section title="Model details (from the trained model on the server)">
          {m ? (
              <>
                <ul className="list-disc pl-5">
                  <li>{m.algorithm}, {m.n_estimators} trees, {m.n_rows} records, {m.n_features} features, {m.n_classes} crop classes.</li>
                  <li>Split: {m.split}. Train rows {m.n_train}, test rows {m.n_test}.</li>
                  <li>Hold-out test accuracy on the benchmark dataset: {(m.test_accuracy * 100).toFixed(2)}%.</li>
                  <li>Macro precision: {(m.test_precision_macro * 100).toFixed(2)}%; macro recall: {(m.test_recall_macro * 100).toFixed(2)}%; macro F1: {(m.test_f1_macro * 100).toFixed(2)}%; weighted F1: {(m.test_f1_weighted * 100).toFixed(2)}%.</li>
                  <li>Model artifact trained with scikit-learn {m.scikit_learn_version}.</li>
                  <li>{m.note}</li>
                </ul>
                <details className="text-sm">
                  <summary className="cursor-pointer font-semibold text-forest-800">View confusion matrix (actual rows, predicted columns)</summary>
                  <div className="mt-3 overflow-x-auto">
                    <table className="min-w-max text-right text-xs">
                      <thead><tr><th className="sticky left-0 bg-white px-2 py-1 text-left">Actual / predicted</th>{m.confusion_matrix_labels.map((label) => <th key={label} className="px-2 py-1">{label}</th>)}</tr></thead>
                      <tbody>{m.confusion_matrix_labels.map((label, row) => (
                        <tr key={label} className="border-t border-cream-200">
                          <th className="sticky left-0 bg-white px-2 py-1 text-left">{label}</th>
                          {m.confusion_matrix[row].map((count, column) => <td key={m.confusion_matrix_labels[column]} className="px-2 py-1">{count}</td>)}
                        </tr>
                      ))}</tbody>
                    </table>
                  </div>
                </details>
              </>
          ) : <p>Model details unavailable. Start the backend and train the model.</p>}
        </Section>
        <Section title="Random Forest vs XGBoost Evaluation & Leakage Audit">
          {comp ? (
            <div className="space-y-2">
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-cream-200 text-forest-950/60">
                      <th className="py-1.5">Model</th>
                      <th>Hold-out Accuracy</th>
                      <th>5-Fold CV Mean ± Std</th>
                      <th>Hold-out Macro F1</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(comp.models ?? {}).map(([key, val]: [string, any]) => (
                      <tr key={key} className="border-b border-cream-200">
                        <td className="py-1.5 font-semibold">{val.algorithm}</td>
                        <td>{(val.holdout_accuracy * 100).toFixed(2)}%</td>
                        <td>{(val.cv_5fold_mean * 100).toFixed(2)}% ± {(val.cv_5fold_std * 100).toFixed(2)}%</td>
                        <td>{(val.holdout_f1_macro * 100).toFixed(2)}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Notice tone="warn" title="Leakage & Separability Audit">
                <p>{comp.dataset_audit?.leakage_assessment}</p>
                <p>{comp.regional_applicability_warning}</p>
              </Notice>
            </div>
          ) : <p>Run `python -m app.ml.evaluate_models` to generate comparison metrics.</p>}
        </Section>
        <Section title="SDG contributions"><SdgBadges /><p><strong>SDG 2 – Zero Hunger:</strong> supports crop choices suited to soil and climate.</p><p><strong>SDG 12 – Responsible Consumption and Production:</strong> highlights nutrient needs before fertilizer use.</p><p>The contribution is supportive and has not been measured.</p></Section>
        <Section title="Limitations">
          <ul className="list-disc pl-5">
            <li>The dataset is a generic benchmark. The model is not validated for agricultural recommendations in any Indian state or UT.</li>
            <li>The dataset’s N, P and K are not kg/ha lab values, so soil status for them is relative to the dataset.</li>
            <li>The dataset does not document its rainfall period, so rainfall is manual and API precipitation is reference only.</li>
            <li>Weather from Open-Meteo is model-based current data and may differ from conditions in a particular field.</li>
            <li>The LGD snapshot contains district names and codes but no coordinates; existing AP/Telangana coordinates are approximate, and other locations depend on geocoding or browser coordinates.</li>
            <li>No nationwide soil, seasonal crop, district crop or agro-climatic dataset has been imported. Soil source labels are user-declared, not independently verified.</li>
            <li>No fertilizer quantities, yield, irrigation or seasonal advice. Out of scope.</li>
            <li>An academic decision-support prototype; it does not replace agricultural experts.</li>
          </ul>
        </Section>
      </div>
    </>
  );
}
