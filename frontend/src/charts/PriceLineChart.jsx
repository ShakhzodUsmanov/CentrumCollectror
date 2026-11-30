import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer,
} from 'recharts';
import { CHART, priceAxis, usd0, tooltipStyle } from './chartTheme.js';

// Reusable multi-series price line chart.
//   data           : array of row objects
//   xKey           : field for the x axis
//   xFormat        : (value) => label for x ticks
//   tooltipXFormat : (value) => label for the tooltip title (defaults to xFormat)
//   series         : [{ key, name, color, dashed }]
//   height         : px (default 300)
// Lines are drawn continuous across days without flights (connectNulls) and
// every day that HAS a flight is marked with a dot — so the dots carry the
// schedule and nulls never render as a dip to zero.
export default function PriceLineChart({
  data, xKey, xFormat, tooltipXFormat, series, height = 300, xInterval,
}) {
  // Tight $10-step Y axis (no $0 anchor) — line position, unlike bar length,
  // carries no baseline meaning, so hugging the data maximizes resolution.
  const axis = priceAxis(data.flatMap((row) => series.map((s) => row[s.key])));

  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data} margin={{ top: 8, right: 16, bottom: 4, left: -8 }}>
        <CartesianGrid stroke={CHART.grid} vertical={false} />
        <XAxis
          dataKey={xKey}
          tickFormatter={xFormat}
          tick={{ fontSize: 11, fill: CHART.axis }}
          tickLine={false}
          axisLine={{ stroke: CHART.grid }}
          interval={xInterval ?? 'preserveStartEnd'}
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
          labelFormatter={tooltipXFormat ?? xFormat}
          formatter={(value, name) => [usd0(value), name]}
        />
        {series.length > 1 && <Legend wrapperStyle={{ fontSize: 12.5, paddingTop: 8 }} />}
        {series.map((s) => (
          <Line
            key={s.key}
            type="monotone"
            dataKey={s.key}
            name={s.name}
            stroke={s.color}
            strokeWidth={2}
            strokeDasharray={s.dashed ? '5 4' : undefined}
            dot={{ r: 2.6, strokeWidth: 0, fill: s.color }}
            activeDot={{ r: 4.5 }}
            connectNulls
            isAnimationActive={false}
          />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
}
