import { useState } from 'react';
import { usd0, usdSigned } from '../charts/chartTheme.js';

const COLUMNS = [
  { key: 'route', label: 'Route' },
  { key: 'avg_centrum', label: 'Avg Centrum', numeric: true },
  { key: 'market_min_period', label: 'Market min', numeric: true },
  { key: 'compared_days', label: 'Compared days', numeric: true },
  { key: 'times_more_expensive', label: 'More expensive', numeric: true },
  { key: 'avg_diff', label: 'Avg diff', numeric: true },
  { key: 'gaps', label: 'Gaps', numeric: true },
];

// Positive diff = Centrum pricier than the market minimum (bad → red);
// icon + label always accompany the color.
function DiffBadge({ value }) {
  if (value == null) return <span className="cell-empty">—</span>;
  const n = Math.round(value);
  if (n === 0) return <span className="mover-badge flat">▬ $0</span>;
  const cls = n > 0 ? 'rus-diff-bad' : 'rus-diff-good';
  return <span className={`mover-badge ${cls}`}>{n > 0 ? '▲' : '▼'} {usdSigned(value)}</span>;
}

export default function RussiaRoutesTable({ routes, onSelect }) {
  const [sortKey, setSortKey] = useState('avg_diff');
  const [asc, setAsc] = useState(false);

  function sortBy(key) {
    if (key === 'route') return;
    if (key === sortKey) setAsc(!asc);
    else {
      setSortKey(key);
      setAsc(true);
    }
  }

  const sorted = [...routes].sort((a, b) => {
    const va = a[sortKey];
    const vb = b[sortKey];
    if (va == null) return 1;
    if (vb == null) return -1;
    return asc ? va - vb : vb - va;
  });

  return (
    <section className="card">
      <div className="card-header">
        <h2>🗺️ Routes vs market</h2>
        <span className="card-subtitle">
          {routes.length} routes · click a row for the full comparison
        </span>
      </div>
      <div className="table-wrap">
        <table className="price-table overview-table">
          <thead>
            <tr>
              {COLUMNS.map((c) => (
                <th
                  key={c.key}
                  className={c.numeric ? 'num' : ''}
                  onClick={() => sortBy(c.key)}
                  style={c.key !== 'route' ? { cursor: 'pointer' } : undefined}
                >
                  {c.label}
                  {sortKey === c.key ? (asc ? ' ▲' : ' ▼') : ''}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {sorted.map((r) => (
              <tr key={r.route} onClick={() => onSelect(r.route)} className="row-clickable">
                <td><span className="ov-codes">{r.route.replace('-', ' → ')}</span></td>
                <td className="num cell-price">{usd0(r.avg_centrum)}</td>
                <td className="num">{usd0(r.market_min_period)}</td>
                <td className="num">{r.compared_days ?? '—'} of {r.dates}</td>
                <td className="num">
                  {r.times_more_expensive == null
                    ? '—'
                    : `${r.times_more_expensive} of ${r.compared_days}`}
                </td>
                <td className="num"><DiffBadge value={r.avg_diff} /></td>
                <td className="num">{r.gaps ?? '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
