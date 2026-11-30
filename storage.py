import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta

from paths import APP_DIR

DB_PATH = os.path.join(APP_DIR, "prices.db")

# History retention (keeps the OneDrive-synced prices.db bounded):
#   - full 6h granularity for the last HISTORY_FULL_DAYS days
#   - one snapshot per day for older data
#   - nothing older than HISTORY_MAX_DAYS
HISTORY_FULL_DAYS = 30
HISTORY_MAX_DAYS = 365


@contextmanager
def _connect():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except BaseException:
        # Explicit rollback so a failure inside a multi-statement save (e.g.
        # save_route_result) can never leave a half-committed transaction.
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    with _connect() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS prices (
                origin TEXT NOT NULL,
                destination TEXT NOT NULL,
                flight_date TEXT NOT NULL,
                weekday INTEGER,
                price_outbound REAL,
                price_inbound REAL,
                price_outbound_optimal REAL,
                price_inbound_optimal REAL,
                days_to_departure INTEGER,
                collected_at TEXT,
                PRIMARY KEY (origin, destination, flight_date)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS app_state (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)
        # Full per-departure-date history — one row per (route, flight_date, scrape).
        # Unlike `prices` (latest snapshot only), this is append-only so we can
        # chart how fares move over observation time.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS price_history (
                origin TEXT NOT NULL,
                destination TEXT NOT NULL,
                flight_date TEXT NOT NULL,
                collected_at TEXT NOT NULL,
                weekday INTEGER,
                price_outbound REAL,
                price_inbound REAL,
                price_outbound_optimal REAL,
                price_inbound_optimal REAL,
                days_to_departure INTEGER,
                PRIMARY KEY (origin, destination, flight_date, collected_at)
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_hist_route "
                     "ON price_history(origin, destination, collected_at)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_hist_collected "
                     "ON price_history(collected_at)")
        # Compact per-route-per-scrape aggregate — powers the dashboard overview,
        # movers (up/down) and sparklines without scanning price_history.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS route_price_snapshots (
                origin TEXT NOT NULL,
                destination TEXT NOT NULL,
                collected_at TEXT NOT NULL,
                out_base_min REAL, out_base_avg REAL,
                in_base_min REAL, in_base_avg REAL,
                out_opt_min REAL, out_opt_avg REAL,
                in_opt_min REAL, in_opt_avg REAL,
                days_with_flights INTEGER,
                date_count INTEGER,
                cheapest_date TEXT,
                cheapest_price REAL,
                rep_price REAL,
                PRIMARY KEY (origin, destination, collected_at)
            )
        """)
        # Connecting (transit) routes: origin → via hub → destination. Stored
        # DIRECTIONALLY (one direction per transit_routes.json entry), unlike
        # `prices` where one unordered pair holds both directions. One row per
        # departure date that actually offers a connection (no filler days).
        # seg1_*/seg2_* mirror the site's per-leg tariff panel; a THROUGH fare
        # (one fare covering both legs) carries the same fareclass on both legs
        # with the amount on leg 1 only.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS transit_prices (
                origin TEXT NOT NULL,
                destination TEXT NOT NULL,
                via TEXT,
                flight_date TEXT NOT NULL,
                flight_date_leg2 TEXT,
                weekday INTEGER,
                transfer_minutes INTEGER,
                transfer_str TEXT,
                dep_time_leg1 TEXT,
                dep_time_leg2 TEXT,
                price_base REAL,
                price_optimal REAL,
                seg1_code TEXT, seg1_flight TEXT, seg1_fareclass TEXT, seg1_amount REAL,
                seg2_code TEXT, seg2_flight TEXT, seg2_fareclass TEXT, seg2_amount REAL,
                days_to_departure INTEGER,
                collected_at TEXT,
                PRIMARY KEY (origin, destination, flight_date)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS transit_price_history (
                origin TEXT NOT NULL,
                destination TEXT NOT NULL,
                via TEXT,
                flight_date TEXT NOT NULL,
                collected_at TEXT NOT NULL,
                flight_date_leg2 TEXT,
                weekday INTEGER,
                transfer_minutes INTEGER,
                transfer_str TEXT,
                dep_time_leg1 TEXT,
                dep_time_leg2 TEXT,
                price_base REAL,
                price_optimal REAL,
                seg1_code TEXT, seg1_flight TEXT, seg1_fareclass TEXT, seg1_amount REAL,
                seg2_code TEXT, seg2_flight TEXT, seg2_fareclass TEXT, seg2_amount REAL,
                days_to_departure INTEGER,
                PRIMARY KEY (origin, destination, flight_date, collected_at)
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_transit_hist_route "
                     "ON transit_price_history(origin, destination, collected_at)")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS transit_route_snapshots (
                origin TEXT NOT NULL,
                destination TEXT NOT NULL,
                via TEXT,
                collected_at TEXT NOT NULL,
                base_min REAL, base_avg REAL,
                opt_min REAL, opt_avg REAL,
                transfer_avg_min REAL,
                date_count INTEGER,
                cheapest_date TEXT,
                cheapest_price REAL,
                rep_price REAL,
                PRIMARY KEY (origin, destination, collected_at)
            )
        """)
        # DBs created before the departure-time columns get them in place.
        for table in ("transit_prices", "transit_price_history"):
            _ensure_column(conn, table, "dep_time_leg1", "TEXT")
            _ensure_column(conn, table, "dep_time_leg2", "TEXT")
        _seed_history(conn)


def _ensure_column(conn, table, column, decl):
    """ALTER TABLE ADD COLUMN once — lets the schema grow without a migration
    step (new columns simply read as NULL on rows collected before them)."""
    cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")


def _seed_history(conn):
    """One-time backfill so the dashboard has a baseline before the next batch.
    Guarded by COUNT==0 so it never duplicates on subsequent starts."""
    has_snap = conn.execute(
        "SELECT COUNT(*) AS c FROM route_price_snapshots").fetchone()["c"]
    if has_snap == 0:
        routes = conn.execute(
            "SELECT origin, destination, MAX(collected_at) AS ca "
            "FROM prices GROUP BY origin, destination"
        ).fetchall()
        for r in routes:
            _record_snapshot(conn, r["origin"], r["destination"], r["ca"])

    has_hist = conn.execute(
        "SELECT COUNT(*) AS c FROM price_history").fetchone()["c"]
    if has_hist == 0:
        conn.execute("""
            INSERT OR REPLACE INTO price_history
              (origin, destination, flight_date, collected_at, weekday,
               price_outbound, price_inbound, price_outbound_optimal,
               price_inbound_optimal, days_to_departure)
            SELECT origin, destination, flight_date, collected_at, weekday,
               price_outbound, price_inbound, price_outbound_optimal,
               price_inbound_optimal, days_to_departure
            FROM prices
        """)


def get_state(key, default=None):
    with _connect() as conn:
        row = conn.execute("SELECT value FROM app_state WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default


def set_state(key, value):
    with _connect() as conn:
        conn.execute(
            "INSERT INTO app_state (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value)),
        )


def _replace_route_data(conn, origin, destination, rows, collected_at):
    """Fresh prices REPLACE the previous collection for this route (no history kept)."""
    conn.execute(
        "DELETE FROM prices WHERE origin = ? AND destination = ?",
        (origin, destination),
    )
    conn.executemany(
        """INSERT INTO prices (origin, destination, flight_date, weekday,
               price_outbound, price_inbound, price_outbound_optimal,
               price_inbound_optimal, days_to_departure, collected_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [
            (
                origin, destination, r["date"].isoformat(), r["weekday"],
                r.get("price_outbound"), r.get("price_inbound"),
                r.get("price_outbound_optimal"), r.get("price_inbound_optimal"),
                r.get("days_to_departure"), collected_at,
            )
            for r in rows
        ],
    )


def save_route_result(origin, destination, rows, collected_at):
    """Persist one route's scrape atomically: replace current prices, append
    history and record the aggregate snapshot in ONE transaction. Either all
    three tables advance together or none do — a mid-save failure (locked DB,
    disk full) must not leave them telling different versions of events."""
    with _connect() as conn:
        _replace_route_data(conn, origin, destination, rows, collected_at)
        _append_history(conn, origin, destination, rows, collected_at)
        _record_snapshot(conn, origin, destination, collected_at)


def purge_orphaned_mirrors(routes):
    """Delete abandoned reverse-orientation rows for the given routes.json pairs.

    A route save only ever deletes the EXACT (origin, destination) key it is
    about to refresh. If a pair was ever listed the other way round in
    routes.json (e.g. an edit turned {"FRA","TAS"} into {"TAS","FRA"}), the
    old orientation's rows are never revisited by any code path and linger
    forever with a stale collected_at — the root cause behind the stale-mirror
    hazard get_route_rows_any_order/get_snapshots_any_order guard against.
    Since routes.json only ever lists ONE orientation per unordered pair (no
    duplicates), the reverse orientation — if present at all — is always
    exactly this leftover, so it is safe to delete unconditionally."""
    pairs = {(r["origin"], r["destination"]) for r in routes}
    with _connect() as conn:
        for origin, destination in pairs:
            if (destination, origin) in pairs:
                continue  # defensive: routes.json is not supposed to list both orders
            for table in ("prices", "price_history", "route_price_snapshots"):
                conn.execute(
                    f"DELETE FROM {table} WHERE origin = ? AND destination = ?",
                    (destination, origin),
                )


def get_route_rows(origin, destination):
    """Rows for one route in the same dict shape scrape_prices()/build_excel() use."""
    with _connect() as conn:
        db_rows = conn.execute(
            "SELECT * FROM prices WHERE origin = ? AND destination = ? ORDER BY flight_date",
            (origin, destination),
        ).fetchall()

    rows = []
    for r in db_rows:
        rows.append({
            "date": date.fromisoformat(r["flight_date"]),
            "weekday": r["weekday"],
            "price_outbound": r["price_outbound"],
            "price_inbound": r["price_inbound"],
            "price_outbound_optimal": r["price_outbound_optimal"],
            "price_inbound_optimal": r["price_inbound_optimal"],
            "days_to_departure": r["days_to_departure"],
            "collected_at": r["collected_at"],
        })
    return rows


def get_route_rows_any_order(a, b):
    """Routes are stored as one unordered pair (e.g. AER→TAS holds both directions).
    Both (a,b) and (b,a) can end up with rows at once — e.g. routes.json listed
    the pair in the opposite order at some point in the past; a route save
    only ever deletes the CURRENTLY-listed orientation, so the abandoned one
    lingers with a stale collected_at. When both exist, prefer the one with the
    newer collected_at (all rows within one orientation share the same value,
    since a save always replaces a route's rows wholesale) rather
    than just whichever orientation happens to be checked first. Returns
    (rows, origin, destination) where origin/destination reflect how the
    WINNING data is actually stored, so table headers stay consistent."""
    fwd = get_route_rows(a, b)
    rev = get_route_rows(b, a)
    if fwd and rev:
        if (rev[0]["collected_at"] or "") > (fwd[0]["collected_at"] or ""):
            return rev, b, a
        return fwd, a, b
    if fwd:
        return fwd, a, b
    if rev:
        return rev, b, a
    return [], a, b


def get_routes_status():
    """Per-route summary: row count, collection time, dates with flights."""
    with _connect() as conn:
        rows = conn.execute("""
            SELECT origin, destination,
                   COUNT(*) AS row_count,
                   SUM(CASE WHEN price_outbound IS NOT NULL
                            OR price_inbound IS NOT NULL THEN 1 ELSE 0 END) AS days_with_flights,
                   MAX(collected_at) AS collected_at
            FROM prices
            GROUP BY origin, destination
            ORDER BY origin, destination
        """).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Price history + per-route snapshots (for the statistics dashboard)
# ---------------------------------------------------------------------------

def _append_history(conn, origin, destination, rows, collected_at):
    """Append this scrape's rows to price_history (never deletes prior scrapes).
    INSERT OR REPLACE makes a re-run with the same collected_at idempotent."""
    conn.executemany(
        """INSERT OR REPLACE INTO price_history
               (origin, destination, flight_date, collected_at, weekday,
                price_outbound, price_inbound, price_outbound_optimal,
                price_inbound_optimal, days_to_departure)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [
            (
                origin, destination, r["date"].isoformat(), collected_at,
                r["weekday"], r.get("price_outbound"), r.get("price_inbound"),
                r.get("price_outbound_optimal"), r.get("price_inbound_optimal"),
                r.get("days_to_departure"),
            )
            for r in rows
        ],
    )


def _record_snapshot(conn, origin, destination, collected_at):
    """Aggregate the current `prices` rows for one route into one snapshot row.
    rep_price / cheapest = cheapest BASE fare in EITHER direction ("from $X"),
    which stays meaningful even when only one direction flies. NULL-safe."""
    agg = conn.execute("""
        SELECT MIN(price_outbound) AS out_base_min, AVG(price_outbound) AS out_base_avg,
               MIN(price_inbound)  AS in_base_min,  AVG(price_inbound)  AS in_base_avg,
               MIN(price_outbound_optimal) AS out_opt_min, AVG(price_outbound_optimal) AS out_opt_avg,
               MIN(price_inbound_optimal)  AS in_opt_min,  AVG(price_inbound_optimal)  AS in_opt_avg,
               SUM(CASE WHEN price_outbound IS NOT NULL
                        OR price_inbound IS NOT NULL THEN 1 ELSE 0 END) AS days_with_flights,
               COUNT(*) AS date_count
        FROM prices WHERE origin = ? AND destination = ?
    """, (origin, destination)).fetchone()
    cheapest = conn.execute("""
        SELECT flight_date, p FROM (
            SELECT flight_date, price_outbound AS p FROM prices
              WHERE origin = ? AND destination = ? AND price_outbound IS NOT NULL
            UNION ALL
            SELECT flight_date, price_inbound AS p FROM prices
              WHERE origin = ? AND destination = ? AND price_inbound IS NOT NULL
        ) ORDER BY p LIMIT 1
    """, (origin, destination, origin, destination)).fetchone()
    rep_price = cheapest["p"] if cheapest else None
    conn.execute("""
        INSERT OR REPLACE INTO route_price_snapshots
          (origin, destination, collected_at,
           out_base_min, out_base_avg, in_base_min, in_base_avg,
           out_opt_min, out_opt_avg, in_opt_min, in_opt_avg,
           days_with_flights, date_count, cheapest_date, cheapest_price, rep_price)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        origin, destination, collected_at,
        agg["out_base_min"], agg["out_base_avg"], agg["in_base_min"], agg["in_base_avg"],
        agg["out_opt_min"], agg["out_opt_avg"], agg["in_opt_min"], agg["in_opt_avg"],
        agg["days_with_flights"], agg["date_count"],
        cheapest["flight_date"] if cheapest else None,
        rep_price, rep_price,
    ))


def prune_history():
    """Keep prices.db bounded: full granularity for HISTORY_FULL_DAYS, then one
    snapshot per calendar day, and drop anything older than HISTORY_MAX_DAYS."""
    now = datetime.now()
    full_cutoff = (now - timedelta(days=HISTORY_FULL_DAYS)).isoformat(timespec="seconds")
    max_cutoff = (now - timedelta(days=HISTORY_MAX_DAYS)).isoformat(timespec="seconds")
    with _connect() as conn:
        for table in ("price_history", "route_price_snapshots",
                      "transit_price_history", "transit_route_snapshots"):
            conn.execute(f"DELETE FROM {table} WHERE collected_at < ?", (max_cutoff,))
            # Downsample: within the [max, full) window keep only, per route/day,
            # the latest collected_at (drops the intermediate 6h snapshots).
            conn.execute(f"""
                DELETE FROM {table}
                WHERE collected_at < ?
                  AND collected_at NOT IN (
                      SELECT MAX(collected_at) FROM {table}
                      WHERE collected_at < ?
                      GROUP BY origin, destination, substr(collected_at, 1, 10)
                  )
            """, (full_cutoff, full_cutoff))


def get_latest_snapshots():
    """One aggregate row per (origin, destination) at its latest collected_at."""
    with _connect() as conn:
        rows = conn.execute("""
            SELECT s.* FROM route_price_snapshots s
            JOIN (SELECT origin, destination, MAX(collected_at) AS mca
                  FROM route_price_snapshots GROUP BY origin, destination) m
              ON s.origin = m.origin AND s.destination = m.destination
             AND s.collected_at = m.mca
            ORDER BY s.origin, s.destination
        """).fetchall()
    return [dict(r) for r in rows]


def get_snapshot_history(origin, destination, limit=None):
    """Aggregate snapshots for one route, oldest→newest (order already resolved)."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM route_price_snapshots "
            "WHERE origin = ? AND destination = ? ORDER BY collected_at",
            (origin, destination),
        ).fetchall()
    result = [dict(r) for r in rows]
    return result[-limit:] if limit else result


def get_snapshots_any_order(a, b):
    """Snapshot history for a route. Mirrors get_route_rows_any_order: when both
    orientations have history, prefer the one with the newer latest snapshot
    (same stale-mirror hazard — see get_route_rows_any_order's docstring)."""
    fwd = get_snapshot_history(a, b)
    rev = get_snapshot_history(b, a)
    if fwd and rev:
        if rev[-1]["collected_at"] > fwd[-1]["collected_at"]:
            return rev, b, a
        return fwd, a, b
    if fwd:
        return fwd, a, b
    if rev:
        return rev, b, a
    return [], a, b


# ---------------------------------------------------------------------------
# Connecting (transit) routes — directional origin → via → destination
# ---------------------------------------------------------------------------

_TRANSIT_ROW_FIELDS = (
    "via", "flight_date_leg2", "weekday", "transfer_minutes", "transfer_str",
    "dep_time_leg1", "dep_time_leg2",
    "price_base", "price_optimal",
    "seg1_code", "seg1_flight", "seg1_fareclass", "seg1_amount",
    "seg2_code", "seg2_flight", "seg2_fareclass", "seg2_amount",
    "days_to_departure",
)


def _transit_row_values(r):
    return (
        r["flight_date"].isoformat(),
        r.get("via"),
        r["flight_date_leg2"].isoformat() if r.get("flight_date_leg2") else None,
        r.get("weekday"),
        r.get("transfer_minutes"), r.get("transfer_str"),
        r.get("dep_time_leg1"), r.get("dep_time_leg2"),
        r.get("price_base"), r.get("price_optimal"),
        r.get("seg1_code"), r.get("seg1_flight"),
        r.get("seg1_fareclass"), r.get("seg1_amount"),
        r.get("seg2_code"), r.get("seg2_flight"),
        r.get("seg2_fareclass"), r.get("seg2_amount"),
        r.get("days_to_departure"),
    )


def _replace_transit_route_data(conn, origin, destination, rows, collected_at):
    """Fresh transit rows REPLACE the previous collection for this direction."""
    conn.execute(
        "DELETE FROM transit_prices WHERE origin = ? AND destination = ?",
        (origin, destination),
    )
    conn.executemany(
        """INSERT INTO transit_prices
               (origin, destination, flight_date, via, flight_date_leg2, weekday,
                transfer_minutes, transfer_str, dep_time_leg1, dep_time_leg2,
                price_base, price_optimal,
                seg1_code, seg1_flight, seg1_fareclass, seg1_amount,
                seg2_code, seg2_flight, seg2_fareclass, seg2_amount,
                days_to_departure, collected_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [(origin, destination) + _transit_row_values(r) + (collected_at,) for r in rows],
    )


def _append_transit_history(conn, origin, destination, rows, collected_at):
    """Append this scrape's transit rows (idempotent per collected_at)."""
    conn.executemany(
        """INSERT OR REPLACE INTO transit_price_history
               (origin, destination, flight_date, via, flight_date_leg2, weekday,
                transfer_minutes, transfer_str, dep_time_leg1, dep_time_leg2,
                price_base, price_optimal,
                seg1_code, seg1_flight, seg1_fareclass, seg1_amount,
                seg2_code, seg2_flight, seg2_fareclass, seg2_amount,
                days_to_departure, collected_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [(origin, destination) + _transit_row_values(r) + (collected_at,) for r in rows],
    )


def save_transit_route_result(origin, destination, rows, collected_at):
    """Transit twin of save_route_result: current + history + snapshot in ONE
    transaction, so a mid-save failure can't leave the tables inconsistent."""
    with _connect() as conn:
        _replace_transit_route_data(conn, origin, destination, rows, collected_at)
        _append_transit_history(conn, origin, destination, rows, collected_at)
        _record_transit_snapshot(conn, origin, destination, collected_at)


def count_transit_rows(origin, destination):
    """How many rows the direction currently has — lets the collector refuse
    to overwrite real data with an empty scrape."""
    with _connect() as conn:
        return conn.execute(
            "SELECT COUNT(*) AS c FROM transit_prices WHERE origin = ? AND destination = ?",
            (origin, destination),
        ).fetchone()["c"]


def get_transit_route_rows(origin, destination):
    """Rows for one transit direction, same dict shape the scraper produces."""
    with _connect() as conn:
        db_rows = conn.execute(
            "SELECT * FROM transit_prices WHERE origin = ? AND destination = ? "
            "ORDER BY flight_date",
            (origin, destination),
        ).fetchall()

    rows = []
    for r in db_rows:
        row = {"flight_date": date.fromisoformat(r["flight_date"])}
        for f in _TRANSIT_ROW_FIELDS:
            row[f] = r[f]
        if row["flight_date_leg2"]:
            row["flight_date_leg2"] = date.fromisoformat(row["flight_date_leg2"])
        row["collected_at"] = r["collected_at"]
        rows.append(row)
    return rows


def get_transit_routes_status():
    """Per-transit-route summary for the admin table / routes list."""
    with _connect() as conn:
        rows = conn.execute("""
            SELECT origin, destination, MAX(via) AS via,
                   COUNT(*) AS row_count,
                   MAX(collected_at) AS collected_at
            FROM transit_prices
            GROUP BY origin, destination
            ORDER BY origin, destination
        """).fetchall()
    return [dict(r) for r in rows]


def _record_transit_snapshot(conn, origin, destination, collected_at):
    """One aggregate row per transit direction per scrape. rep_price/cheapest =
    cheapest Base fare across departure dates."""
    agg = conn.execute("""
        SELECT MIN(price_base) AS base_min, AVG(price_base) AS base_avg,
               MIN(price_optimal) AS opt_min, AVG(price_optimal) AS opt_avg,
               AVG(transfer_minutes) AS transfer_avg_min,
               COUNT(*) AS date_count,
               MAX(via) AS via
        FROM transit_prices WHERE origin = ? AND destination = ?
    """, (origin, destination)).fetchone()
    cheapest = conn.execute("""
        SELECT flight_date, price_base FROM transit_prices
        WHERE origin = ? AND destination = ? AND price_base IS NOT NULL
        ORDER BY price_base LIMIT 1
    """, (origin, destination)).fetchone()
    rep_price = cheapest["price_base"] if cheapest else None
    conn.execute("""
        INSERT OR REPLACE INTO transit_route_snapshots
          (origin, destination, via, collected_at,
           base_min, base_avg, opt_min, opt_avg, transfer_avg_min,
           date_count, cheapest_date, cheapest_price, rep_price)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        origin, destination, agg["via"], collected_at,
        agg["base_min"], agg["base_avg"], agg["opt_min"], agg["opt_avg"],
        agg["transfer_avg_min"], agg["date_count"],
        cheapest["flight_date"] if cheapest else None,
        rep_price, rep_price,
    ))


def get_latest_transit_snapshots():
    """One aggregate row per transit direction at its latest collected_at."""
    with _connect() as conn:
        rows = conn.execute("""
            SELECT s.* FROM transit_route_snapshots s
            JOIN (SELECT origin, destination, MAX(collected_at) AS mca
                  FROM transit_route_snapshots GROUP BY origin, destination) m
              ON s.origin = m.origin AND s.destination = m.destination
             AND s.collected_at = m.mca
            ORDER BY s.origin, s.destination
        """).fetchall()
    return [dict(r) for r in rows]


def get_transit_snapshot_history(origin, destination, limit=None):
    """Aggregate snapshots for one transit direction, oldest→newest."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM transit_route_snapshots "
            "WHERE origin = ? AND destination = ? ORDER BY collected_at",
            (origin, destination),
        ).fetchall()
    result = [dict(r) for r in rows]
    return result[-limit:] if limit else result
