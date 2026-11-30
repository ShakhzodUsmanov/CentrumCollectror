import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer,
} from 'recharts';
import {
  CHART, RUSSIA_COMP_COLORS, priceAxis, usd0, shortDate, tooltipStyle,
} from './chartTheme.js';

// Min-price history across collection days (one line per airline).
//   searchDates : ["YYYY-MM-DD", ...]  — x axis (when prices were collected)
//   series      : [{ code, name, is_centrum, points: [price|null, ...] }]
//   colorFor    : optional { code: cssColor } so an airline keeps one color
//                 across every chart in the view; falls back to slot order.
export default function RussiaHistoryChart({ searchDates, series, colorFor, height = 340 }) {
  const data = searchDates.map((d, i) => {
    const row = { date: d };
    for (const s of series) row[s.code] = s.points[i];
    return row;
  });

  const axis = priceAxis(series.flatMap((s) => s.points));

  let comp = 0;
  const lines = series.map((s) => ({
    key: s.code,
    name: s.name || s.code,
    centrum: s.is_centrum,
    color: s.is_centrum
      ? 'var(--series-out)'
      : colorFor
        ? colorFor[s.code] ?? CHART.flat
        : RUSSIA_COMP_COLORS[comp++] ?? CHART.flat,
  }));

  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data} margin={{ top: 8, right: 16, bottom: 4, left: -8 }}>
        <CartesianGrid stroke={CHART.grid} vertical={false} />
        <XAxis
          dataKey="date"
          tickFormatter={shortDate}
          tick={{ fontSize: 11, fill: CHART.axis }}
          tickLine={false}
          axisLine={{ stroke: CHART.grid }}
          interval="preserveStartEnd"
          minTickGap={28}
        />
        <YAxis
          tickFormatter={usd0}
          tick={{ fontSize: 11, fill: CHART.axis }}
          tickLine={false}
          axisLine={false}
          width={54}
          domain={axis ? axis.domain : ['auto', 'auto']}
          ticks={axis ? axis.ticks : undefined}
          interval={0}
        />
        <Tooltip
          contentStyle={tooltipStyle}
          labelFormatter={shortDate}
          formatter={(value, name) => [usd0(value), name]}
        />
        <Legend wrapperStyle={{ fontSize: 12.5, paddingTop: 8 }} />
        {lines.map((l) => (
          <Line
            key={l.key}
            type="monotone"
            dataKey={l.key}
            name={l.name}
            stroke={l.color}
            strokeWidth={l.centrum ? 3 : 1.6}
            dot={{ r: l.centrum ? 3 : 2.2, strokeWidth: 0, fill: l.color }}
            activeDot={{ r: 4.5 }}
            connectNulls
            isAnimationActive={false}
          />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
}
