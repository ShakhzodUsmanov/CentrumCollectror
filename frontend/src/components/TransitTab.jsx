import { useEffect, useState } from 'react';
import { getTransitOverview } from '../api.js';
import { usd0, shortDateTime } from '../charts/chartTheme.js';
import KpiCard from './KpiCard.jsx';
import MoversPanel from './MoversPanel.jsx';
import TransitOverviewTable from './TransitOverviewTable.jsx';

// Connecting (transit) routes overview: origin → hub → destination, one
// direction each. Clicking a route opens it in the Transit Analytics tab
// (via onSelectRoute), mirroring how the Dashboard hands off to Route Analytics.
export default function TransitTab({ onSelectRoute }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    getTransitOverview()
      .then(setData)
      .catch((e) => setError(e.message));
  }, []);

  if (error) return <div className="card"><p className="error-text">Could not load connecting routes: {error}</p></div>;
  if (!data) return <div className="card"><p className="meta-line">Loading connecting routes…</p></div>;

  const t = data.totals;
  const routeRef = (r) => (r ? `${r.origin}→${r.destination}` : '—');
  // History exists once any route has more than a single snapshot point.
  const hasHistory = data.routes.some((r) => (r.sparkline || []).length >= 2);

  if (!data.routes.length) {
    return (
      <div className="card">
        <div className="card-header"><h2>🔀 Connecting routes</h2></div>
        <p className="meta-line">
          No connecting-route data collected yet. Routes are defined in transit_routes.json
          and collected together with the regular 6-hour batch (or admin “Run now”).
        </p>
      </div>
    );
  }

  return (
    <div className="dashboard">
      <div className="kpi-row">
        <KpiCard label="Connecting routes" value={t.routes} sub={`${t.routes_with_flights} with connections on sale`} />
        <KpiCard
          label="Cheapest itinerary"
          value={t.cheapest ? usd0(t.cheapest.price) : '—'}
          sub={t.cheapest ? `${routeRef(t.cheapest)} · ${t.cheapest.city_destination}` : ''}
          accent="var(--success)"
        />
        <KpiCard
          label="Most expensive"
          value={t.most_expensive ? usd0(t.most_expensive.price) : '—'}
          sub={t.most_expensive ? routeRef(t.most_expensive) : ''}
        />
        <KpiCard label="Average fare" value={usd0(t.avg_rep_price)} sub="cheapest itinerary per route, averaged" />
        <KpiCard label="Last collected" value={t.last_collection ? shortDateTime(t.last_collection) : '—'} sub="auto-updates every 6h" />
      </div>

      <MoversPanel up={data.movers_up} down={data.movers_down} hasHistory={hasHistory} onSelect={onSelectRoute} />

      <TransitOverviewTable routes={data.routes} onSelect={onSelectRoute} />
    </div>
  );
}
