// Tiny inline SVG sparkline for a route's recent rep_price history.
// Hand-rolled (not recharts) so it stays crisp at ~90×26px and cheap per table row.
export default function Sparkline({ values, color = 'var(--chart-flat)', width = 92, height = 26 }) {
  const nums = (values || []).filter((v) => v != null);
  if (nums.length < 2) {
    return <span className="spark-empty">—</span>;
  }
  const min = Math.min(...nums);
  const max = Math.max(...nums);
  const span = max - min || 1;
  const pad = 3;
  const w = width - pad * 2;
  const h = height - pad * 2;
  const pts = nums.map((v, i) => {
    const x = pad + (i / (nums.length - 1)) * w;
    const y = pad + h - ((v - min) / span) * h;
    return [x, y];
  });
  const d = pts.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join(' ');
  const last = pts[pts.length - 1];
  return (
    <svg className="sparkline" width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
      <path d={d} fill="none" stroke={color} strokeWidth="1.6" strokeLinejoin="round" strokeLinecap="round" />
      <circle cx={last[0]} cy={last[1]} r="2.1" fill={color} />
    </svg>
  );
}
