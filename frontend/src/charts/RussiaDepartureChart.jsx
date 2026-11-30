import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer,
} from 'recharts';
import {
  CHART, priceAxis, usd0, shortDate, shortDateWeekday, tooltipStyle,
} from './chartTheme.js';

// Prices across the departure-date window of one collection run: Centrum vs
// each competitor, built from the same /route payload as the matrix table.
// A competitor with two flights in the ±1-day window contributes its cheaper
// one (the price the market comparison uses).
export default function RussiaDepartureChart({ detail, colorFor, height = 320 }) {
  const competitors = detail.competitors || [];

  const data = detail.rows.map((row) => {
    const point = {
      date: row.departure_date,
      C6: row.centrum ? row.centrum.price : null,
    };
    for (const c of competitors) {
      const flights = row.cells[c.code];
      point[c.code] = flights?.length
        ? Math.min(...flights.map((f) => f.price))
        : null;
    }
    return point;
  });

  const axis = priceAxis(data.flatMap((row) =>
    Object.entries(row).filter(([k]) => k !== 'date').map(([, v]) => v)));

  const lines = [
    { key: 'C6', name: 'Centrum Air', centrum: true, color: 'var(--series-out)' },
    ...competitors.map((c) => ({
      key: c.code,
      name: c.name || c.code,
      centrum: false,
      color: colorFor?.[c.code] ?? CHART.flat,
    })),
  ];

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
          labelFormatter={shortDateWeekday}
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
