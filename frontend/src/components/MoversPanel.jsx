import Sparkline from './Sparkline.jsx';
import { CHART, usd0, pct } from '../charts/chartTheme.js';

function MoverRow({ r, dir, onSelect }) {
  const color = dir === 'up' ? CHART.up : CHART.down;
  return (
    <li className="mover-row" onClick={() => onSelect(r)}>
      <div className="mover-route">
        <span className="mover-codes">
          {r.origin} → {r.via ? `${r.via} → ` : ''}{r.destination}
        </span>
        <span className="mover-cities">{r.city_origin} – {r.city_destination}</span>
      </div>
      <Sparkline values={r.sparkline} color={color} />
      <div className="mover-prices">
        <span className="mover-old">{usd0(r.prev_rep_price)}</span>
        <span className="mover-arrow">→</span>
        <span className="mover-new">{usd0(r.rep_price)}</span>
      </div>
      <span className={`mover-badge ${dir}`}>
        {dir === 'up' ? '▲' : '▼'} {pct(r.change_pct)}
      </span>
    </li>
  );
}

export default function MoversPanel({ up, down, hasHistory, onSelect }) {
  const empty = up.length === 0 && down.length === 0;

  return (
    <section className="card">
      <div className="card-header">
        <h2>📈 Price movements</h2>
        <span className="card-subtitle">since the previous collection</span>
      </div>

      {empty ? (
        <div className="chart-empty">
          {hasHistory
            ? 'No notable changes since the last collection.'
            : 'No comparison yet — the first movements appear after the next collection (≤6h). Prices are being tracked from now on.'}
        </div>
      ) : (
        <div className="movers-grid">
          <div className="movers-col">
            <h3 className="movers-title down">▼ Got cheaper</h3>
            {down.length === 0 ? (
              <p className="movers-none">Nothing cheaper this round.</p>
            ) : (
              <ul className="movers-list">
                {down.map((r) => (
                  <MoverRow key={`${r.origin}-${r.destination}`} r={r} dir="down" onSelect={onSelect} />
                ))}
              </ul>
            )}
          </div>
          <div className="movers-col">
            <h3 className="movers-title up">▲ Got more expensive</h3>
            {up.length === 0 ? (
              <p className="movers-none">Nothing pricier this round.</p>
            ) : (
              <ul className="movers-list">
                {up.map((r) => (
                  <MoverRow key={`${r.origin}-${r.destination}`} r={r} dir="up" onSelect={onSelect} />
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
