import { usd0, usdSigned, shortDate } from '../charts/chartTheme.js';

// One competitor's flight(s) on one date. `flights` is the cells[code] array
// from /api/russia/route/<route>: usually one entry (same-day flight), two
// when only the ±1-day neighbours exist. `isMin` highlights the market min.
function CompetitorCell({ flights, marketMin }) {
  if (!flights || flights.length === 0) {
    return <td className="num cell-empty">—</td>;
  }
  const isMin = flights.some((f) => f.price === marketMin);
  return (
    <td className={`num ${isMin ? 'rus-min' : ''}`}>
      {flights.map((f, i) => (
        <span key={i} className={i > 0 ? 'rus-cell-alt' : undefined}>
          {usd0(f.price)}
          {f.shift !== 0 && (
            <span
              className="rus-shift"
              title={`Flight on ${shortDate(f.flight_date)} (±1 day comparison window)`}
            >
              {f.shift > 0 ? '+1' : '−1'}
            </span>
          )}
          {f.time && <span className="rus-cell-time">{f.time}</span>}
        </span>
      ))}
    </td>
  );
}

function DiffCell({ value }) {
  if (value == null) return <td className="num cell-empty">—</td>;
  const n = Math.round(value);
  const cls = n > 0 ? 'rus-diff-bad' : n < 0 ? 'rus-diff-good' : 'flat';
  const icon = n > 0 ? '▲' : n < 0 ? '▼' : '▬';
  return (
    <td className="num">
      <span className={`mover-badge ${cls}`}>{icon} {usdSigned(value)}</span>
    </td>
  );
}

// Comparison matrix: one row per departure date, Centrum vs every competitor
// seen on the route (±1-day window marked with superscript ⁻¹/⁺¹).
export default function RussiaMatrixTable({ detail }) {
  const competitors = detail.competitors || [];
  return (
    <section className="card">
      <div className="card-header">
        <h3>📋 Date-by-date comparison</h3>
        <span className="card-subtitle">
          collected {shortDate(detail.search_date)} · prices in USD ·
          −1/+1 = competitor flight taken from the adjacent day
        </span>
      </div>
      <div className="table-wrap">
        <table className="price-table">
          <thead>
            <tr>
              <th>Date</th>
              <th className="num">Market min</th>
              <th className="num">Centrum</th>
              {competitors.map((c) => (
                <th key={c.code} className="num" title={c.name}>{c.code}</th>
              ))}
              <th className="num">Diff</th>
            </tr>
          </thead>
          <tbody>
            {detail.rows.map((row) => (
              <tr key={row.departure_date}>
                <td>
                  {shortDate(row.departure_date)}
                  <span className="rus-cell-time">+{row.days_to_departure}d</span>
                </td>
                <td className="num">
                  {usd0(row.market_min)}
                  {row.market_min_airline && (
                    <span className="rus-cell-airline" title={row.market_min_airline}>
                      {row.market_min_airline}
                    </span>
                  )}
                </td>
                {row.centrum ? (
                  <td className="num cell-price">
                    {usd0(row.centrum.price)}
                    {row.centrum.time && (
                      <span className="rus-cell-time">{row.centrum.time}</span>
                    )}
                  </td>
                ) : (
                  <td className="num rus-gap">no flight</td>
                )}
                {competitors.map((c) => (
                  <CompetitorCell
                    key={c.code}
                    flights={row.cells[c.code]}
                    marketMin={row.market_min}
                  />
                ))}
                <DiffCell value={row.diff_vs_market} />
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
