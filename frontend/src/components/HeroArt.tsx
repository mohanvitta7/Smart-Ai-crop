// Illustrated field in perspective: crop rows converge at the horizon. Drawn in SVG so it works offline.
export default function HeroArt() {
  const rows = Array.from({ length: 19 }, (_, i) => -300 + i * 100); // x positions along the bottom edge
  return (
    <svg viewBox="0 0 1200 640" preserveAspectRatio="xMidYMid slice" className="absolute inset-0 h-full w-full" aria-hidden="true">
      <defs>
        <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#9CC9D8" /><stop offset="0.6" stopColor="#F3D9A4" /><stop offset="1" stopColor="#F6C98A" />
        </linearGradient>
        <linearGradient id="soil" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#8B6B47" /><stop offset="1" stopColor="#5A412A" />
        </linearGradient>
      </defs>
      <rect width="1200" height="640" fill="url(#sky)" />
      <circle cx="860" cy="250" r="58" fill="#FFE9A8" opacity="0.95" />
      <circle cx="860" cy="250" r="95" fill="#FFE9A8" opacity="0.28" />
      <path d="M0 330 Q150 270 300 315 T600 300 T900 312 T1200 290 V360 H0Z" fill="#3E7A52" />
      <path d="M0 345 Q200 305 420 335 T800 330 T1200 325 V370 H0Z" fill="#2B5E3F" />
      <rect y="350" width="1200" height="290" fill="url(#soil)" />
      {rows.map((x, i) => (
        <line key={i} className="row-line" style={{ animationDelay: `${Math.abs(i - 9) * 0.07}s` }}
          x1="600" y1="352" x2={x} y2="640" stroke="#58B26B" strokeWidth={2 + Math.abs(i - 9) * 0.55} strokeLinecap="round" opacity="0.9" />
      ))}
      {[380, 420, 470, 530, 600].map((y, i) => (
        <line key={y} x1="0" x2="1200" y1={y} y2={y} stroke="#00000018" strokeWidth={1 + i * 0.5} />
      ))}
    </svg>
  );
}
