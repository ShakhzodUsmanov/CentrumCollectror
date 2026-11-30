import PriceLineChart from '../charts/PriceLineChart.jsx';
import { CHART, shortDateTime } from '../charts/chartTheme.js';

// How the cheapest fare each direction has moved over observation time
// (one point per collection). Populates as the 6h scheduler accumulates history.
export default function PriceTrendChart({ detail }) {
  const o = detail.origin;
  const d = detail.destination;
  const history = detail.history || [];

  const series = [
    { key: 'out_base_min', name: `${o}→${d} cheapest`, color: CHART.outBase },
    { key: 'in_base_min', name: `${d}→${o} cheapest`, color: CHART.inBase },
  ];

  return (
    <section className="card chart-card">
      <div className="card-header">
        <h3>Price trend over time</h3>
        <span className="card-subtitle">cheapest base fare per collection</span>
      </div>
      {history.length >= 2 ? (
        <div className="chart-container">
          <PriceLineChart
            data={history}
            xKey="collected_at"
            xFormat={shortDateTime}
            series={series}
            height={260}
          />
        </div>
      ) : (
        <div className="chart-empty">
          Only one snapshot so far — the trend line fills in as prices are collected
          (every 6h). Come back later to see how this route moves.
        </div>
      )}
    </section>
  );
}
