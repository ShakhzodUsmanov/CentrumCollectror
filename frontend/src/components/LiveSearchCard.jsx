import { useEffect, useMemo, useRef, useState } from 'react';
import { startSearch, subscribeProgress, getResults, liveExportUrl, getAirports } from '../api.js';
import { buildLiveDetail } from '../utils/routeStats.js';
import PriceTable from './PriceTable.jsx';
import AirportInput from './AirportInput.jsx';
import StatSummary from './StatSummary.jsx';
import DepartureCurveChart from './DepartureCurveChart.jsx';
import WeekdayBarChart from './WeekdayBarChart.jsx';

function defaultDate(daysFromNow) {
  const d = new Date();
  d.setDate(d.getDate() + daysFromNow);
  return d.toISOString().slice(0, 10);
}

export default function LiveSearchCard() {
  const [origin, setOrigin] = useState('TAS');
  const [destination, setDestination] = useState('KUF');
  const [dateFrom, setDateFrom] = useState(defaultDate(7));
  const [dateTo, setDateTo] = useState(defaultDate(60));

  const [running, setRunning] = useState(false);
  const [progressPct, setProgressPct] = useState(0);
  const [progressLabel, setProgressLabel] = useState('');
  const [log, setLog] = useState([]);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');

  const unsubscribeRef = useRef(null);
  const jobIdRef = useRef(null);

  const [cityByCode, setCityByCode] = useState({});
  useEffect(() => {
    getAirports()
      .then((list) => setCityByCode(Object.fromEntries(list.map((a) => [a.code, a.city]))))
      .catch(() => {});
  }, []);

  const detail = useMemo(() => {
    if (!result || !result.rows.length) return null;
    return buildLiveDetail({
      rows: result.rows,
      origin: result.origin,
      destination: result.destination,
      cityOrigin: cityByCode[result.origin],
      cityDestination: cityByCode[result.destination],
    });
  }, [result, cityByCode]);

  function appendLog(line) {
    setLog((prev) => [...prev, line]);
  }

  async function handleSearch() {
    const o = origin.trim().toUpperCase();
    const d = destination.trim().toUpperCase();
    if (!o || !d || !dateFrom || !dateTo) {
      setError('Please fill in all fields');
      return;
    }
    if (o.length !== 3 || d.length !== 3) {
      setError('Airport codes are 3 letters (e.g. TAS, KUF)');
      return;
    }

    setError('');
    setResult(null);
    setLog([]);
    setProgressPct(0);
    setProgressLabel('Starting the scraper...');
    setRunning(true);

    if (unsubscribeRef.current) unsubscribeRef.current();

    try {
      const { job_id } = await startSearch({ origin: o, destination: d, date_from: dateFrom, date_to: dateTo });
      jobIdRef.current = job_id;

      unsubscribeRef.current = subscribeProgress(
        job_id,
        async (evt) => {
          if (evt.status === 'expanding') {
            const msg = `${evt.direction} | fetching fares: ${evt.date} (${evt.day}/${evt.total_days})`;
            appendLog('  ↳ ' + msg);
            if (evt.total_days > 0) {
              setProgressPct(Math.min(95, Math.round((evt.day / (evt.total_days * 2)) * 95)));
            }
            setProgressLabel(msg);
          } else if (evt.status === 'start') {
            appendLog('▶ ' + evt.message);
          } else if (evt.status === 'done') {
            appendLog(`✓ Done! ${evt.rows} rows`);
            setProgressPct(100);
            setProgressLabel('Loading results...');
            if (unsubscribeRef.current) unsubscribeRef.current();
            try {
              const res = await getResults(job_id);
              setResult({ rows: res.rows, origin: o, destination: d });
              setProgressLabel(`Found ${res.rows.length} dates`);
            } catch (e) {
              setError(e.message);
            }
            setRunning(false);
          } else if (evt.status === 'error') {
            appendLog('✗ Error: ' + evt.message);
            setError(evt.message);
            if (unsubscribeRef.current) unsubscribeRef.current();
            setRunning(false);
          }
        },
        () => {
          appendLog('✗ Connection lost');
          setRunning(false);
        }
      );
    } catch (e) {
      setError(e.message);
      setRunning(false);
    }
  }

  function handleExport() {
    if (jobIdRef.current) {
      window.location.href = liveExportUrl(jobIdRef.current);
    }
  }

  return (
    <div className="live-search">
      <section className="card">
        <div className="card-header">
          <h2>🔎 Live Search</h2>
          <span className="card-subtitle">scrapes the site live, any dates — takes a while</span>
        </div>

        <div className="form-row form-row-wrap">
          <AirportInput id="origin-input" label="From" value={origin} onChange={setOrigin} placeholder="e.g. TAS" />
          <AirportInput id="destination-input" label="To" value={destination} onChange={setDestination} placeholder="e.g. KUF" />
          <div className="field">
            <label>From date</label>
            <input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
          </div>
          <div className="field">
            <label>To date</label>
            <input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} />
          </div>
          <button className="btn btn-primary" onClick={handleSearch} disabled={running}>
            {running && <span className="spinner" />}
            Search prices
          </button>
        </div>

        {error && <p className="error-text">{error}</p>}

        {(running || log.length > 0) && (
          <div className="progress-area">
            <div className="progress-head">
              <small>{progressLabel || 'Collecting data...'}</small>
              <small>{progressPct}%</small>
            </div>
            <div className="progress-bar-track">
              <div className="progress-bar-fill" style={{ width: `${progressPct}%` }} />
            </div>
            <div className="log-box">
              {log.map((line, i) => (
                <div key={i}>{line}</div>
              ))}
            </div>
          </div>
        )}
      </section>

      {detail && (
        <>
          <StatSummary detail={detail} />
          <DepartureCurveChart detail={detail} subtitle="both directions across your searched dates" />
          <WeekdayBarChart detail={detail} />

          <section className="card">
            <div className="card-header card-header-inline">
              <h3>Results: {result.origin} ↔ {result.destination}</h3>
              <button className="btn btn-success btn-sm" onClick={handleExport}>
                ⬇ Download Excel
              </button>
            </div>
            <PriceTable rows={result.rows} origin={result.origin} destination={result.destination} />
          </section>
        </>
      )}
    </div>
  );
}
