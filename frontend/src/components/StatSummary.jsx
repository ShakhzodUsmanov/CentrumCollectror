import { usd0, shortDate } from '../charts/chartTheme.js';

function StatBlock({ title, s }) {
  if (!s || s.count === 0) {
    return (
      <div className="stat-block">
        <div className="stat-block-title">{title}</div>
        <div className="stat-block-empty">no data</div>
      </div>
    );
  }
  return (
    <div className="stat-block">
      <div className="stat-block-title">{title}</div>
      <div className="stat-grid">
        <div><span className="stat-k">min</span><span className="stat-v">{usd0(s.min)}</span></div>
        <div><span className="stat-k">avg</span><span className="stat-v">{usd0(s.avg)}</span></div>
        <div><span className="stat-k">median</span><span className="stat-v">{usd0(s.median)}</span></div>
        <div><span className="stat-k">max</span><span className="stat-v">{usd0(s.max)}</span></div>
      </div>
      <div className="stat-count">{s.count} priced dates</div>
    </div>
  );
}

export default function StatSummary({ detail }) {
  const o = detail.origin;
  const d = detail.destination;
  const s = detail.summary;
  return (
    <section className="card">
      <div className="card-header card-header-inline">
        <div>
          <h3>{o} ↔ {d} — {detail.city_origin} ↔ {detail.city_destination}</h3>
          <span className="card-subtitle">
            cheapest {usd0(s.cheapest_price)}{s.cheapest_date ? ` on ${shortDate(s.cheapest_date)}` : ''}
          </span>
        </div>
      </div>
      <div className="stat-blocks">
        <StatBlock title={`${o}→${d} base`} s={s.out_base} />
        <StatBlock title={`${d}→${o} base`} s={s.in_base} />
        <StatBlock title={`${o}→${d} optimal`} s={s.out_opt} />
        <StatBlock title={`${d}→${o} optimal`} s={s.in_opt} />
      </div>
    </section>
  );
}
