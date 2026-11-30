"""Proxy to the local price_monitor app (Russian routes competitor analytics).

price_monitor (C:\\RussianRoutes\\price_monitor) scrapes Aviasales twice a day
and compares Centrum Air (C6) against competitors on Russian routes. It stays
bound to 127.0.0.1 and is never exposed; this blueprint is the only way the
site reaches it (server-to-server, X-API-Key auth), so the browser never
talks to price_monitor and the key never leaves the backend.

Read-only by design: only the 4 GET analytics endpoints are forwarded. The
paid POST /api/run is deliberately NOT exposed — collection is scheduled on
the price_monitor side (14:45 / 20:45) and managed from its own admin page.
"""
import os
import time

import requests
from flask import Blueprint, jsonify, request

russia_bp = Blueprint("russia", __name__, url_prefix="/api/russia")

PRICE_MONITOR_URL = os.environ.get(
    "PRICE_MONITOR_URL", "http://127.0.0.1:5057").rstrip("/")
PRICE_MONITOR_API_KEY = os.environ.get("PRICE_MONITOR_API_KEY", "").strip()
TIMEOUT = 15       # answers come from SQLite, normally well under a second
CACHE_TTL = 120    # data changes twice a day; TTL only keeps the tab snappy

# (path, sorted params) -> (expires_at, payload). Only 200s are cached, so an
# offline monitor is retried on every request and recovery is instant.
_cache = {}


def _fetch(path, params=None):
    """GET from price_monitor; returns (http_status, json_payload).

    price_monitor's 400/404 bodies are HTML (Flask abort) and only 401/409
    are JSON — so decisions are made on the status code, never by parsing
    error bodies.
    """
    key = (path, tuple(sorted((params or {}).items())))
    hit = _cache.get(key)
    if hit and hit[0] > time.time():
        return 200, hit[1]

    headers = {}
    if PRICE_MONITOR_API_KEY:
        headers["X-API-Key"] = PRICE_MONITOR_API_KEY
    try:
        resp = requests.get(f"{PRICE_MONITOR_URL}{path}", params=params or {},
                            headers=headers, timeout=TIMEOUT)
    except requests.RequestException:
        return 502, {"error": "Price monitor is offline", "offline": True}

    if resp.status_code == 200:
        try:
            payload = resp.json()
        except ValueError:
            return 502, {"error": "Price monitor returned invalid data",
                         "offline": False}
        _cache[key] = (time.time() + CACHE_TTL, payload)
        return 200, payload
    if resp.status_code == 401:
        return 502, {"error": "Price monitor rejected the API key - check "
                              "PRICE_MONITOR_API_KEY on both sides",
                     "offline": False}
    if resp.status_code == 404:
        return 404, {"error": "No data for this route/run"}
    if resp.status_code == 400:
        return 400, {"error": "Bad request to price monitor"}
    return 502, {"error": f"Price monitor error {resp.status_code}",
                 "offline": False}


def _pass_params(*names):
    """Whitelist forwarding: only named query params reach price_monitor."""
    return {n: request.args[n] for n in names if request.args.get(n)}


def _valid_route(route):
    return (len(route) == 7 and route[3] == "-"
            and route[:3].isalpha() and route[4:].isalpha())


FARES = ("min", "baggage")


def _fare_or_400():
    """?fare=min|baggage, defaulting to min; anything else -> None (caller 400s)."""
    fare = (request.args.get("fare") or "min").strip().lower()
    return fare if fare in FARES else None


@russia_bp.route("/runs")
def api_runs():
    status, data = _fetch("/api/runs")
    return jsonify(data), status


@russia_bp.route("/dashboard")
def api_dashboard():
    fare = _fare_or_400()
    if fare is None:
        return jsonify({"error": "fare must be 'min' or 'baggage'"}), 400
    params = _pass_params("run_id")
    params["fare"] = fare
    status, data = _fetch("/api/dashboard", params)
    return jsonify(data), status


@russia_bp.route("/route/<route>")
def api_route(route):
    route = route.upper()
    if not _valid_route(route):
        return jsonify({"error": "Route must look like TAS-MOW"}), 400
    fare = _fare_or_400()
    if fare is None:
        return jsonify({"error": "fare must be 'min' or 'baggage'"}), 400
    params = _pass_params("run_id")
    params["fare"] = fare
    status, data = _fetch(f"/api/route/{route}", params)
    return jsonify(data), status


@russia_bp.route("/history/<route>")
def api_history(route):
    route = route.upper()
    if not _valid_route(route):
        return jsonify({"error": "Route must look like TAS-MOW"}), 400
    fare = _fare_or_400()
    if fare is None:
        return jsonify({"error": "fare must be 'min' or 'baggage'"}), 400
    params = _pass_params("departure")
    params["fare"] = fare
    status, data = _fetch(f"/api/history/{route}", params)
    return jsonify(data), status
