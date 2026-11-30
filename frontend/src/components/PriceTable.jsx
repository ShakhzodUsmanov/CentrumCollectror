const DAYS = ['', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

function formatPrice(v) {
  if (v == null) return <span className="cell-empty">—</span>;
  return <span className="cell-price">${Math.round(v)}</span>;
}

function formatDate(iso) {
  const d = new Date(iso + 'T00:00:00');
  return d.toLocaleDateString('en-GB', { day: '2-digit', month: '2-digit', year: 'numeric' });
}

function hasFlight(row) {
  return row.price_outbound != null || row.price_inbound != null;
}

export default function PriceTable({ rows, origin, destination }) {
  if (!rows || rows.length === 0) return null;

  // Highlight whichever weekdays THIS route actually flies (computed from the
  // data), not a fixed Monday/Thursday — different routes fly different days.
  const flightWeekdays = [...new Set(rows.filter(hasFlight).map((r) => r.weekday))].sort(
    (a, b) => a - b
  );
  const wdIndex = new Map(flightWeekdays.map((w, i) => [w, i % 4]));

  return (
    <div className="table-wrap">
      <table className="price-table">
        <thead>
          <tr>
            <th>Date</th>
            <th>Day</th>
            <th>{origin}→{destination} (Base)</th>
            <th>{destination}→{origin} (Base)</th>
            <th>{origin}→{destination} (Optimal)</th>
            <th>{destination}→{origin} (Optimal)</th>
            <th>Days to departure</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const idx = wdIndex.get(row.weekday);
            const rowClass = idx != null ? `row-wd-${idx}` : '';
            return (
              <tr key={row.date} className={rowClass}>
                <td>{formatDate(row.date)}</td>
                <td className="day-cell">{DAYS[row.weekday] || ''}</td>
                <td>{formatPrice(row.price_outbound)}</td>
                <td>{formatPrice(row.price_inbound)}</td>
                <td>{formatPrice(row.price_outbound_optimal)}</td>
                <td>{formatPrice(row.price_inbound_optimal)}</td>
                <td>{row.days_to_departure}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {flightWeekdays.length > 0 && (
        <p className="legend">
          <span className="legend-label">Flight days:</span>
          {flightWeekdays.map((w) => (
            <span key={w} className={`legend-chip legend-wd-${wdIndex.get(w)}`}>
              {DAYS[w]}
            </span>
          ))}
        </p>
      )}
    </div>
  );
}
