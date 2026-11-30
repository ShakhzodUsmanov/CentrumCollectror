import { useEffect, useState } from 'react';
import { getStatsOverview } from '../api.js';
import { usd0, shortDateTime } from '../charts/chartTheme.js';
import KpiCard from './KpiCard.jsx';
import MoversPanel from './MoversPanel.jsx';
import RoutesOverviewTable from './RoutesOverviewTable.jsx';

export default function DashboardTab({ onSelectRoute }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    getStatsOverview()
      .then(setData)
      .catch((e) => setError(e.message));
  }, []);

  if (error) return <div className="card"><p className="error-text">Could not load statistics: {error}</p></div>;
  if (!data) return <div className="card"><p className="meta-line">Loading statistics…</p></div>;

  const t = data.totals;
  const routeRef = (r) => (r ? `${r.origin}→${r.destination}` : '—');
  // History exists once any route has more than a single snapshot point.
  const hasHistory = data.routes.some((r) => (r.sparkline || []).length >= 2);

  return (
    <div className="dashboard">
      <div className="kpi-row">
        <KpiCard label="Directions tracked" value={t.routes} sub={`${t.routes_with_flights} with active flights`} />
        <KpiCard
          label="Cheapest right now"
          value={t.cheapest ? usd0(t.cheapest.price) : '—'}
          sub={t.cheapest ? `${routeRef(t.cheapest)} · ${t.cheapest.city_destination}` : ''}
          accent="var(--success)"
        />
        <KpiCard
          label="Most expensive"
          value={t.most_expensive ? usd0(t.most_expensive.price) : '—'}
          sub={t.most_expensive ? routeRef(t.most_expensive) : ''}
        />
        <KpiCard label="Average fare" value={usd0(t.avg_rep_price)} sub="cheapest fare per route, averaged" />
        <KpiCard label="Last collected" value={t.last_collection ? shortDateTime(t.last_collection) : '—'} sub="auto-updates every 6h" />
      </div>

      <MoversPanel up={data.movers_up} down={data.movers_down} hasHistory={hasHistory} onSelect={onSelectRoute} />

      <RoutesOverviewTable routes={data.routes} onSelect={onSelectRoute} />
    </div>
  );
}
