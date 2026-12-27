import { lazy, Suspense, useEffect } from "react";
import { Route, Routes, useLocation } from "react-router-dom";
import Layout from "./components/Layout";

const Home = lazy(() => import("./pages/Home"));
const Dashboard = lazy(() => import("./pages/Dashboard"));
const Planner = lazy(() => import("./pages/Planner"));
const Market = lazy(() => import("./pages/Market"));
const MandiPrices = lazy(() => import("./pages/MandiPrices"));
const DataSources = lazy(() => import("./pages/DataSources"));
const AdminMonitoring = lazy(() => import("./pages/AdminMonitoring"));
const Recommend = lazy(() => import("./pages/Recommend"));
const Results = lazy(() => import("./pages/Results"));
const SoilAnalysis = lazy(() => import("./pages/SoilAnalysis"));
const Fertilizer = lazy(() => import("./pages/Fertilizer"));
const Expenses = lazy(() => import("./pages/Expenses"));
const About = lazy(() => import("./pages/About"));
const pageFallback = <div className="mx-auto max-w-6xl px-4 py-8" role="status">Loading page…</div>;

function ScrollTop() {
  const { pathname } = useLocation();
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [pathname]);
  return null;
}

export default function App() {
  return (
    <>
      <ScrollTop />
      <Routes>
        <Route element={<Layout />}>
          <Route path="/" element={<Suspense fallback={pageFallback}><Home /></Suspense>} />
          <Route path="/dashboard" element={<Suspense fallback={pageFallback}><Dashboard /></Suspense>} />
          <Route path="/planner" element={<Suspense fallback={pageFallback}><Planner /></Suspense>} />
          <Route path="/market" element={<Suspense fallback={pageFallback}><Market /></Suspense>} />
          <Route path="/mandi-prices" element={<Suspense fallback={pageFallback}><MandiPrices /></Suspense>} />
          <Route path="/data-sources" element={<Suspense fallback={pageFallback}><DataSources /></Suspense>} />
          <Route path="/admin/sync" element={<Suspense fallback={pageFallback}><AdminMonitoring /></Suspense>} />
          <Route path="/recommend" element={<Suspense fallback={pageFallback}><Recommend /></Suspense>} />
          <Route path="/results" element={<Suspense fallback={pageFallback}><Results /></Suspense>} />
          <Route path="/soil" element={<Suspense fallback={pageFallback}><SoilAnalysis /></Suspense>} />
          <Route path="/fertilizer" element={<Suspense fallback={pageFallback}><Fertilizer /></Suspense>} />
          <Route path="/expenses" element={<Suspense fallback={pageFallback}><Expenses /></Suspense>} />
          <Route path="/about" element={<Suspense fallback={pageFallback}><About /></Suspense>} />
          <Route path="*" element={<Suspense fallback={pageFallback}><Home /></Suspense>} />
        </Route>
      </Routes>
    </>
  );
}
