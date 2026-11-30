import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer,
} from 'recharts';
import { CHART, usd0, tooltipStyle } from '../charts/chartTheme.js';

// Average base fare by day of week — surfaces which weekdays are cheap to fly.
export default function WeekdayBarChart({ detail }) {
  const o = detail.origin;
  const d = detail.destination;
  const data = (detail.weekday_breakdown || []).filter((w) => w.count > 0);

  if (data.length === 0) {
    return (
      <section className="card chart-card">
        <div className="card-header"><h3>Average fare by weekday</h3></div>
        <div className="chart-empty">No flights to break down by weekday.</div>
      </section>
    );
  }

  return (
    <section className="card chart-card">
      <div className="card-header">
        <h3>Average fare by weekday</h3>
        <span className="card-subtitle">mean base fare on days with flights</span>
      </div>
      <div className="chart-container">
        <ResponsiveContainer width="100%" height={260}>
          <BarChart data={data} margin={{ top: 8, right: 16, bottom: 4, left: -8 }} barGap={2}>
            <CartesianGrid stroke={CHART.grid} vertical={false} />
            <XAxis dataKey="label" tick={{ fontSize: 11, fill: CHART.axis }} tickLine={false} axisLine={{ stroke: CHART.grid }} />
            <YAxis tickFormatter={usd0} tick={{ fontSize: 11, fill: CHART.axis }} tickLine={false} axisLine={false} width={54} />
            <Tooltip contentStyle={tooltipStyle} formatter={(v, n) => [usd0(v), n]} cursor={{ fill: 'var(--chart-cursor)' }} />
            <Legend wrapperStyle={{ fontSize: 12.5, paddingTop: 8 }} />
            <Bar dataKey="out_avg" name={`${o}→${d}`} fill={CHART.outBase} radius={[4, 4, 0, 0]} isAnimationActive={false} />
            <Bar dataKey="in_avg" name={`${d}→${o}`} fill={CHART.inBase} radius={[4, 4, 0, 0]} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </section>
  );
}
