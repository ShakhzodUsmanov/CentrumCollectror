"""Price statistics for the dashboard. Pure sqlite3 + Python aggregation over the
`prices` (latest snapshot) and `route_price_snapshots` (history) tables — no pandas.

Two shapes are produced:
  build_overview()          -> dashboard: totals, per-route rows, movers up/down
  build_route_detail(o, d)  -> one route: summary stats + chart series (order-agnostic)
"""
from datetime import datetime

import storage
from airports import AIRPORTS

CODE_TO_CITY = {a["code"]: a["city"] for a in AIRPORTS}
WEEKDAY_LABELS = {1: "Mon", 2: "Tue", 3: "Wed", 4: "Thu", 5: "Fri", 6: "Sat", 7: "Sun"}

# A |pct| below this counts as "flat" (not a mover).
FLAT_EPS_PCT = 0.5


def _round(v, n=2):
    return round(v, n) if v is not None else None


def _median(values):
    s = sorted(values)
    n = len(s)
    mid = n // 2
    return s[mid] if n % 2 else (s[mid - 1] + s[mid]) / 2


def _stats(values):
    """min/max/avg/median/count over a list of non-null numbers."""
    if not values:
        return {"min": None, "max": None, "avg": None, "median": None, "count": 0}
    return {
        "min": round(min(values), 2),
        "max": round(max(values), 2),
        "avg": round(sum(values) / len(values), 2),
        "median": round(_median(values), 2),
        "count": len(values),
    }


def _route_ref(r):
    """Compact {origin,destination,cities,price} for the totals headline."""
    if not r:
        return None
    return {
        "origin": r["origin"], "destination": r["destination"],
        "city_origin": r["city_origin"], "city_destination": r["city_destination"],
        "price": r["rep_price"],
    }


def build_overview():
    """Dashboard payload. rep_price = cheapest base fare either direction ("from $X").
    Movers compare the latest snapshot's rep_price to the previous snapshot's."""
    latest = storage.get_latest_snapshots()

    # Routes are stored as unordered pairs, but stale reverse-direction mirrors
    # exist (e.g. FRA-TAS + TAS-FRA, left behind when routes.json once listed a
    # pair in the opposite order — a route save never deletes an
    # abandoned orientation). Collapse by frozenset, keeping the FRESHER row —
    # "richer" (days_with_flights) was tried before and can still pick a stale
    # snapshot if it happened to cover a busier season than the current one.
    best = {}
    for s in latest:
        key = frozenset((s["origin"], s["destination"]))
        cur = best.get(key)
        if cur is None or (s.get("collected_at") or "") > (cur.get("collected_at") or ""):
            best[key] = s

    routes = []
    last_collection = None
    for s in best.values():
        o, d = s["origin"], s["destination"]
        hist = storage.get_snapshot_history(o, d, limit=8)
        sparkline = [h["rep_price"] for h in hist if h["rep_price"] is not None]

        rep = s["rep_price"]
        prev = hist[-2]["rep_price"] if len(hist) >= 2 else None

        change_abs = change_pct = None
        direction = "new"
        if rep is not None and prev not in (None, 0):
            change_abs = round(rep - prev, 2)
            change_pct = round((rep - prev) / prev * 100, 1)
            if abs(change_pct) < FLAT_EPS_PCT:
                direction = "flat"
            elif change_pct > 0:
                direction = "up"
            else:
                direction = "down"

        if s["collected_at"] and (last_collection is None or s["collected_at"] > last_collection):
            last_collection = s["collected_at"]

        routes.append({
            "origin": o, "destination": d,
            "city_origin": CODE_TO_CITY.get(o, o),
            "city_destination": CODE_TO_CITY.get(d, d),
            "rep_price": rep,
            "out_base_min": s["out_base_min"], "out_base_avg": _round(s["out_base_avg"]),
            "in_base_min": s["in_base_min"], "in_base_avg": _round(s["in_base_avg"]),
            "days_with_flights": s["days_with_flights"], "date_count": s["date_count"],
            "cheapest_date": s["cheapest_date"],
            "collected_at": s["collected_at"],
            "prev_rep_price": prev,
            "change_abs": change_abs, "change_pct": change_pct,
            "direction": direction,
            "sparkline": sparkline,
        })

    priced = [r for r in routes if r["rep_price"] is not None]
    cheapest = min(priced, key=lambda r: r["rep_price"], default=None)
    most_expensive = max(priced, key=lambda r: r["rep_price"], default=None)
    avg_rep = round(sum(r["rep_price"] for r in priced) / len(priced), 2) if priced else None

    totals = {
        "routes": len(routes),
        "routes_with_flights": sum(1 for r in routes if (r["days_with_flights"] or 0) > 0),
        "cheapest": _route_ref(cheapest),
        "most_expensive": _route_ref(most_expensive),
        "avg_rep_price": avg_rep,
        "last_collection": last_collection,
    }

    movers_up = sorted([r for r in routes if r["direction"] == "up"],
                       key=lambda r: r["change_pct"], reverse=True)
    movers_down = sorted([r for r in routes if r["direction"] == "down"],
                         key=lambda r: r["change_pct"])

    routes.sort(key=lambda r: (r["rep_price"] is None, r["rep_price"] or 0))

    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "totals": totals,
        "routes": routes,
        "movers_up": movers_up,
        "movers_down": movers_down,
    }


def build_route_detail(a, b):
    """Per-route stats + chart series. Order-agnostic; returns None if no data.
    Nulls are kept in curves so charts draw gaps (flights only run some weekdays)."""
    rows, origin, destination = storage.get_route_rows_any_order(a.upper(), b.upper())
    if not rows:
        return None

    def col(name):
        return [r[name] for r in rows if r.get(name) is not None]

    summary = {
        "out_base": _stats(col("price_outbound")),
        "in_base": _stats(col("price_inbound")),
        "out_opt": _stats(col("price_outbound_optimal")),
        "in_opt": _stats(col("price_inbound_optimal")),
    }
    cheapest_date = cheapest_price = None
    for r in rows:
        for p in (r.get("price_outbound"), r.get("price_inbound")):
            if p is not None and (cheapest_price is None or p < cheapest_price):
                cheapest_price, cheapest_date = p, r["date"].isoformat()
    summary["cheapest_date"] = cheapest_date
    summary["cheapest_price"] = cheapest_price

    departure_curve = [{
        "date": r["date"].isoformat(),
        "weekday": r["weekday"],
        "days_to_departure": r["days_to_departure"],
        "out_base": r.get("price_outbound"),
        "in_base": r.get("price_inbound"),
        "out_opt": r.get("price_outbound_optimal"),
        "in_opt": r.get("price_inbound_optimal"),
    } for r in rows]

    wd = {}
    for r in rows:
        w = r["weekday"]
        bucket = wd.setdefault(w, {"out": [], "in": [], "count": 0})
        po, pi = r.get("price_outbound"), r.get("price_inbound")
        if po is not None:
            bucket["out"].append(po)
        if pi is not None:
            bucket["in"].append(pi)
        if po is not None or pi is not None:
            bucket["count"] += 1
    weekday_breakdown = []
    for w in sorted(wd):
        o_vals, i_vals = wd[w]["out"], wd[w]["in"]
        weekday_breakdown.append({
            "weekday": w, "label": WEEKDAY_LABELS.get(w, str(w)),
            "out_avg": _round(sum(o_vals) / len(o_vals)) if o_vals else None,
            "out_min": min(o_vals) if o_vals else None,
            "in_avg": _round(sum(i_vals) / len(i_vals)) if i_vals else None,
            "in_min": min(i_vals) if i_vals else None,
            "count": wd[w]["count"],
        })

    days_to_departure_curve = [{
        "days_to_departure": r["days_to_departure"],
        "out_base": r.get("price_outbound"),
        "in_base": r.get("price_inbound"),
    } for r in sorted(rows, key=lambda r: (r["days_to_departure"] is None,
                                           r["days_to_departure"] or 0))]

    snaps, _, _ = storage.get_snapshots_any_order(origin, destination)
    history = [{
        "collected_at": h["collected_at"],
        "out_base_min": h["out_base_min"], "out_base_avg": _round(h["out_base_avg"]),
        "in_base_min": h["in_base_min"], "in_base_avg": _round(h["in_base_avg"]),
        "cheapest_price": h["cheapest_price"], "rep_price": h["rep_price"],
    } for h in snaps]

    return {
        "origin": origin, "destination": destination,
        "city_origin": CODE_TO_CITY.get(origin, origin),
        "city_destination": CODE_TO_CITY.get(destination, destination),
        "collected_at": rows[0].get("collected_at"),
        "summary": summary,
        "departure_curve": departure_curve,
        "weekday_breakdown": weekday_breakdown,
        "days_to_departure_curve": days_to_departure_curve,
        "history": history,
    }


# ---------------------------------------------------------------------------
# Connecting (transit) routes — origin → via hub → destination, directional
# ---------------------------------------------------------------------------

def serialize_transit_row(r):
    """DB transit row -> JSON-safe dict for the API / itinerary table."""
    return {
        "flight_date": r["flight_date"].isoformat(),
        "flight_date_leg2": r["flight_date_leg2"].isoformat() if r.get("flight_date_leg2") else None,
        "weekday": r.get("weekday"),
        "via": r.get("via"),
        "transfer_minutes": r.get("transfer_minutes"),
        "transfer_str": r.get("transfer_str"),
        "dep_time_leg1": r.get("dep_time_leg1"),
        "dep_time_leg2": r.get("dep_time_leg2"),
        "price_base": r.get("price_base"),
        "price_optimal": r.get("price_optimal"),
        "seg1_code": r.get("seg1_code"), "seg1_flight": r.get("seg1_flight"),
        "seg1_fareclass": r.get("seg1_fareclass"), "seg1_amount": r.get("seg1_amount"),
        "seg2_code": r.get("seg2_code"), "seg2_flight": r.get("seg2_flight"),
        "seg2_fareclass": r.get("seg2_fareclass"), "seg2_amount": r.get("seg2_amount"),
        "days_to_departure": r.get("days_to_departure"),
        "leg1_ow": r.get("leg1_ow"), "leg2_ow": r.get("leg2_ow"),
        "ow_total": r.get("ow_total"),
        "leg1_ow_opt": r.get("leg1_ow_opt"), "leg2_ow_opt": r.get("leg2_ow_opt"),
        "ow_total_opt": r.get("ow_total_opt"),
        "diff_base": r.get("diff_base"), "diff_optimal": r.get("diff_optimal"),
    }


def _direct_ow_maps(o, d):
    """({flight_date: Base}, {flight_date: Optimal}) one-way fares for the
    DIRECT direction o->d.
    Direct routes are stored as one unordered pair holding both directions,
    and STALE reverse-orientation mirrors can coexist with fresh data (the
    same hazard build_overview collapses at the route level) — so read BOTH
    stored orientations and let the fresher collected_at win per date/tier."""
    tiers = ({}, {})
    best_ca = ({}, {})
    for rows, keys in (
        (storage.get_route_rows(o, d), ("price_outbound", "price_outbound_optimal")),
        (storage.get_route_rows(d, o), ("price_inbound", "price_inbound_optimal")),
    ):
        for r in rows:
            ca = r.get("collected_at") or ""
            dt = r["date"]
            for tier_map, tier_ca, key in zip(tiers, best_ca, keys):
                p = r.get(key)
                if p is None:
                    continue
                if dt not in tier_map or ca > tier_ca[dt]:
                    tier_map[dt] = p
                    tier_ca[dt] = ca
    return tiers


def add_ow_comparison(origin, destination, rows):
    """Annotate transit rows (dates as date objects) with the buy-two-one-ways
    comparison: each leg's direct one-way fare on ITS OWN departure date
    (leg 2 may fly the next day) and the Base/Optimal sums (OW+OW). Each diff
    compares a tier against ITS OWN one-way sum — Base vs Base OWs, Optimal vs
    Optimal OWs; positive diff = connection is cheaper."""
    if not rows:
        return rows
    vias = {r.get("via") for r in rows if r.get("via")}
    leg1_maps = {v: _direct_ow_maps(origin, v) for v in vias}
    leg2_maps = {v: _direct_ow_maps(v, destination) for v in vias}
    empty = ({}, {})
    for r in rows:
        v = r.get("via")
        l1_base, l1_opt = leg1_maps.get(v, empty)
        l2_base, l2_opt = leg2_maps.get(v, empty)
        d1, d2 = r.get("flight_date"), r.get("flight_date_leg2")
        leg1, leg2 = l1_base.get(d1), l2_base.get(d2)
        leg1_opt, leg2_opt = l1_opt.get(d1), l2_opt.get(d2)
        total = round(leg1 + leg2, 2) if leg1 is not None and leg2 is not None else None
        total_opt = (round(leg1_opt + leg2_opt, 2)
                     if leg1_opt is not None and leg2_opt is not None else None)
        r["leg1_ow"] = leg1
        r["leg2_ow"] = leg2
        r["ow_total"] = total
        r["leg1_ow_opt"] = leg1_opt
        r["leg2_ow_opt"] = leg2_opt
        r["ow_total_opt"] = total_opt
        r["diff_base"] = (round(total - r["price_base"], 2)
                          if total is not None and r.get("price_base") is not None else None)
        r["diff_optimal"] = (round(total_opt - r["price_optimal"], 2)
                             if total_opt is not None and r.get("price_optimal") is not None else None)
    return rows


def build_transit_overview():
    """Dashboard payload for connecting routes. rep_price = cheapest Base fare
    across departure dates. Directional — no reverse-pair collapsing."""
    latest = storage.get_latest_transit_snapshots()

    routes = []
    last_collection = None
    for s in latest:
        o, d = s["origin"], s["destination"]
        hist = storage.get_transit_snapshot_history(o, d, limit=8)
        sparkline = [h["rep_price"] for h in hist if h["rep_price"] is not None]

        rep = s["rep_price"]
        prev = hist[-2]["rep_price"] if len(hist) >= 2 else None

        change_abs = change_pct = None
        direction = "new"
        if rep is not None and prev not in (None, 0):
            change_abs = round(rep - prev, 2)
            change_pct = round((rep - prev) / prev * 100, 1)
            if abs(change_pct) < FLAT_EPS_PCT:
                direction = "flat"
            elif change_pct > 0:
                direction = "up"
            else:
                direction = "down"

        if s["collected_at"] and (last_collection is None or s["collected_at"] > last_collection):
            last_collection = s["collected_at"]

        routes.append({
            "origin": o, "destination": d, "via": s["via"],
            "city_origin": CODE_TO_CITY.get(o, o),
            "city_destination": CODE_TO_CITY.get(d, d),
            "city_via": CODE_TO_CITY.get(s["via"], s["via"]),
            "rep_price": rep,
            "base_min": s["base_min"], "base_avg": _round(s["base_avg"]),
            "opt_min": s["opt_min"], "opt_avg": _round(s["opt_avg"]),
            "transfer_avg_min": _round(s["transfer_avg_min"], 0),
            "date_count": s["date_count"],
            "cheapest_date": s["cheapest_date"],
            "collected_at": s["collected_at"],
            "prev_rep_price": prev,
            "change_abs": change_abs, "change_pct": change_pct,
            "direction": direction,
            "sparkline": sparkline,
        })

    priced = [r for r in routes if r["rep_price"] is not None]
    cheapest = min(priced, key=lambda r: r["rep_price"], default=None)
    most_expensive = max(priced, key=lambda r: r["rep_price"], default=None)
    avg_rep = round(sum(r["rep_price"] for r in priced) / len(priced), 2) if priced else None

    totals = {
        "routes": len(routes),
        "routes_with_flights": sum(1 for r in routes if (r["date_count"] or 0) > 0),
        "cheapest": _route_ref(cheapest),
        "most_expensive": _route_ref(most_expensive),
        "avg_rep_price": avg_rep,
        "last_collection": last_collection,
    }

    movers_up = sorted([r for r in routes if r["direction"] == "up"],
                       key=lambda r: r["change_pct"], reverse=True)
    movers_down = sorted([r for r in routes if r["direction"] == "down"],
                         key=lambda r: r["change_pct"])

    routes.sort(key=lambda r: (r["rep_price"] is None, r["rep_price"] or 0))

    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "totals": totals,
        "routes": routes,
        "movers_up": movers_up,
        "movers_down": movers_down,
    }


def build_transit_route_detail(a, b):
    """One transit direction: summary + chart series + full itinerary rows.
    Directional (no order swap); returns None if no data."""
    origin, destination = a.upper(), b.upper()
    rows = storage.get_transit_route_rows(origin, destination)
    if not rows:
        return None
    add_ow_comparison(origin, destination, rows)

    def col(name):
        return [r[name] for r in rows if r.get(name) is not None]

    summary = {
        "base": _stats(col("price_base")),
        "optimal": _stats(col("price_optimal")),
        "transfer_minutes": _stats(col("transfer_minutes")),
    }
    cheapest_date = cheapest_price = None
    for r in rows:
        p = r.get("price_base")
        if p is not None and (cheapest_price is None or p < cheapest_price):
            cheapest_price, cheapest_date = p, r["flight_date"].isoformat()
    summary["cheapest_date"] = cheapest_date
    summary["cheapest_price"] = cheapest_price

    departure_curve = [{
        "date": r["flight_date"].isoformat(),
        "weekday": r["weekday"],
        "days_to_departure": r["days_to_departure"],
        "base": r.get("price_base"),
        "optimal": r.get("price_optimal"),
    } for r in rows]

    history = [{
        "collected_at": h["collected_at"],
        "base_min": h["base_min"], "base_avg": _round(h["base_avg"]),
        "cheapest_price": h["cheapest_price"], "rep_price": h["rep_price"],
    } for h in storage.get_transit_snapshot_history(origin, destination)]

    via = rows[0].get("via")
    return {
        "origin": origin, "destination": destination, "via": via,
        "city_origin": CODE_TO_CITY.get(origin, origin),
        "city_destination": CODE_TO_CITY.get(destination, destination),
        "city_via": CODE_TO_CITY.get(via, via),
        "collected_at": rows[0].get("collected_at"),
        "summary": summary,
        "departure_curve": departure_curve,
        "rows": [serialize_transit_row(r) for r in rows],
        "history": history,
    }
