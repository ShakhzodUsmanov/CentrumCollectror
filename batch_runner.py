import asyncio
import json
import os
import threading
from datetime import datetime, timedelta

import storage
from api_client import bootstrap_session, scrape_many_routes, scrape_many_transit_routes
from paths import APP_DIR

ROUTES_PATH = os.path.join(APP_DIR, "routes.json")
# Curated connecting routes (origin → hub → destination). DIRECTIONAL entries —
# unlike routes.json, where one pair covers both directions. The hub is not
# stored: it is detected per date from the itinerary's segments (TAS or NCU).
TRANSIT_ROUTES_PATH = os.path.join(APP_DIR, "transit_routes.json")

# Collection horizon: ~1 year ahead by default
DEFAULT_DAYS_AHEAD = 365

# Автосбор пока отключён: сбор запускается только вручную из админки
# («⚡ Run now»). Чтобы вернуть расписание — запустить с AUTO_COLLECT=1.
AUTO_COLLECT = os.environ.get("AUTO_COLLECT", "0") == "1"

# Guards against two batches running at once (scheduler + "run now" button)
_batch_lock = threading.Lock()


def load_routes():
    if not os.path.exists(ROUTES_PATH):
        return []
    with open(ROUTES_PATH, encoding="utf-8") as f:
        return json.load(f)


def load_transit_routes():
    if not os.path.exists(TRANSIT_ROUTES_PATH):
        return []
    with open(TRANSIT_ROUTES_PATH, encoding="utf-8") as f:
        return json.load(f)


def save_transit_routes(routes):
    with open(TRANSIT_ROUTES_PATH, "w", encoding="utf-8") as f:
        json.dump(routes, f, ensure_ascii=False, indent=1)


def is_batch_running():
    return storage.get_state("batch_running", "0") == "1"


async def run_batch(date_from=None, date_to=None, progress_cb=None):
    """
    Collect prices for every route in routes.json on one shared session.
    Each route's fresh rows REPLACE its previous data in the DB.
    """
    routes = load_routes()
    if not routes:
        raise RuntimeError("routes.json is empty — add directions to it first")

    today = datetime.now().date()
    date_from = date_from or (today + timedelta(days=1))
    date_to = date_to or (today + timedelta(days=DEFAULT_DAYS_AHEAD))

    storage.set_state("batch_running", "1")
    storage.set_state("last_batch_started", datetime.now().isoformat(timespec="seconds"))
    storage.set_state("last_batch_status", "running")

    try:
        collected_at = datetime.now().isoformat(timespec="seconds")
        ok_count = [0]
        failed = []

        def on_route_done(origin, destination, result):
            # Fires as soon as EACH route finishes — saved immediately so a
            # crash/kill partway through the batch doesn't lose completed work.
            if "rows" not in result:
                failed.append(f"{origin}-{destination}: {result['error']}")
                return
            try:
                # Current prices + history + snapshot land in one transaction.
                storage.save_route_result(origin, destination, result["rows"], collected_at)
            except Exception as e:
                # The transaction rolled back, so the route's previous data is
                # intact — but the batch must SAY the save failed, not look
                # fully successful with one route quietly skipped.
                failed.append(f"{origin}-{destination}: save failed: "
                              f"{type(e).__name__}: {e}")
                return
            ok_count[0] += 1

        client = await bootstrap_session()
        try:
            pairs = [(r["origin"], r["destination"]) for r in routes]
            await scrape_many_routes(
                client, pairs, date_from, date_to, progress_cb,
                on_route_done=on_route_done,
            )

            # Connecting (transit) routes ride the same bootstrapped session —
            # one Cloudflare pass per batch. A transit-wide failure must not
            # undo the already-persisted direct results, hence the try/except.
            transit_routes = load_transit_routes()
            if transit_routes:
                def on_transit_route_done(origin, destination, result):
                    if "rows" not in result:
                        failed.append(f"transit {origin}-{destination}: {result['error']}")
                        return
                    if not result["rows"] and storage.count_transit_rows(origin, destination):
                        # Never let a single empty scrape erase a direction that
                        # used to offer connections — schedules do change, but so
                        # does API mood. Keep the old rows and flag it; if the
                        # route is truly gone, remove it from transit_routes.json.
                        failed.append(f"transit {origin}-{destination}: "
                                      "no itineraries returned — kept previous data")
                        return
                    try:
                        storage.save_transit_route_result(
                            origin, destination, result["rows"], collected_at)
                    except Exception as e:
                        failed.append(f"transit {origin}-{destination}: save failed: "
                                      f"{type(e).__name__}: {e}")
                        return
                    ok_count[0] += 1

                try:
                    await scrape_many_transit_routes(
                        client,
                        [(r["origin"], r["destination"]) for r in transit_routes],
                        date_from, date_to, progress_cb,
                        on_route_done=on_transit_route_done,
                    )
                except Exception as e:
                    failed.append(f"transit block: {e}")
        finally:
            await client.aclose()

        # Drop any reverse-orientation rows left behind by a past routes.json
        # reorder — otherwise they linger forever as a stale-mirror hazard for
        # any_order lookups (see storage.purge_orphaned_mirrors's docstring).
        try:
            storage.purge_orphaned_mirrors(routes)
        except Exception as e:
            print(f"[batch] purge_orphaned_mirrors failed (non-fatal): {e}")

        # Keep the (OneDrive-synced) history bounded once all routes are saved.
        try:
            storage.prune_history()
        except Exception as e:
            print(f"[batch] prune_history failed (non-fatal): {e}")

        ok = ok_count[0]
        storage.set_state("last_batch_finished", datetime.now().isoformat(timespec="seconds"))
        storage.set_state("last_batch_status", "done")
        storage.set_state("last_batch_ok", str(ok))
        storage.set_state("last_batch_failed", json.dumps(failed, ensure_ascii=False))
        return {"ok": ok, "failed": failed}
    except Exception as e:
        storage.set_state("last_batch_status", f"error: {e}")
        raise
    finally:
        storage.set_state("batch_running", "0")


def run_batch_sync(date_from=None, date_to=None):
    """Blocking wrapper for scheduler / background threads."""
    if not _batch_lock.acquire(blocking=False):
        return None  # another batch is already in flight
    try:
        return asyncio.run(run_batch(date_from, date_to))
    finally:
        _batch_lock.release()


def scheduled_batch():
    """Entry point for APScheduler: respects the admin pause flag."""
    if storage.get_state("collection_paused", "0") == "1":
        print("[batch] Collection paused — skipping scheduled run")
        return
    print("[batch] Scheduled collection started")
    result = run_batch_sync()
    if result is None:
        print("[batch] Skipped: previous collection still running")
    else:
        print(f"[batch] Done: {result['ok']} routes, errors: {len(result['failed'])}")
