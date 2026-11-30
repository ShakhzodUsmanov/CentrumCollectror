// Compact stat tile. Used for dashboard totals and per-route summary numbers.
// `trend` (optional): { direction: 'up'|'down'|'flat', text } renders a colored delta.
export default function KpiCard({ label, value, sub, trend, accent }) {
  return (
    <div className="kpi-card">
      <div className="kpi-label">{label}</div>
      <div className="kpi-value" style={accent ? { color: accent } : undefined}>{value}</div>
      {sub && <div className="kpi-sub">{sub}</div>}
      {trend && (
        <div className={`kpi-trend ${trend.direction}`}>
          {trend.direction === 'up' ? '▲' : trend.direction === 'down' ? '▼' : '▬'} {trend.text}
        </div>
      )}
    </div>
  );
}
