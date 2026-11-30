const TABS = [
  { id: 'dashboard', label: '📊 Dashboard' },
  { id: 'analytics', label: '🧭 Route Analytics' },
  { id: 'transit', label: '🔀 Connecting' },
  { id: 'transitAnalytics', label: '📈 Transit Analytics' },
  { id: 'live', label: '🔎 Live Search' },
  { id: 'russia', label: '🇷🇺 Russia' },
];

export default function TabNav({ active, onChange }) {
  return (
    <nav className="tab-nav">
      {TABS.map((t) => (
        <button
          key={t.id}
          className={`tab-btn ${active === t.id ? 'active' : ''}`}
          onClick={() => onChange(t.id)}
        >
          {t.label}
        </button>
      ))}
    </nav>
  );
}
