import { useState } from 'react';
import PriceLineChart from '../charts/PriceLineChart.jsx';
import { CHART, shortDate, shortDateWeekday } from '../charts/chartTheme.js';

// Price across the departure-date calendar for one route (the per-route line graph).
// Gaps (no line) mark days without a flight — nulls are not drawn as zero dips.
export default function DepartureCurveChart({ detail, subtitle = 'both directions across the collection horizon' }) {
  const [tier, setTier] = useState('base'); // 'base' | 'optimal' | 'both'
  const o = detail.origin;
  const d = detail.destination;

  const base = [
    { key: 'out_base', name: `${o}→${d} base`, color: CHART.outBase },
    { key: 'in_base', name: `${d}→${o} base`, color: CHART.inBase },
  ];
  const opt = [
    { key: 'out_opt', name: `${o}→${d} optimal`, color: CHART.outOpt, dashed: true },
    { key: 'in_opt', name: `${d}→${o} optimal`, color: CHART.inOpt, dashed: true },
  ];
  const series = tier === 'base' ? base : tier === 'optimal' ? opt : [...base, ...opt];

  const hasData = detail.departure_curve.some(
    (r) => r.out_base != null || r.in_base != null || r.out_opt != null || r.in_opt != null
  );

  return (
    <section className="card chart-card">
      <div className="card-header card-header-inline">
        <div>
          <h3>Price by departure date</h3>
          <span className="card-subtitle">{subtitle}</span>
        </div>
        <div className="seg-toggle">
          {['base', 'optimal', 'both'].map((v) => (
            <button
              key={v}
              className={`seg-btn ${tier === v ? 'active' : ''}`}
              onClick={() => setTier(v)}
            >
              {v[0].toUpperCase() + v.slice(1)}
            </button>
          ))}
        </div>
      </div>
      {hasData ? (
        <div className="chart-container">
          <PriceLineChart
            data={detail.departure_curve}
            xKey="date"
            xFormat={shortDate}
            tooltipXFormat={shortDateWeekday}
            series={series}
            height={300}
          />
        </div>
      ) : (
        <div className="chart-empty">No priced flights in the current data for this route.</div>
      )}
    </section>
  );
}
