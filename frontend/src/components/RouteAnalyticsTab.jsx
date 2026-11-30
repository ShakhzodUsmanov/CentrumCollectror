import { useEffect, useRef, useState } from 'react';
import { getStoredRoutes, getRouteStats, storedExportUrl } from '../api.js';
import AirportInput from './AirportInput.jsx';
import StatSummary from './StatSummary.jsx';
import DepartureCurveChart from './DepartureCurveChart.jsx';
import PriceTrendChart from './PriceTrendChart.jsx';
import WeekdayBarChart from './WeekdayBarChart.jsx';
import PriceTable from './PriceTable.jsx';

export default function RouteAnalyticsTab({ selectedRoute, onRouteChange }) {
  const [routes, setRoutes] = useState([]);
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [detail, setDetail] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [showTable, setShowTable] = useState(true);
  const loadedKey = useRef(null);

  useEffect(() => {
    getStoredRoutes().then((res) => setRoutes(res.routes || [])).catch(() => {});
  }, []);

  async function load(o, d) {
    o = o.trim().toUpperCase();
    d = d.trim().toUpperCase();
    if (o.length !== 3 || d.length !== 3) {
      setError('Enter two 3-letter airport codes');
      return;
    }
    loadedKey.current = `${o}-${d}`;
    setLoading(true);
    setError('');
    try {
      const res = await getRouteStats(o, d);
      setDetail(res);
      setFrom(res.origin);
      setTo(res.destination);
    } catch (e) {
      setError(e.message);
      setDetail(null);
    } finally {
      setLoading(false);
    }
  }

  // React to a route chosen elsewhere (dashboard row/mover click).
  useEffect(() => {
    if (selectedRoute && `${selectedRoute.origin}-${selectedRoute.destination}` !== loadedKey.current) {
      setFrom(selectedRoute.origin);
      setTo(selectedRoute.destination);
      load(selectedRoute.origin, selectedRoute.destination);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedRoute]);

  // Default to the first stored route when arriving with nothing selected.
  useEffect(() => {
    if (!selectedRoute && !loadedKey.current && routes.length) {
      load(routes[0].origin, routes[0].destination);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [routes]);

  const collectedCodes = [...new Set(routes.flatMap((r) => [r.origin, r.destination]))];

  function handleShow() {
    load(from, to);
    if (onRouteChange) onRouteChange({ origin: from.trim().toUpperCase(), destination: to.trim().toUpperCase() });
  }

  function handlePick(e) {
    const [o, d] = e.target.value.split('-');
    setFrom(o);
    setTo(d);
    load(o, d);
    if (onRouteChange) onRouteChange({ origin: o, destination: d });
  }

  return (
    <div className="analytics">
      <section className="card">
        <div className="card-header">
          <h2>🧭 Route analytics</h2>
          <span className="card-subtitle">pick a direction to see its graphs and statistics</span>
        </div>
        <div className="form-row form-row-wrap">
          {routes.length > 0 && (
            <div className="field">
              <label>Saved routes</label>
              <select value={detail ? `${detail.origin}-${detail.destination}` : ''} onChange={handlePick}>
                <option value="" disabled>Choose a route…</option>
                {routes.map((r) => (
                  <option key={`${r.origin}-${r.destination}`} value={`${r.origin}-${r.destination}`}>
                    {r.origin} → {r.destination}
                  </option>
                ))}
              </select>
            </div>
          )}
          <AirportInput id="an-from" label="From" value={from} onChange={setFrom} placeholder="e.g. KUF" filterCodes={collectedCodes} />
          <AirportInput id="an-to" label="To" value={to} onChange={setTo} placeholder="e.g. TAS" filterCodes={collectedCodes} />
          <button className="btn btn-primary" onClick={handleShow} disabled={loading}>
            {loading ? 'Loading…' : 'Show analytics'}
          </button>
        </div>
        {error && <p className="error-text">{error}</p>}
      </section>

      {detail && (
        <>
          <StatSummary detail={detail} />
          <DepartureCurveChart detail={detail} />
          <div className="chart-two-col">
            <PriceTrendChart detail={detail} />
            <WeekdayBarChart detail={detail} />
          </div>

          <section className="card">
            <div className="card-header card-header-inline">
              <h3>Full price table</h3>
              <div className="row-actions">
                <button className="btn btn-ghost btn-sm" onClick={() => setShowTable((v) => !v)}>
                  {showTable ? 'Hide table' : 'Show table'}
                </button>
                <button
                  className="btn btn-success btn-sm"
                  onClick={() => { window.location.href = storedExportUrl(detail.origin, detail.destination); }}
                >
                  ⬇ Excel
                </button>
              </div>
            </div>
            {showTable && (
              <PriceTable rows={detail.departure_curve.map(mapRow)} origin={detail.origin} destination={detail.destination} />
            )}
          </section>
        </>
      )}
    </div>
  );
}

// The stats detail's departure_curve uses short keys; PriceTable expects the
// stored-row shape, so remap.
function mapRow(r) {
  return {
    date: r.date,
    weekday: r.weekday,
    price_outbound: r.out_base,
    price_inbound: r.in_base,
    price_outbound_optimal: r.out_opt,
    price_inbound_optimal: r.in_opt,
    days_to_departure: r.days_to_departure,
  };
}
