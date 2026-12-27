import { useState } from "react";
import { Link, NavLink, Outlet } from "react-router-dom";
import { useI18n } from "../lib/i18n";
import { SdgBadges } from "./ui";

const LINKS = [
  { to: "/dashboard", key: "nav.dashboard" },
  { to: "/planner", key: "nav.planner" },
  { to: "/recommend", key: "nav.recommend" },
  { to: "/market", key: "nav.market" },
  { to: "/mandi-prices", key: "nav.mandi" },
  { to: "/data-sources", key: "nav.sources" },
  { to: "/about", key: "nav.about" },
];

function Logo() {
  return (
    <Link to="/" className="flex items-center gap-2.5" aria-label="SMART CROP home">
      <svg width="30" height="30" viewBox="0 0 32 32" aria-hidden="true">
        <circle cx="16" cy="16" r="16" fill="#14412A" />
        <path d="M16 25V13M16 17c-4 0-6-2-6-6 4 0 6 2 6 6Zm0 2c4 0 6-2 6-6-4 0-6 2-6 6Z" stroke="#C9E6D0" strokeWidth="1.8" fill="none" strokeLinecap="round" />
      </svg>
      <span className="font-display text-lg font-bold tracking-wide text-forest-900">SMART CROP</span>
    </Link>
  );
}

export default function Layout() {
  const [open, setOpen] = useState(false);
  const { lang, setLang, t } = useI18n();
  return (
    <div className="flex min-h-screen flex-col">
      <header className="sticky top-0 z-30 border-b border-cream-200 bg-cream-50/95 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-2 px-4 py-3">
          <Logo />
          <nav className="hidden items-center gap-1 lg:flex" aria-label="Main">
            {LINKS.map((l) => (
              <NavLink key={l.to} to={l.to} end={l.to === "/"}
                className={({ isActive }) => `rounded-lg px-3 py-2 text-sm font-medium transition-colors ${isActive ? "bg-leaf-100 text-forest-900" : "text-forest-950/70 hover:text-forest-900"}`}>
                {t(l.key)}
              </NavLink>
            ))}
          </nav>
          <div className="flex items-center gap-2">
            <div className="inline-flex rounded-lg border border-cream-200 bg-white p-0.5 text-xs font-semibold" role="group" aria-label="Language">
              <button
                type="button"
                onClick={() => setLang("en")}
                aria-pressed={lang === "en"}
                className={`rounded-md px-2 py-1 ${lang === "en" ? "bg-forest-800 text-white" : "text-forest-900"}`}
              >
                EN
              </button>
              <button
                type="button"
                onClick={() => setLang("te")}
                aria-pressed={lang === "te"}
                className={`rounded-md px-2 py-1 ${lang === "te" ? "bg-forest-800 text-white" : "text-forest-900"}`}
              >
                తెలుగు
              </button>
            </div>
            <button className="btn-ghost lg:hidden" onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-label="Toggle menu">
              {open ? t("nav.close") : t("nav.menu")}
            </button>
          </div>
        </div>
        {open && (
          <nav className="border-t border-cream-200 bg-cream-50 px-4 py-2 lg:hidden" aria-label="Mobile">
            {LINKS.map((l) => (
              <NavLink key={l.to} to={l.to} end={l.to === "/"} onClick={() => setOpen(false)}
                className={({ isActive }) => `block rounded-lg px-3 py-3 text-sm font-medium ${isActive ? "bg-leaf-100 text-forest-900" : "text-forest-950/80"}`}>
                {t(l.key)}
              </NavLink>
            ))}
          </nav>
        )}
      </header>
      <main className="flex-1"><Outlet /></main>
      <footer className="bg-forest-950 text-cream-100">
        <div className="mx-auto grid max-w-6xl gap-8 px-4 py-10 md:grid-cols-3">
          <div>
            <p className="font-display text-xl font-bold">SMART CROP</p>
            <p className="mt-1 text-sm text-cream-200/80">Smart Farming Starts With Smart Decisions.</p>
            <div className="mt-4"><SdgBadges small /></div>
          </div>
          <div className="text-sm text-cream-200/80">
            <p className="font-semibold text-cream-100">Project</p>
            <p className="mt-2">Smart Crop Recommendation System Using Soil and Weather Data</p>
            <p>Mini Project Work, Department of AIML</p>
            <p>B.M.S. College of Engineering, Bengaluru</p>
          </div>
          <div className="text-sm text-cream-200/80">
            <p className="font-semibold text-cream-100">Please note</p>
            <p className="mt-2">An academic decision-support prototype with Andhra Pradesh &amp; Telangana live data integrations. It does not replace agricultural experts.</p>
            <p className="mt-2"><Link to="/admin/sync" className="underline text-leaf-200 hover:text-white">Admin Sync Monitor</Link></p>
          </div>
        </div>
      </footer>
    </div>
  );
}
