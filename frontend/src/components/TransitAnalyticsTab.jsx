import { useEffect, useRef, useState } from 'react';
import { getTransitRoutes, getTransitRouteStats, transitExportUrl } from '../api.js';
import { CHART, usd0, shortDate, shortDateWeekday, shortDateTime } from '../charts/chartTheme.js';
import PriceLineChart from '../charts/PriceLineChart.jsx';
import AirportInput from './AirportInput.jsx';
import KpiCard from './KpiCard.jsx';
import TransitPriceTable from './TransitPriceTable.jsx';
import { formatTransfer } from '../utils/transit.js';

// Per-route analytics for connecting (transit) routes — the transit twin of
// RouteAnalyticsTab: saved-routes dropdown + From/To airport inputs with
// autocomplete. Transit routes are DIRECTIONAL, so From suggests collected
// origins and To suggests collected destinations (no order swap on lookup).
export default function TransitAnalyticsTab({ selectedRoute, onRouteChange }) {
  const [routes, setRoutes] = useState([]);
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [detail, setDetail] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [showTable, setShowTable] = useState(true);
  const loadedKey = useRef(null);

  useEffect(() => {
    getTransitRoutes().then((res) => setRoutes(res.routes || [])).catch(() => {});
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
      const res = await getTransitRouteStats(o, d);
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

  // React to a route chosen elsewhere (Connecting overview row click).
  useEffect(() => {
    if (selectedRoute && `${selectedRoute.origin}-${selectedRoute.destination}` !== loadedKey.current) {
      setFrom(selectedRoute.origin);
      setTo(selectedRoute.destination);
      load(selectedRoute.origin, selectedRoute.destination);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedRoute]);

  // Default to the first collected route when arriving with nothing selected.
  useEffect(() => {
    if (!selectedRoute && !loadedKey.current && routes.length) {
      load(routes[0].origin, routes[0].destination);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [routes]);

  // Directional route set → suggest only real origins in From and real
  // destinations in To.
  const originCodes = [...new Set(routes.map((r) => r.origin))];
  const destinationCodes = [...new Set(routes.map((r) => r.destination))];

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

  const s = detail?.summary;

  return (
    <div className="analytics">
      <section className="card">
        <div className="card-header">
          <h2>📈 Transit analytics</h2>
          <span className="card-subtitle">pick a connecting route to see its graphs and itineraries</span>
        </div>
        <div className="form-row form-row-wrap">
          {routes.length > 0 && (
            <div className="field">
              <label>Connecting routes</label>
              <select value={detail ? `${detail.origin}-${detail.destination}` : ''} onChange={handlePick}>
                <option value="" disabled>Choose a route…</option>
                {routes.map((r) => (
                  <option key={`${r.origin}-${r.destination}`} value={`${r.origin}-${r.destination}`}>
                    {r.origin} → {r.destination}{r.via ? ` (via ${r.via})` : ''}
                  </option>
                ))}
              </select>
            </div>
          )}
          <AirportInput id="tr-from" label="From" value={from} onChange={setFrom} placeholder="e.g. DYU" filterCodes={originCodes} />
          <AirportInput id="tr-to" label="To" value={to} onChange={setTo} placeholder="e.g. SVO" filterCodes={destinationCodes} />
          <button className="btn btn-primary" onClick={handleShow} disabled={loading}>
            {loading ? 'Loading…' : 'Show analytics'}
          </button>
        </div>
        {error && <p className="error-text">{error}</p>}
        {!routes.length && !detail && !loading && (
          <p className="meta-line">
            No connecting-route data collected yet. Routes are defined in transit_routes.json
            and collected together with the regular batch (or admin “Run now”).
          </p>
        )}
      </section>

      {detail && (
        <>
          <section className="card">
            <div className="card-header card-header-inline">
              <div>
                <h2>{detail.origin} → {detail.via || '·'} → {detail.destination}</h2>
                <span className="card-subtitle">
                  {detail.city_origin} – {detail.city_destination} via {detail.city_via || '?'}
                  {detail.collected_at ? ` · collected ${shortDateTime(detail.collected_at)}` : ''}
                </span>
              </div>
              <button
                className="btn btn-success btn-sm"
                onClick={() => { window.location.href = transitExportUrl(detail.origin, detail.destination); }}
              >
                ⬇ Excel
              </button>
            </div>
            <div className="kpi-row">
              <KpiCard
                label="Base fare"
                value={usd0(s.base.min)}
                sub={s.base.avg != null ? `avg ${usd0(s.base.avg)} · ${s.base.count} dates` : ''}
                accent="var(--success)"
              />
              <KpiCard
                label="Optimal fare"
                value={usd0(s.optimal.min)}
                sub={s.optimal.avg != null ? `avg ${usd0(s.optimal.avg)}` : ''}
              />
              <KpiCard
                label="Transfer at hub"
                value={formatTransfer(s.transfer_minutes.min)}
                sub={s.transfer_minutes.max != null ? `up to ${formatTransfer(s.transfer_minutes.max)}` : ''}
              />
              <KpiCard
                label="Cheapest date"
                value={s.cheapest_date ? shortDate(s.cheapest_date) : '—'}
                sub={s.cheapest_price != null ? `${usd0(s.cheapest_price)} base` : ''}
              />
            </div>
          </section>

          <section className="card chart-card">
            <div className="card-header">
              <h3>Price by departure date</h3>
              <span className="card-subtitle">whole itinerary, one direction</span>
            </div>
            <div className="chart-container">
              <PriceLineChart
                data={detail.departure_curve}
                xKey="date"
                xFormat={shortDate}
                tooltipXFormat={shortDateWeekday}
                series={[
                  { key: 'base', name: 'Base', color: CHART.outBase },
                  { key: 'optimal', name: 'Optimal', color: CHART.outOpt, dashed: true },
                ]}
                height={300}
              />
            </div>
          </section>

          <section className="card">
            <div className="card-header card-header-inline">
              <h3>Itineraries by date</h3>
              <div className="row-actions">
                <button className="btn btn-ghost btn-sm" onClick={() => setShowTable((v) => !v)}>
                  {showTable ? 'Hide table' : 'Show table'}
                </button>
              </div>
            </div>
            {/* key: remount on route switch so filters/sort don't leak between routes */}
            {showTable && (
              <TransitPriceTable key={`${detail.origin}-${detail.destination}`} rows={detail.rows} />
            )}
          </section>
        </>
      )}
    </div>
  );
}
