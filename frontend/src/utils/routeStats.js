// Client-side equivalent of stats.py's build_route_detail(), for Live Search:
// a one-off scrape has no persisted history, so there's nothing to call the
// /api/stats/route endpoint with — we compute the same summary/curve/weekday
// shapes locally from the rows the search just returned.

const WEEKDAY_LABELS = { 1: 'Mon', 2: 'Tue', 3: 'Wed', 4: 'Thu', 5: 'Fri', 6: 'Sat', 7: 'Sun' };

function round2(v) {
  return v == null ? null : Math.round(v * 100) / 100;
}

function median(values) {
  const s = [...values].sort((a, b) => a - b);
  const mid = Math.floor(s.length / 2);
  return s.length % 2 ? s[mid] : (s[mid - 1] + s[mid]) / 2;
}

function statsFor(values) {
  if (!values.length) return { min: null, max: null, avg: null, median: null, count: 0 };
  return {
    min: round2(Math.min(...values)),
    max: round2(Math.max(...values)),
    avg: round2(values.reduce((a, b) => a + b, 0) / values.length),
    median: round2(median(values)),
    count: values.length,
  };
}

export function buildLiveDetail({ rows, origin, destination, cityOrigin, cityDestination }) {
  const col = (key) => rows.map((r) => r[key]).filter((v) => v != null);

  const summary = {
    out_base: statsFor(col('price_outbound')),
    in_base: statsFor(col('price_inbound')),
    out_opt: statsFor(col('price_outbound_optimal')),
    in_opt: statsFor(col('price_inbound_optimal')),
  };

  let cheapestDate = null;
  let cheapestPrice = null;
  for (const r of rows) {
    for (const p of [r.price_outbound, r.price_inbound]) {
      if (p != null && (cheapestPrice == null || p < cheapestPrice)) {
        cheapestPrice = p;
        cheapestDate = r.date;
      }
    }
  }
  summary.cheapest_date = cheapestDate;
  summary.cheapest_price = cheapestPrice;

  const departure_curve = rows.map((r) => ({
    date: r.date,
    weekday: r.weekday,
    days_to_departure: r.days_to_departure,
    out_base: r.price_outbound,
    in_base: r.price_inbound,
    out_opt: r.price_outbound_optimal,
    in_opt: r.price_inbound_optimal,
  }));

  const buckets = {};
  for (const r of rows) {
    const w = r.weekday;
    const b = buckets[w] || (buckets[w] = { out: [], in: [], count: 0 });
    if (r.price_outbound != null) b.out.push(r.price_outbound);
    if (r.price_inbound != null) b.in.push(r.price_inbound);
    if (r.price_outbound != null || r.price_inbound != null) b.count += 1;
  }
  const avg = (arr) => (arr.length ? round2(arr.reduce((a, c) => a + c, 0) / arr.length) : null);
  const weekday_breakdown = Object.keys(buckets)
    .map(Number)
    .sort((a, b) => a - b)
    .map((w) => ({
      weekday: w,
      label: WEEKDAY_LABELS[w] || String(w),
      out_avg: avg(buckets[w].out),
      out_min: buckets[w].out.length ? Math.min(...buckets[w].out) : null,
      in_avg: avg(buckets[w].in),
      in_min: buckets[w].in.length ? Math.min(...buckets[w].in) : null,
      count: buckets[w].count,
    }));

  return {
    origin,
    destination,
    city_origin: cityOrigin || origin,
    city_destination: cityDestination || destination,
    summary,
    departure_curve,
    weekday_breakdown,
  };
}
