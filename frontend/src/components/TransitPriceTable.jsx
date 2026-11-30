import { useState } from 'react';
import { formatTransfer } from '../utils/transit.js';

const DAYS = ['', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

function formatPrice(v) {
  if (v == null) return <span className="cell-empty">—</span>;
  return <span className="cell-price">${Math.round(v)}</span>;
}

// Plain (uncolored) money cell — used for the one-way compare columns so they
// don't visually compete with the itinerary's own Base/Optimal prices.
function formatMoney(v) {
  if (v == null) return <span className="cell-empty">—</span>;
  const r = Math.round(v);
  return r < 0 ? `-$${Math.abs(r)}` : `$${r}`;
}

function formatDate(iso) {
  if (!iso) return '—';
  const d = new Date(iso + 'T00:00:00');
  return d.toLocaleDateString('en-GB', { day: '2-digit', month: '2-digit', year: 'numeric' });
}

// Departure-date cell: the date with the leg's local departure time under it
// (older collections predate time capture, so the sub-line can be absent).
function DateCell({ iso, time }) {
  return (
    <td className="date-cell">
      {formatDate(iso)}
      {time && <span className="ov-cities">{time}</span>}
    </td>
  );
}

// One-way compare cell: Base fare on top, the Optimal fare below it — each
// Diff column compares a tier against ITS OWN one-way sum.
function OwCell({ base, opt }) {
  return (
    <td className="ow-cell">
      {formatMoney(base)}
      {opt != null && <span className="ov-cities">opt ${Math.round(opt)}</span>}
    </td>
  );
}

// One leg's tariff cell: segment on top, class + fare below (the site's
// "Тарифы" panel, e.g. "DYU-TAS / W|Wbase $48"). A through fare shows the same
// class on both legs with the amount on leg 1 only.
function LegCell({ code, fareClass, amount }) {
  return (
    <td className="leg-cell">
      <span className="ov-codes">{code || '—'}</span>
      <span className="ov-cities">
        {fareClass || '—'}{amount != null ? ` · $${Math.round(amount)}` : ''}
      </span>
    </td>
  );
}

// Column model: sortable numeric columns cover the asked-for orderings
// (price asc/desc, transfer duration, DTD, one-way compare).
const COLUMNS = [
  { key: 'flight_date', label: 'Date leg 1', sortable: true },
  { key: 'weekday', label: 'Day' },
  { key: 'flight_date_leg2', label: 'Date leg 2' },
  { key: 'via', label: 'Via' },
  { key: 'transfer_minutes', label: 'Transfer', sortable: true },
  { key: 'price_base', label: 'Base', sortable: true },
  { key: 'price_optimal', label: 'Optimal', sortable: true },
  { key: 'leg1_ow', label: 'Leg 1 OW', sortable: true,
    hint: 'Direct one-way fare for leg 1 on its date: base on top, optimal below' },
  { key: 'leg2_ow', label: 'Leg 2 OW', sortable: true,
    hint: 'Direct one-way fare for leg 2 on its date: base on top, optimal below' },
  { key: 'ow_total', label: 'OW+OW', sortable: true,
    hint: 'Two one-ways bought separately: base sum on top, optimal sum below' },
  { key: 'diff_base', label: 'Diff base', sortable: true,
    hint: 'OW+OW base − connection Base; positive = connection cheaper' },
  { key: 'diff_optimal', label: 'Diff opt', sortable: true,
    hint: 'OW+OW optimal − connection Optimal; positive = connection cheaper' },
  { key: 'leg1', label: 'Leg 1' },
  { key: 'leg2', label: 'Leg 2' },
  { key: 'days_to_departure', label: 'DTD', sortable: true },
];

export default function TransitPriceTable({ rows }) {
  const [sortKey, setSortKey] = useState('flight_date');
  const [asc, setAsc] = useState(true);
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  // Weekday chips act as filters: all on by default, click to toggle off/on.
  const [offDays, setOffDays] = useState(() => new Set());

  if (!rows || rows.length === 0) return null;

  // Same dynamic weekday highlighting as the direct-route table — connections
  // run on specific days only. Chips are computed from ALL rows so the set
  // stays stable while filtering.
  const flightWeekdays = [...new Set(rows.map((r) => r.weekday))].sort((a, b) => a - b);
  const wdIndex = new Map(flightWeekdays.map((w, i) => [w, i % 4]));

  function toggleDay(w) {
    setOffDays((prev) => {
      const next = new Set(prev);
      if (next.has(w)) next.delete(w);
      else next.add(w);
      return next;
    });
  }

  function sortBy(key) {
    if (key === sortKey) setAsc(!asc);
    else {
      setSortKey(key);
      setAsc(true);
    }
  }

  function resetFilters() {
    setDateFrom('');
    setDateTo('');
    setOffDays(new Set());
  }

  const hasFilters = dateFrom || dateTo || offDays.size > 0;

  // ISO dates compare correctly as strings, so the period filter is plain
  // string comparison against the <input type="date"> values.
  const filtered = rows.filter((r) => {
    if (offDays.has(r.weekday)) return false;
    if (dateFrom && r.flight_date < dateFrom) return false;
    if (dateTo && r.flight_date > dateTo) return false;
    return true;
  });

  const sorted = [...filtered].sort((a, b) => {
    const va = a[sortKey];
    const vb = b[sortKey];
    if (va == null) return 1;
    if (vb == null) return -1;
    const cmp = typeof va === 'string' ? va.localeCompare(vb) : va - vb;
    return asc ? cmp : -cmp;
  });

  return (
    <div className="table-wrap">
      <div className="table-filters">
        <span className="legend-label">Connection days:</span>
        {flightWeekdays.map((w) => (
          <span
            key={w}
            onClick={() => toggleDay(w)}
            title={offDays.has(w) ? 'Show this day' : 'Hide this day'}
            className={`legend-chip legend-wd-${wdIndex.get(w)} chip-toggle ${offDays.has(w) ? 'chip-off' : ''}`}
          >
            {DAYS[w]}
          </span>
        ))}
        <label className="filter-field">
          From
          <input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
        </label>
        <label className="filter-field">
          To
          <input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} />
        </label>
        {hasFilters && (
          <button className="btn btn-ghost btn-sm" onClick={resetFilters}>Reset</button>
        )}
        <span className="filter-count">{sorted.length} / {rows.length} dates</span>
      </div>
      <table className="price-table">
        <thead>
          <tr>
            {COLUMNS.map((c) => (
              <th
                key={c.key}
                onClick={c.sortable ? () => sortBy(c.key) : undefined}
                style={c.sortable ? { cursor: 'pointer' } : undefined}
                title={c.hint || (c.sortable ? 'Sort' : undefined)}
              >
                {c.label}
                {sortKey === c.key ? (asc ? ' ▲' : ' ▼') : ''}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sorted.map((row) => {
            const idx = wdIndex.get(row.weekday);
            const rowClass = idx != null ? `row-wd-${idx}` : '';
            return (
              <tr key={row.flight_date} className={rowClass}>
                <DateCell iso={row.flight_date} time={row.dep_time_leg1} />
                <td className="day-cell">{DAYS[row.weekday] || ''}</td>
                <DateCell iso={row.flight_date_leg2} time={row.dep_time_leg2} />
                <td>{row.via || '—'}</td>
                <td>{formatTransfer(row.transfer_minutes, row.transfer_str)}</td>
                <td>{formatPrice(row.price_base)}</td>
                <td>{formatPrice(row.price_optimal)}</td>
                <OwCell base={row.leg1_ow} opt={row.leg1_ow_opt} />
                <OwCell base={row.leg2_ow} opt={row.leg2_ow_opt} />
                <OwCell base={row.ow_total} opt={row.ow_total_opt} />
                <td>{formatMoney(row.diff_base)}</td>
                <td>{formatMoney(row.diff_optimal)}</td>
                <LegCell code={row.seg1_code} fareClass={row.seg1_fareclass} amount={row.seg1_amount} />
                <LegCell code={row.seg2_code} fareClass={row.seg2_fareclass} amount={row.seg2_amount} />
                <td>{row.days_to_departure}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {sorted.length === 0 && (
        <p className="legend">No itineraries match the current filters.</p>
      )}
    </div>
  );
}
