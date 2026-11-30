import asyncio
import json
import os
import secrets
import sys
import threading
import webbrowser
from datetime import datetime
from flask import (Flask, request, jsonify, Response, send_file,
                   send_from_directory, session, redirect, render_template)
import io

from apscheduler.schedulers.background import BackgroundScheduler

import batch_runner
import storage
import stats
from admin import admin_bp
from airports import AIRPORTS
from russia_proxy import russia_bp
from api_client import scrape_prices_api
from paths import RESOURCE_DIR
from excel_export import build_excel, build_transit_excel

# How often the scheduled batch collects all routes
COLLECTION_INTERVAL_HOURS = 1

REACT_DIST = os.path.join(RESOURCE_DIR, "static_dist")
TEMPLATES_DIR = os.path.join(RESOURCE_DIR, "templates")

app = Flask(__name__, static_folder=REACT_DIST, static_url_path="",
            template_folder=TEMPLATES_DIR)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", secrets.token_hex(32))
app.register_blueprint(admin_bp)
app.register_blueprint(russia_bp)

# When SITE_PASSWORD is set (public/tunnel mode), the WHOLE site is behind a
# shared login — nobody sees anything until they enter it. Left unset for the
# personal localhost mode (start.bat), so there's no gate there.
SITE_PASSWORD = os.environ.get("SITE_PASSWORD", "")


@app.before_request
def require_site_login():
    if not SITE_PASSWORD:
        return  # gate disabled (personal/local mode)
    if session.get("site"):
        return  # already logged in
    # The login page (and its POST) must stay reachable while everything else
    # is gated; its HTML is self-contained so no other assets need an exception.
    if request.path == "/login":
        return
    return redirect("/login")


@app.route("/login", methods=["GET", "POST"])
def site_login():
    error = None
    if request.method == "POST":
        if request.form.get("password", "") == SITE_PASSWORD:
            session["site"] = True
            return redirect("/")
        error = "Incorrect password"
    return render_template("site_login.html", error=error)


storage.init_db()

# In-memory job storage (keyed by job_id)
_jobs = {}


def run_scraper(job_id, origin, destination, date_from, date_to):
    """Run scraper in a background thread, posting progress to _jobs[job_id]."""
    _jobs[job_id] = {"status": "running", "events": [], "rows": None, "error": None}

    def progress_cb(event):
        _jobs[job_id]["events"].append(event)

    try:
        rows = asyncio.run(scrape_prices_api(origin, destination, date_from, date_to, progress_cb))
        _jobs[job_id]["rows"] = rows
        _jobs[job_id]["status"] = "done"
        _jobs[job_id]["events"].append({"status": "done", "rows": len(rows)})
    except Exception as e:
        _jobs[job_id]["status"] = "error"
        _jobs[job_id]["error"] = str(e)
        _jobs[job_id]["events"].append({"status": "error", "message": str(e)})


@app.route("/")
def index():
    return send_from_directory(REACT_DIST, "index.html")


@app.route("/api/airports")
def api_airports():
    return jsonify(AIRPORTS)


@app.route("/api/search", methods=["POST"])
def api_search():
    data = request.json
    origin = data.get("origin", "").upper().strip()
    destination = data.get("destination", "").upper().strip()
    date_from = data.get("date_from", "")
    date_to = data.get("date_to", "")

    if not all([origin, destination, date_from, date_to]):
        return jsonify({"error": "Please fill in all fields"}), 400

    try:
        datetime.strptime(date_from, "%Y-%m-%d")
        datetime.strptime(date_to, "%Y-%m-%d")
    except ValueError:
        return jsonify({"error": "Invalid date format"}), 400

    job_id = f"{origin}-{destination}-{date_from}-{date_to}-{int(datetime.now().timestamp())}"
    thread = threading.Thread(
        target=run_scraper,
        args=(job_id, origin, destination, date_from, date_to),
        daemon=True,
    )
    thread.start()
    return jsonify({"job_id": job_id})


@app.route("/api/progress/<job_id>")
def api_progress(job_id):
    """Server-Sent Events stream for scraping progress."""
    def generate():
        last_idx = 0
        while True:
            job = _jobs.get(job_id)
            if not job:
                yield f"data: {json.dumps({'status': 'not_found'})}\n\n"
                break

            events = job["events"]
            while last_idx < len(events):
                evt = events[last_idx]
                yield f"data: {json.dumps(evt)}\n\n"
                last_idx += 1

            if job["status"] in ("done", "error"):
                break

            import time
            time.sleep(0.5)

    return Response(generate(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.route("/api/results/<job_id>")
def api_results(job_id):
    """Return scraped data as JSON."""
    job = _jobs.get(job_id)
    if not job:
        return jsonify({"error": "Job not found"}), 404
    if job["status"] == "error":
        return jsonify({"error": job["error"]}), 500
    if job["status"] != "done":
        return jsonify({"error": "Still running"}), 202

    rows = job["rows"] or []
    serializable = []
    for r in rows:
        serializable.append({
            "date": r["date"].isoformat(),
            "weekday": r["weekday"],
            "price_outbound": r.get("price_outbound"),
            "price_inbound": r.get("price_inbound"),
            "price_outbound_optimal": r.get("price_outbound_optimal"),
            "price_inbound_optimal": r.get("price_inbound_optimal"),
            "days_to_departure": r.get("days_to_departure"),
        })
    return jsonify({"rows": serializable})


@app.route("/api/export/<job_id>")
def api_export(job_id):
    """Download Excel file for completed job."""
    job = _jobs.get(job_id)
    if not job or job["status"] != "done":
        return jsonify({"error": "Job not ready"}), 404

    rows = job["rows"] or []

    # Recover origin/destination from job_id (format: ORG-DST-from-to-ts)
    parts = job_id.split("-")
    origin = parts[0] if parts else "???"
    destination = parts[1] if len(parts) > 1 else "???"

    xlsx_bytes = build_excel(rows, origin, destination)
    return send_file(
        io.BytesIO(xlsx_bytes),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=f"centrum_air_{origin}_{destination}.xlsx",
    )


@app.route("/api/stored/routes")
def api_stored_routes():
    """Routes that have collected data in the DB — for the quick-view dropdown."""
    return jsonify({"routes": storage.get_routes_status()})


@app.route("/api/stored/data/<origin>/<destination>")
def api_stored_data(origin, destination):
    """Instant table data from the DB (no scraping). Order-agnostic."""
    rows, origin, destination = storage.get_route_rows_any_order(
        origin.upper(), destination.upper()
    )
    if not rows:
        return jsonify({"error": "No collected data for this route"}), 404
    serializable = [{
        "date": r["date"].isoformat(),
        "weekday": r["weekday"],
        "price_outbound": r["price_outbound"],
        "price_inbound": r["price_inbound"],
        "price_outbound_optimal": r["price_outbound_optimal"],
        "price_inbound_optimal": r["price_inbound_optimal"],
        "days_to_departure": r["days_to_departure"],
    } for r in rows]
    return jsonify({
        "rows": serializable,
        "collected_at": rows[0].get("collected_at"),
        "origin": origin,
        "destination": destination,
    })


@app.route("/api/stored/export/<origin>/<destination>")
def api_stored_export(origin, destination):
    """Excel for one route straight from the DB. Order-agnostic."""
    rows, origin, destination = storage.get_route_rows_any_order(
        origin.upper(), destination.upper()
    )
    if not rows:
        return jsonify({"error": "No collected data"}), 404
    collected = rows[0].get("collected_at")
    try:
        collection_date = datetime.fromisoformat(collected).date() if collected else None
    except (ValueError, TypeError):
        collection_date = None
    xlsx_bytes = build_excel(rows, origin, destination, collection_date)
    return send_file(
        io.BytesIO(xlsx_bytes),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=f"centrum_air_{origin}_{destination}.xlsx",
    )


@app.route("/api/stats/overview")
def api_stats_overview():
    """Dashboard: totals, per-route stats, and movers (up/down since last collection)."""
    return jsonify(stats.build_overview())


@app.route("/api/stats/route/<origin>/<destination>")
def api_stats_route(origin, destination):
    """Full statistics for one route: summary + chart series. Order-agnostic."""
    detail = stats.build_route_detail(origin, destination)
    if detail is None:
        return jsonify({"error": "No collected data for this route"}), 404
    return jsonify(detail)


# ── Connecting (transit) routes — directional origin → hub → destination ────

@app.route("/api/transit/routes")
def api_transit_routes():
    """Transit routes that have collected data in the DB."""
    return jsonify({"routes": storage.get_transit_routes_status()})


@app.route("/api/transit/data/<origin>/<destination>")
def api_transit_data(origin, destination):
    """Itinerary rows for one transit direction (leg dates, hub, transfer,
    prices, per-leg tariffs). Directional — no order swap."""
    origin, destination = origin.upper(), destination.upper()
    rows = storage.get_transit_route_rows(origin, destination)
    if not rows:
        return jsonify({"error": "No collected data for this route"}), 404
    stats.add_ow_comparison(origin, destination, rows)
    return jsonify({
        "rows": [stats.serialize_transit_row(r) for r in rows],
        "collected_at": rows[0].get("collected_at"),
        "origin": origin,
        "destination": destination,
        "via": rows[0].get("via"),
    })


@app.route("/api/transit/export/<origin>/<destination>")
def api_transit_export(origin, destination):
    """Excel for one transit direction straight from the DB."""
    origin, destination = origin.upper(), destination.upper()
    rows = storage.get_transit_route_rows(origin, destination)
    if not rows:
        return jsonify({"error": "No collected data"}), 404
    stats.add_ow_comparison(origin, destination, rows)
    collected = rows[0].get("collected_at")
    try:
        collection_date = datetime.fromisoformat(collected).date() if collected else None
    except (ValueError, TypeError):
        collection_date = None
    xlsx_bytes = build_transit_excel(rows, origin, destination, collection_date)
    return send_file(
        io.BytesIO(xlsx_bytes),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=f"centrum_air_transit_{origin}_{destination}.xlsx",
    )


@app.route("/api/stats/transit/overview")
def api_stats_transit_overview():
    """Connecting-routes dashboard: totals + per-route aggregates."""
    return jsonify(stats.build_transit_overview())


@app.route("/api/stats/transit/route/<origin>/<destination>")
def api_stats_transit_route(origin, destination):
    """Full statistics for one transit direction."""
    detail = stats.build_transit_route_detail(origin, destination)
    if detail is None:
        return jsonify({"error": "No collected data for this route"}), 404
    return jsonify(detail)


def start_scheduler():
    scheduler = BackgroundScheduler()
    scheduler.add_job(
        batch_runner.scheduled_batch,
        "interval",
        hours=COLLECTION_INTERVAL_HOURS,
        id="price_collection",
        max_instances=1,
    )
    scheduler.start()
    print(f"[scheduler] Auto-collection every {COLLECTION_INTERVAL_HOURS}h. "
          f"Paused: {'YES' if storage.get_state('collection_paused', '0') == '1' else 'no'}")
    return scheduler


if __name__ == "__main__":
    if batch_runner.AUTO_COLLECT:
        start_scheduler()
    else:
        print("[scheduler] Auto-collection DISABLED — only manual runs from "
              "the admin panel. Set AUTO_COLLECT=1 to re-enable.")
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"
    port = int(os.environ.get("PORT", "5000"))
    # HOST=0.0.0.0 exposes the server to the whole LAN (used by start-lan.bat so
    # colleagues can reach it). Default 127.0.0.1 keeps personal/exe use local-only.
    host = os.environ.get("HOST", "127.0.0.1")

    # Auto-open the site in the default browser once the server is up.
    # Suppressed with --no-browser (used by the admin-panel self-restart so a
    # restart doesn't pop an extra tab, and by start-lan.bat).
    if "--no-browser" not in sys.argv:
        threading.Timer(1.5, lambda: webbrowser.open(f"http://localhost:{port}")).start()

    # Prefer waitress (production WSGI, handles concurrent colleagues well and
    # drops the "development server" warning). Fall back to Flask's dev server
    # if waitress isn't installed so nothing breaks. debug mode forces the dev
    # server since waitress has no reloader/debugger.
    try:
        if debug:
            raise ImportError
        from waitress import serve
        print(f"[server] waitress on http://{host}:{port} (threads=8)")
        serve(app, host=host, port=port, threads=8)
    except ImportError:
        # use_reloader=False обязательно: reloader плодит дочерний процесс и ломает
        # перезапуск из админки (os.execv), а также дублирует планировщик
        app.run(debug=debug, host=host, port=port, threaded=True, use_reloader=False)
