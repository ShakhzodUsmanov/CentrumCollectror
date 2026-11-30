import { useEffect, useMemo, useState } from 'react';
import {
  getRussiaRuns, getRussiaDashboard, getRussiaRoute, getRussiaHistory,
} from '../api.js';
import { RUSSIA_COMP_COLORS, shortDateTime, usdSigned } from '../charts/chartTheme.js';
import KpiCard from './KpiCard.jsx';
import RussiaRoutesTable from './RussiaRoutesTable.jsx';
import RussiaMatrixTable from './RussiaMatrixTable.jsx';
import RussiaDepartureChart from '../charts/RussiaDepartureChart.jsx';
import RussiaHistoryChart from '../charts/RussiaHistoryChart.jsx';

// Russian routes: Centrum Air vs Aviasales competitors, served by the local
// price_monitor app through the backend proxy (/api/russia/*). Two views in
// one tab: overview (KPIs + routes table) ⇄ route detail (comparison matrix
// + price history), switched by local state.
export default function RussiaTab() {
  const [runs, setRuns] = useState(null);      // null until /runs answers
  const [runId, setRunId] = useState(null);
  const [dash, setDash] = useState(null);
  const [view, setView] = useState('overview'); // 'overview' | 'TAS-MOW' | …
  const [detail, setDetail] = useState(null);
  const [history, setHistory] = useState(null);
  const [departure, setDeparture] = useState('');
  // 'min' = cheapest tariff regardless of baggage (default — matches how the
  // route table has always read); 'baggage' = tariffs that include checked
  // baggage only. Compared separately end to end: dashboard, matrix and
  // history all refetch under the selected fare.
  const [fare, setFare] = useState('min');
  const [error, setError] = useState(null);        // runs/dashboard failure
  const [detailError, setDetailError] = useState('');
  const [reload, setReload] = useState(0);         // Retry bumps this

  // Runs list first: it drives the run selector and the default run id.
  useEffect(() => {
    setError(null);
    setRuns(null);
    setDash(null);
    getRussiaRuns()
      .then((res) => {
        setRuns(res.runs || []);
        setRunId(res.latest);
      })
      .catch(setError);
  }, [reload]);

  // Dashboard follows the selected run and fare tier (null id → latest run).
  useEffect(() => {
    if (runs === null) return;
    setDash(null);
    getRussiaDashboard(runId || undefined, fare)
      .then(setDash)
      .catch(setError);
  }, [runs, runId, fare, reload]);

  // Route detail (matrix) — refetched when the route, run or fare changes.
  useEffect(() => {
    if (view === 'overview') return;
    setDetail(null);
    setDetailError('');
    getRussiaRoute(view, runId || undefined, fare)
      .then(setDetail)
      .catch((e) => (e.offline ? setError(e) : setDetailError(e.message)));
  }, [view, runId, fare, reload]);

  // History chart — independent of the run (it spans all collection days),
  // but still follows the fare tier.
  useEffect(() => {
    if (view === 'overview') return;
    setHistory(null);
    getRussiaHistory(view, departure || undefined, fare)
      .then(setHistory)
      .catch((e) => (e.offline ? setError(e) : setDetailError(e.message)));
  }, [view, departure, fare, reload]);

  function openRoute(route) {
    setDeparture('');
    setDetailError('');
    setView(route);
  }

  // One airline = one color on every chart of this route view. Slots are
  // handed out in a fixed order: the run's competitors first (matrix order),
  // then airlines that only appear in the history series.
  const colorFor = useMemo(() => {
    const codes = [];
    for (const c of detail?.competitors || []) codes.push(c.code);
    for (const s of history?.series || []) {
      if (!s.is_centrum && !codes.includes(s.code)) codes.push(s.code);
    }
    return Object.fromEntries(
      codes.map((code, i) => [code, RUSSIA_COMP_COLORS[i]]).filter(([, c]) => c),
    );
  }, [detail, history]);

  if (error) {
    return (
      <div className="card rus-offline">
        <h2>{error.offline ? '📡 Price monitor is offline' : '⚠️ Something went wrong'}</h2>
        <p>
          {error.offline
            ? 'The Russian-routes price monitor is not running on this machine. Start it (price_monitor\\run_web.bat) and retry.'
            : error.message}
        </p>
        <button className="btn btn-primary" onClick={() => setReload((v) => v + 1)}>
          Retry
        </button>
      </div>
    );
  }

  if (runs === null || (dash === null && view === 'overview')) {
    return <div className="card"><p className="meta-line">Loading Russia analytics…</p></div>;
  }

  if (runs.length === 0 || (dash && dash.run_id === null)) {
    return (
      <div className="card rus-offline">
        <h2>🗓️ No collection runs yet</h2>
        <p>Data appears after the scheduled collection at 14:45 / 20:45.</p>
        <button className="btn btn-primary" onClick={() => setReload((v) => v + 1)}>
          Refresh
        </button>
      </div>
    );
  }

  const selectedRun = dash?.run ||
    runs.find((r) => r.id === runId) ||
    null;

  // Baggage prices only exist in runs collected after 17 Jul 2026 — an older
  // run in baggage mode comes back structurally valid but entirely empty,
  // which reads as a bug unless called out explicitly.
  const dashBaggageEmpty = fare === 'baggage' && dash && dash.totals.routes_with_data === 0;
  const detailBaggageEmpty = fare === 'baggage' && detail
    && detail.competitors.length === 0 && !detail.rows.some((r) => r.centrum);

  return (
    <div className="analytics">
      <section className="card">
        <div className="card-header card-header-inline">
          <div>
            <h2>🇷🇺 Russia — Centrum vs market</h2>
            <span className="card-subtitle">
              direct flights on Aviasales · next 14 departure dates · collected twice a day
            </span>
          </div>
          <div className="seg-toggle" title="Baggage fares only exist in collections run after 17 Jul 2026">
            {[['min', 'Without baggage'], ['baggage', 'With baggage']].map(([v, label]) => (
              <button
                key={v}
                className={`seg-btn ${fare === v ? 'active' : ''}`}
                onClick={() => setFare(v)}
              >
                {label}
              </button>
            ))}
          </div>
        </div>
        <div className="form-row form-row-wrap">
          <div className="field">
            <label>Collection run</label>
            <select
              value={runId ?? ''}
              onChange={(e) => setRunId(Number(e.target.value))}
            >
              {runs.map((r) => (
                <option key={r.id} value={r.id}>
                  #{r.id} — {r.started_at ? shortDateTime(r.started_at) : '…'} — {r.status}
                  {r.source === 'mock' ? ' · test data' : ''}
                </option>
              ))}
            </select>
          </div>
          {view !== 'overview' && (
            <>
              <div className="field">
                <label>Route</label>
                <select value={view} onChange={(e) => openRoute(e.target.value)}>
                  {(dash?.routes || []).map((r) => (
                    <option key={r.route} value={r.route}>
                      {r.route.replace('-', ' → ')}
                    </option>
                  ))}
                </select>
              </div>
              <button className="btn btn-ghost" onClick={() => setView('overview')}>
                ← All routes
              </button>
            </>
          )}
        </div>
        {selectedRun && selectedRun.requests_failed > 0 && (
          <p className="meta-line">
            ⚠ {selectedRun.requests_failed} of {selectedRun.requests_total} requests
            failed in this run — some prices may be missing.
          </p>
        )}
      </section>

      {view === 'overview' && dash && dashBaggageEmpty ? (
        <div className="card rus-offline">
          <h2>🧳 No baggage fares in this run</h2>
          <p>
            Baggage-inclusive prices only exist in collections run after 17 Jul
            2026. Pick a more recent run above, or switch back to{' '}
            <strong>Without baggage</strong>.
          </p>
        </div>
      ) : view === 'overview' && dash && (
        <>
          <div className="kpi-row">
            <KpiCard
              label="Routes tracked"
              value={dash.totals.routes}
              sub={`${dash.totals.routes_with_data} with comparable data`}
            />
            <KpiCard
              label="Pricier than market"
              value={dash.totals.centrum_more_expensive}
              sub="routes where Centrum loses on most days"
              accent={dash.totals.centrum_more_expensive > 0 ? 'var(--danger)' : undefined}
            />
            <KpiCard
              label="Cheapest or equal"
              value={dash.totals.centrum_cheapest_or_equal}
              sub="routes where Centrum holds the market"
              accent={dash.totals.centrum_cheapest_or_equal > 0 ? 'var(--success)' : undefined}
            />
            <KpiCard
              label="Avg diff vs market"
              value={usdSigned(dash.totals.avg_diff)}
              sub="Centrum minus market minimum"
              accent={dash.totals.avg_diff > 0 ? 'var(--danger)' : 'var(--success)'}
            />
            <KpiCard
              label="Schedule gaps"
              value={dash.totals.total_gaps}
              sub={fare === 'baggage' ? 'dates with no Centrum baggage fare' : 'dates with no Centrum flight'}
            />
          </div>
          <RussiaRoutesTable routes={dash.routes} onSelect={openRoute} />
        </>
      )}

      {view !== 'overview' && (
        <>
          {detailError && (
            <div className="card"><p className="error-text">{detailError}</p></div>
          )}
          {!detailError && detail === null && (
            <div className="card"><p className="meta-line">Loading {view}…</p></div>
          )}
          {detail && detailBaggageEmpty && (
            <div className="card rus-offline">
              <h2>🧳 No baggage fares in this run</h2>
              <p>
                Baggage-inclusive prices only exist in collections run after 17
                Jul 2026. Pick a more recent run above, or switch back to{' '}
                <strong>Without baggage</strong>.
              </p>
            </div>
          )}
          {detail && !detailBaggageEmpty && detail.rows.length > 0 && (
            <section className="card chart-card">
              <div className="card-header">
                <h3>📈 Prices across departure dates</h3>
                <span className="card-subtitle">
                  Centrum vs competitors in this run · a competitor with only
                  ±1-day flights contributes its cheaper one
                </span>
              </div>
              <div className="chart-container">
                <RussiaDepartureChart detail={detail} colorFor={colorFor} />
              </div>
            </section>
          )}
          {detail && !detailBaggageEmpty && <RussiaMatrixTable detail={detail} />}

          <section className="card">
            <div className="card-header card-header-inline">
              <h3>📉 Price history by collection day</h3>
              <div className="row-actions">
                <div className="field">
                  <label>Departure date</label>
                  <select value={departure} onChange={(e) => setDeparture(e.target.value)}>
                    <option value="">All departures (overall min)</option>
                    {(history?.departures || []).map((d) => (
                      <option key={d} value={d}>{d}</option>
                    ))}
                  </select>
                </div>
              </div>
            </div>
            {history === null && <p className="meta-line">Loading history…</p>}
            {history && history.search_dates.length < 2 && (
              <div className="chart-empty">
                {history.search_dates.length === 0
                  ? 'No history for this route yet — it builds up as collections run.'
                  : 'Only one collection day so far — the history chart fills in as prices are collected (twice a day). Come back tomorrow.'}
              </div>
            )}
            {history && history.search_dates.length >= 2 && (
              <div className="chart-container">
                <RussiaHistoryChart
                  searchDates={history.search_dates}
                  series={history.series}
                  colorFor={colorFor}
                />
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
