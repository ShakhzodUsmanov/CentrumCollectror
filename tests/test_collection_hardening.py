"""Tests for the collection-hardening changes:

1. Per-request retries; success:false / transport errors raise after retries
   instead of quietly becoming "no prices" (api_client._post_json and callers).
2. Atomic per-route persistence: current + history + snapshot commit in one
   transaction or roll back together (storage.save_route_result / transit twin).
3. Persistence failures surface as failed routes in the batch summary instead
   of being swallowed; an empty transit scrape never erases existing rows.
"""
import asyncio
import json
import sqlite3
from datetime import date, timedelta

import httpx
import pytest

import api_client
import batch_runner
import storage

OLD_TS = "2026-07-01T00:00:00"
NEW_TS = "2026-07-13T12:00:00"


@pytest.fixture(autouse=True)
def fast_retries(monkeypatch):
    monkeypatch.setattr(api_client, "RETRY_SLEEP_SECONDS", 0)


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", str(tmp_path / "test.db"))
    storage.init_db()
    return storage


def q(sql, *args):
    conn = sqlite3.connect(storage.DB_PATH)
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Fake HTTP layer
# ---------------------------------------------------------------------------

class FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


class ScriptedClient:
    """client.post() plays back outcomes in order: an Exception instance is
    raised, anything else is returned as the response JSON."""

    def __init__(self, outcomes):
        self._outcomes = list(outcomes)
        self.calls = 0

    async def post(self, url, json=None):
        self.calls += 1
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return FakeResponse(outcome)


def search_ok(origin="AER", destination="TAS", price=150.0):
    """Minimal /availability/search body with one direct Base fare."""
    return {
        "success": True,
        "result": {"journeySegDTOs": [{"journeySegDTOs": [{
            "fareProductDetails": [{
                "fareProduct": "P1",
                "amount": price,
                "fareProductPQ": {
                    "baseFares": [{"segmentCode": f"{origin}-{destination}"}],
                },
            }],
        }]}]},
    }


def availability_ok():
    return {
        "success": True,
        "result": {"onds": [{"months": [{
            "yearMonth": "2026-08",
            "avlDateWithLowestFare": {"5": 120.0},
            "dateAvailability": {"FlightAvailable": [5, 9]},
        }]}]},
    }


# ---------------------------------------------------------------------------
# Row builders
# ---------------------------------------------------------------------------

def make_direct_rows(n=3, base=100.0, start=date(2026, 9, 1)):
    rows = []
    for i in range(n):
        d = start + timedelta(days=i)
        rows.append({
            "date": d,
            "weekday": d.isoweekday(),
            "price_outbound": base + i,
            "price_inbound": base + 10 + i,
            "price_outbound_optimal": base + 20 + i,
            "price_inbound_optimal": None,
            "days_to_departure": 30 + i,
        })
    return rows


def make_transit_rows(n=2, base=200.0, start=date(2026, 9, 1)):
    rows = []
    for i in range(n):
        d = start + timedelta(days=i)
        rows.append({
            "flight_date": d,
            "flight_date_leg2": d,
            "weekday": d.isoweekday(),
            "via": "TAS",
            "transfer_minutes": 90,
            "transfer_str": "1h:30m",
            "dep_time_leg1": "08:15",
            "dep_time_leg2": "14:40",
            "price_base": base + i,
            "price_optimal": base + 30 + i,
            "seg1_code": "GGG-TAS", "seg1_flight": "C6 123",
            "seg1_fareclass": "W|Wbase", "seg1_amount": 50.0,
            "seg2_code": "TAS-HHH", "seg2_flight": "C6 456",
            "seg2_fareclass": "W|Wbase", "seg2_amount": 60.0,
            "days_to_departure": 30 + i,
        })
    return rows


# ---------------------------------------------------------------------------
# 1. Retry / success:false behaviour
# ---------------------------------------------------------------------------

def test_date_fares_retries_connect_timeout_then_succeeds():
    client = ScriptedClient([httpx.ConnectTimeout("boom"), search_ok()])
    fares = asyncio.run(api_client.get_date_fares(client, "AER", "TAS", "01/09/2026"))
    assert fares == {"base": 150.0, "optimal": None, "comfort": None}
    assert client.calls == 2


def test_date_fares_retries_success_false_then_succeeds():
    client = ScriptedClient([{"success": False}, search_ok()])
    fares = asyncio.run(api_client.get_date_fares(client, "AER", "TAS", "01/09/2026"))
    assert fares["base"] == 150.0
    assert client.calls == 2


def test_date_fares_raises_after_persistent_success_false():
    client = ScriptedClient([{"success": False}] * api_client.MAX_REQUEST_ATTEMPTS)
    with pytest.raises(api_client.ApiRequestError, match="success=false"):
        asyncio.run(api_client.get_date_fares(client, "AER", "TAS", "01/09/2026"))
    assert client.calls == api_client.MAX_REQUEST_ATTEMPTS


def test_date_fares_no_direct_flight_is_not_an_error():
    # success:true with no journeys is the API's explicit "nothing flies" —
    # must return all-None WITHOUT retrying or raising.
    client = ScriptedClient([{"success": True, "result": {}}])
    fares = asyncio.run(api_client.get_date_fares(client, "AER", "TAS", "01/09/2026"))
    assert fares == {"base": None, "optimal": None, "comfort": None}
    assert client.calls == 1


def test_month_availability_raises_after_persistent_success_false():
    client = ScriptedClient([{"success": False}] * api_client.MAX_REQUEST_ATTEMPTS)
    with pytest.raises(api_client.ApiRequestError):
        asyncio.run(api_client.get_month_availability(client, "AER", "TAS", ["2026-08"]))


def test_month_availability_raises_on_missing_onds():
    client = ScriptedClient([{"success": True, "result": {"onds": []}}])
    with pytest.raises(api_client.ApiRequestError, match="no onds"):
        asyncio.run(api_client.get_month_availability(client, "AER", "TAS", ["2026-08"]))


def test_month_availability_parses_days():
    client = ScriptedClient([availability_ok()])
    avail = asyncio.run(api_client.get_month_availability(client, "AER", "TAS", ["2026-08"]))
    assert avail == {date(2026, 8, 5): 120.0, date(2026, 8, 9): None}


def test_transit_itinerary_raises_after_persistent_success_false():
    client = ScriptedClient([{"success": False}] * api_client.MAX_REQUEST_ATTEMPTS)
    with pytest.raises(api_client.ApiRequestError):
        asyncio.run(api_client.get_transit_itinerary(client, "GGG", "HHH", "01/09/2026"))


def test_transit_itinerary_none_when_no_connection():
    client = ScriptedClient([
        {"success": True, "result": {"journeySegDTOs": [{"journeySegDTOs": []}]}},
    ])
    itin = asyncio.run(api_client.get_transit_itinerary(client, "GGG", "HHH", "01/09/2026"))
    assert itin is None
    assert client.calls == 1


# ---------------------------------------------------------------------------
# 2. Atomic persistence
# ---------------------------------------------------------------------------

def test_save_route_result_writes_all_three_tables(db):
    storage.save_route_result("AAA", "BBB", make_direct_rows(), NEW_TS)

    assert len(storage.get_route_rows("AAA", "BBB")) == 3
    assert q("SELECT COUNT(*) FROM price_history WHERE collected_at = ?", NEW_TS)[0][0] == 3
    snaps = storage.get_snapshot_history("AAA", "BBB")
    assert len(snaps) == 1
    assert snaps[0]["date_count"] == 3
    assert snaps[0]["days_with_flights"] == 3


def test_failed_save_rolls_back_and_keeps_previous_data(db, monkeypatch):
    storage.save_route_result("AAA", "BBB", make_direct_rows(base=100.0), OLD_TS)

    def boom(conn, origin, destination, collected_at):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(storage, "_record_snapshot", boom)
    with pytest.raises(sqlite3.OperationalError):
        storage.save_route_result("AAA", "BBB", make_direct_rows(base=999.0), NEW_TS)

    # Everything from the failed save rolled back; the old collection is intact.
    assert q("SELECT DISTINCT collected_at FROM prices") == [(OLD_TS,)]
    assert q("SELECT price_outbound FROM prices WHERE flight_date = '2026-09-01'") == [(100.0,)]
    assert q("SELECT COUNT(*) FROM price_history WHERE collected_at = ?", NEW_TS)[0][0] == 0
    assert q("SELECT COUNT(*) FROM route_price_snapshots WHERE collected_at = ?", NEW_TS)[0][0] == 0


def test_transit_rows_roundtrip_departure_times(db):
    storage.save_transit_route_result("GGG", "HHH", make_transit_rows(), NEW_TS)
    back = storage.get_transit_route_rows("GGG", "HHH")
    assert [(r["dep_time_leg1"], r["dep_time_leg2"]) for r in back] == [("08:15", "14:40")] * 2


def test_init_db_migrates_old_transit_schema(tmp_path, monkeypatch):
    # A DB created before the departure-time columns must gain them in place,
    # keeping its rows (which then read back as NULL times).
    monkeypatch.setattr(storage, "DB_PATH", str(tmp_path / "old.db"))
    conn = sqlite3.connect(storage.DB_PATH)
    conn.execute("""CREATE TABLE transit_prices (
        origin TEXT NOT NULL, destination TEXT NOT NULL, via TEXT,
        flight_date TEXT NOT NULL, flight_date_leg2 TEXT, weekday INTEGER,
        transfer_minutes INTEGER, transfer_str TEXT,
        price_base REAL, price_optimal REAL,
        seg1_code TEXT, seg1_flight TEXT, seg1_fareclass TEXT, seg1_amount REAL,
        seg2_code TEXT, seg2_flight TEXT, seg2_fareclass TEXT, seg2_amount REAL,
        days_to_departure INTEGER, collected_at TEXT,
        PRIMARY KEY (origin, destination, flight_date))""")
    conn.execute(
        "INSERT INTO transit_prices (origin, destination, via, flight_date, price_base)"
        " VALUES ('GGG', 'HHH', 'TAS', '2026-09-01', 200.0)")
    conn.commit()
    conn.close()

    storage.init_db()

    rows = storage.get_transit_route_rows("GGG", "HHH")
    assert len(rows) == 1
    assert rows[0]["price_base"] == 200.0
    assert rows[0]["dep_time_leg1"] is None
    assert rows[0]["dep_time_leg2"] is None


def test_failed_transit_save_rolls_back(db, monkeypatch):
    storage.save_transit_route_result("GGG", "HHH", make_transit_rows(), OLD_TS)
    assert storage.count_transit_rows("GGG", "HHH") == 2

    def boom(conn, origin, destination, collected_at):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(storage, "_record_transit_snapshot", boom)
    with pytest.raises(sqlite3.OperationalError):
        storage.save_transit_route_result("GGG", "HHH", make_transit_rows(base=999.0), NEW_TS)

    assert q("SELECT DISTINCT collected_at FROM transit_prices") == [(OLD_TS,)]
    assert q("SELECT price_base FROM transit_prices WHERE flight_date = '2026-09-01'") == [(200.0,)]
    assert q("SELECT COUNT(*) FROM transit_price_history WHERE collected_at = ?", NEW_TS)[0][0] == 0
    assert q("SELECT COUNT(*) FROM transit_route_snapshots WHERE collected_at = ?", NEW_TS)[0][0] == 0


# ---------------------------------------------------------------------------
# 3. Batch behaviour: failed saves surface, empty transit scrapes don't erase
# ---------------------------------------------------------------------------

@pytest.fixture
def batch_env(db, tmp_path, monkeypatch):
    routes_path = tmp_path / "routes.json"
    routes_path.write_text(json.dumps([
        {"origin": "AAA", "destination": "BBB"},
        {"origin": "CCC", "destination": "DDD"},
        {"origin": "EEE", "destination": "FFF"},
    ]), encoding="utf-8")
    transit_path = tmp_path / "transit_routes.json"
    transit_path.write_text("[]", encoding="utf-8")
    monkeypatch.setattr(batch_runner, "ROUTES_PATH", str(routes_path))
    monkeypatch.setattr(batch_runner, "TRANSIT_ROUTES_PATH", str(transit_path))

    class FakeSession:
        async def aclose(self):
            pass

    async def fake_bootstrap(max_attempts=3):
        return FakeSession()

    monkeypatch.setattr(batch_runner, "bootstrap_session", fake_bootstrap)
    return {"routes_path": routes_path, "transit_path": transit_path}


def install_direct_results(monkeypatch, outcomes):
    async def fake_scrape_many_routes(client, pairs, date_from, date_to,
                                      progress_cb=None, max_concurrent=4,
                                      on_route_done=None):
        results = {}
        for o, d in pairs:
            result = outcomes[(o, d)]
            results[(o, d)] = result
            if on_route_done:
                on_route_done(o, d, result)
        return results

    monkeypatch.setattr(batch_runner, "scrape_many_routes", fake_scrape_many_routes)


def install_transit_results(monkeypatch, outcomes):
    async def fake_scrape_many_transit_routes(client, pairs, date_from, date_to,
                                              progress_cb=None, max_concurrent=4,
                                              on_route_done=None):
        results = {}
        for o, d in pairs:
            result = outcomes[(o, d)]
            results[(o, d)] = result
            if on_route_done:
                on_route_done(o, d, result)
        return results

    monkeypatch.setattr(batch_runner, "scrape_many_transit_routes",
                        fake_scrape_many_transit_routes)


def test_batch_surfaces_scrape_error_and_save_failure(batch_env, monkeypatch):
    install_direct_results(monkeypatch, {
        ("AAA", "BBB"): {"rows": make_direct_rows()},
        ("CCC", "DDD"): {"error": "ConnectTimeout"},
        ("EEE", "FFF"): {"rows": make_direct_rows()},
    })

    real_save = storage.save_route_result

    def flaky_save(origin, destination, rows, collected_at):
        if origin == "EEE":
            raise sqlite3.OperationalError("database is locked")
        real_save(origin, destination, rows, collected_at)

    monkeypatch.setattr(storage, "save_route_result", flaky_save)

    result = asyncio.run(batch_runner.run_batch())

    assert result["ok"] == 1
    assert result["failed"] == [
        "CCC-DDD: ConnectTimeout",
        "EEE-FFF: save failed: OperationalError: database is locked",
    ]
    # The good route landed, the failed-save route stored nothing.
    assert len(storage.get_route_rows("AAA", "BBB")) == 3
    assert storage.get_route_rows("EEE", "FFF") == []
    # The summary state matches (this is what the admin dashboard renders).
    assert storage.get_state("last_batch_ok") == "1"
    assert storage.get_state("last_batch_status") == "done"
    assert json.loads(storage.get_state("last_batch_failed")) == result["failed"]


def test_empty_transit_scrape_keeps_previous_rows(batch_env, monkeypatch):
    batch_env["routes_path"].write_text(
        json.dumps([{"origin": "AAA", "destination": "BBB"}]), encoding="utf-8")
    batch_env["transit_path"].write_text(
        json.dumps([{"origin": "GGG", "destination": "HHH"}]), encoding="utf-8")
    storage.save_transit_route_result("GGG", "HHH", make_transit_rows(), OLD_TS)

    install_direct_results(monkeypatch, {("AAA", "BBB"): {"rows": make_direct_rows()}})
    install_transit_results(monkeypatch, {("GGG", "HHH"): {"rows": []}})

    result = asyncio.run(batch_runner.run_batch())

    assert result["ok"] == 1
    assert result["failed"] == [
        "transit GGG-HHH: no itineraries returned — kept previous data",
    ]
    # The old itineraries survived untouched.
    assert storage.count_transit_rows("GGG", "HHH") == 2
    assert q("SELECT DISTINCT collected_at FROM transit_prices") == [(OLD_TS,)]


def test_empty_transit_scrape_without_previous_data_saves_normally(batch_env, monkeypatch):
    batch_env["routes_path"].write_text(
        json.dumps([{"origin": "AAA", "destination": "BBB"}]), encoding="utf-8")
    batch_env["transit_path"].write_text(
        json.dumps([{"origin": "III", "destination": "JJJ"}]), encoding="utf-8")

    install_direct_results(monkeypatch, {("AAA", "BBB"): {"rows": make_direct_rows()}})
    install_transit_results(monkeypatch, {("III", "JJJ"): {"rows": []}})

    result = asyncio.run(batch_runner.run_batch())

    # Nothing to protect — an empty result on a route that never had data
    # counts as a normal (empty) collection, not a failure.
    assert result["ok"] == 2
    assert result["failed"] == []
    assert storage.count_transit_rows("III", "JJJ") == 0
    assert q("SELECT date_count FROM transit_route_snapshots WHERE origin = 'III'") == [(0,)]
