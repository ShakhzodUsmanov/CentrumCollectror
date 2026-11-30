// Chart palette + formatters. All colors resolve through CSS variables so the
// charts follow the light/dark theme toggle. Both mode pairs are CVD-safe and
// validator-checked: light blue/orange #2f5fe0/#eb6834 (adjacent ΔE 111.9),
// dark #3987e5/#d95926 (ΔE 97.3 on the dark surface). Optimal tiers reuse the
// same hue as a lighter dashed line (same entity, secondary encoding).
// Movers use reserved status colors (green = more expensive, red = cheaper),
// always paired with an ↑/↓ icon + label — never color alone.

export const CHART = {
  outBase: 'var(--series-out)',    // blue  — outbound direction, base fare
  inBase: 'var(--series-in)',      // orange — inbound direction, base fare
  outOpt: 'var(--series-out-opt)', // light blue (dashed) — outbound optimal
  inOpt: 'var(--series-in-opt)',   // light orange (dashed) — inbound optimal
  up: 'var(--chart-up)',           // got more expensive
  down: 'var(--chart-down)',       // got cheaper
  flat: 'var(--chart-flat)',
  grid: 'var(--chart-grid)',
  axis: 'var(--chart-axis)',
  ink: 'var(--text-muted)',
};

export const usd0 = (v) => (v == null ? '—' : `$${Math.round(Number(v))}`);

export function shortDate(iso) {
  const d = new Date(iso.length <= 10 ? iso + 'T00:00:00' : iso);
  return d.toLocaleDateString('en-GB', { day: '2-digit', month: 'short' });
}

// Same as shortDate but with the weekday appended, e.g. "17 Jul (Fri)" — used
// where the day of week matters (tooltips), not on axis ticks (too cramped).
export function shortDateWeekday(iso) {
  const d = new Date(iso.length <= 10 ? iso + 'T00:00:00' : iso);
  const weekday = d.toLocaleDateString('en-GB', { weekday: 'short' });
  return `${shortDate(iso)} (${weekday})`;
}

export function shortDateTime(iso) {
  const d = new Date(iso);
  return (
    d.toLocaleDateString('en-GB', { day: '2-digit', month: 'short' }) +
    ' ' +
    d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })
  );
}

// Russia tab: competitor airline series. Fixed slot order (never cycled) —
// an airline keeps its slot for the lifetime of the view; the palette pairs
// with --series-out for Centrum and is CVD/contrast-validated in both themes
// (see styles.css). Series beyond the 7 slots fold into the neutral gray.
export const RUSSIA_COMP_COLORS = [
  'var(--series-comp-1)',
  'var(--series-comp-2)',
  'var(--series-comp-3)',
  'var(--series-comp-4)',
  'var(--series-comp-5)',
  'var(--series-comp-6)',
  'var(--series-comp-7)',
];

// Tight Y axis for price charts: don't anchor at $0 (prices live in a narrow
// band, so a zero baseline crushes the differences). Picks the smallest step
// from $10 up that keeps the tick count sane, one step of padding each side.
export function priceAxis(values) {
  const nums = values.filter((v) => v != null && Number.isFinite(v));
  if (!nums.length) return null;
  const lo = Math.min(...nums);
  const hi = Math.max(...nums);
  for (const step of [10, 20, 50, 100, 200]) {
    const from = Math.floor((lo - 1) / step) * step;
    const to = Math.ceil((hi + 1) / step) * step;
    const count = (to - from) / step + 1;
    if (count <= 14 || step === 200) {
      const ticks = [];
      for (let t = from; t <= to; t += step) ticks.push(t);
      return { domain: [from, to], ticks };
    }
  }
  return null;
}

// "+$12" / "−$8" / "$0" — signed dollars for price differences (usd0 would
// render -8 as "$-8"). Values that round to zero come back as a plain "$0"
// so callers can style them as flat.
export function usdSigned(v) {
  if (v == null) return '—';
  const n = Math.round(v);
  return n > 0 ? `+$${n}` : n < 0 ? `−$${Math.abs(n)}` : '$0';
}

export function pct(v) {
  if (v == null) return '—';
  const s = v > 0 ? '+' : '';
  return `${s}${v.toFixed(1)}%`;
}

// Recharts tooltip container styling (kept in one place, theme-aware).
export const tooltipStyle = {
  background: 'var(--surface)',
  border: '1px solid var(--border)',
  color: 'var(--text)',
  borderRadius: 10,
  boxShadow: '0 8px 24px rgba(20,30,60,0.18)',
  fontSize: 12.5,
  padding: '8px 12px',
};
