import { useState } from 'react';
import Sparkline from './Sparkline.jsx';
import { CHART, usd0, pct } from '../charts/chartTheme.js';
import { formatTransfer } from '../utils/transit.js';

const COLUMNS = [
  { key: 'route', label: 'Route' },
  { key: 'rep_price', label: 'From', numeric: true },
  { key: 'base_avg', label: 'Avg base', numeric: true },
  { key: 'opt_avg', label: 'Avg optimal', numeric: true },
  { key: 'transfer_avg_min', label: 'Avg transfer', numeric: true },
  { key: 'date_count', label: 'Dates', numeric: true },
  { key: 'change_pct', label: 'Change', numeric: true },
  { key: 'trend', label: 'Trend' },
];

function DirBadge({ r }) {
  if (r.direction === 'up') return <span className="mover-badge up">▲ {pct(r.change_pct)}</span>;
  if (r.direction === 'down') return <span className="mover-badge down">▼ {pct(r.change_pct)}</span>;
  if (r.direction === 'flat') return <span className="mover-badge flat">▬ {pct(r.change_pct)}</span>;
  return <span className="mover-badge new">new</span>;
}

export default function TransitOverviewTable({ routes, onSelect }) {
  const [sortKey, setSortKey] = useState('rep_price');
  const [asc, setAsc] = useState(true);

  function sortBy(key) {
    if (key === 'route' || key === 'trend') return;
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
        <h2>🔀 Connecting routes</h2>
        <span className="card-subtitle">{routes.length} directions via hub · click a row for details</span>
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
                  style={c.key !== 'route' && c.key !== 'trend' ? { cursor: 'pointer' } : undefined}
                >
                  {c.label}
                  {sortKey === c.key ? (asc ? ' ▲' : ' ▼') : ''}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {sorted.map((r) => (
              <tr key={`${r.origin}-${r.destination}`} onClick={() => onSelect(r)} className="row-clickable">
                <td>
                  <span className="ov-codes">{r.origin} → {r.via || '·'} → {r.destination}</span>
                  <span className="ov-cities">{r.city_origin} – {r.city_destination} via {r.city_via || '?'}</span>
                </td>
                <td className="num cell-price">{usd0(r.rep_price)}</td>
                <td className="num">{usd0(r.base_avg)}</td>
                <td className="num">{usd0(r.opt_avg)}</td>
                <td className="num">{formatTransfer(r.transfer_avg_min)}</td>
                <td className="num">{r.date_count ?? '—'}</td>
                <td className="num"><DirBadge r={r} /></td>
                <td><Sparkline values={r.sparkline} color={r.direction === 'up' ? CHART.up : r.direction === 'down' ? CHART.down : CHART.flat} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
