import io
import json
import os
import subprocess
import sys
import threading
from datetime import date, datetime
from functools import wraps

from flask import (Blueprint, redirect, render_template, request, send_file,
                   session, url_for)

import batch_runner
import stats
import storage
from excel_export import build_excel, build_excel_multi, build_transit_excel_multi

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")

ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")
if "ADMIN_PASSWORD" not in os.environ:
    print("[admin] WARNING: using default admin password 'admin123'. "
          "Set the ADMIN_PASSWORD environment variable before deploying to a server!")


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("admin"):
            return redirect(url_for("admin.login"))
        return view(*args, **kwargs)
    return wrapped


@admin_bp.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        if request.form.get("password", "") == ADMIN_PASSWORD:
            session["admin"] = True
            return redirect(url_for("admin.dashboard"))
        error = "Incorrect password"
    return render_template("admin_login.html", error=error)


@admin_bp.route("/logout")
def logout():
    session.pop("admin", None)
    return redirect(url_for("admin.login"))


@admin_bp.route("/")
@admin_required
def dashboard():
    routes = batch_runner.load_routes()
    status_by_pair = {
        (s["origin"], s["destination"]): s for s in storage.get_routes_status()
    }
    route_rows = []
    for r in routes:
        key = (r["origin"], r["destination"])
        s = status_by_pair.get(key)
        route_rows.append({
            "origin": r["origin"],
            "destination": r["destination"],
            "collected_at": s["collected_at"] if s else None,
            "row_count": s["row_count"] if s else 0,
            "days_with_flights": s["days_with_flights"] if s else 0,
        })

    transit_routes = batch_runner.load_transit_routes()
    transit_status = {
        (s["origin"], s["destination"]): s for s in storage.get_transit_routes_status()
    }
    transit_rows = []
    for r in transit_routes:
        s = transit_status.get((r["origin"], r["destination"]))
        transit_rows.append({
            "origin": r["origin"],
            "destination": r["destination"],
            "via": s["via"] if s else None,
            "collected_at": s["collected_at"] if s else None,
            "row_count": s["row_count"] if s else 0,
        })

    failed_raw = storage.get_state("last_batch_failed", "[]")
    try:
        last_failed = json.loads(failed_raw)
    except ValueError:
        last_failed = []

    return render_template(
        "admin_dashboard.html",
        routes=route_rows,
        transit_routes=transit_rows,
        auto_collect=batch_runner.AUTO_COLLECT,
        paused=storage.get_state("collection_paused", "0") == "1",
        batch_running=batch_runner.is_batch_running(),
        last_batch_started=storage.get_state("last_batch_started"),
        last_batch_finished=storage.get_state("last_batch_finished"),
        last_batch_status=storage.get_state("last_batch_status"),
        last_batch_ok=storage.get_state("last_batch_ok"),
        last_failed=last_failed,
    )


@admin_bp.route("/toggle-pause", methods=["POST"])
@admin_required
def toggle_pause():
    paused = storage.get_state("collection_paused", "0") == "1"
    storage.set_state("collection_paused", "0" if paused else "1")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/run-now", methods=["POST"])
@admin_required
def run_now():
    if not batch_runner.is_batch_running():
        threading.Thread(target=batch_runner.run_batch_sync, daemon=True).start()
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/restart", methods=["POST"])
@admin_required
def restart():
    def do_restart():
        # Frozen (PyInstaller): sys.executable IS the app exe, so don't repeat
        # sys.argv[0] (the script path) — pass only the real arguments.
        if getattr(sys, "frozen", False):
            cmd = [sys.executable] + sys.argv[1:]
        else:
            cmd = [sys.executable] + sys.argv
        # A self-restart must not pop another browser tab
        if "--no-browser" not in cmd:
            cmd.append("--no-browser")

        if os.name == "nt":
            # os.execv on Windows is emulated via spawn+wait (there is no real
            # exec syscall), which can leave the process half-broken (socket/
            # thread state gets inherited oddly). Spawn a clean detached
            # process instead and hard-exit this one — safe on both platforms.
            subprocess.Popen(
                cmd,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS,
                close_fds=True,
            )
            os._exit(0)
        else:
            os.execv(cmd[0], cmd)

    threading.Timer(1.0, do_restart).start()
    return render_template("admin_login.html",
                           error="Restarting... Wait ~15 seconds and refresh the page.")


@admin_bp.route("/export-all")
@admin_required
def export_all():
    routes = batch_runner.load_routes()
    routes_data = []
    for r in routes:
        rows = storage.get_route_rows(r["origin"], r["destination"])
        if not rows:
            continue
        collected = rows[0].get("collected_at")
        try:
            collection_date = datetime.fromisoformat(collected).date() if collected else None
        except (ValueError, TypeError):
            collection_date = None
        routes_data.append((r["origin"], r["destination"], rows, collection_date))

    if not routes_data:
        return "No collected data — run a collection first", 404

    xlsx = build_excel_multi(routes_data)
    return send_file(
        io.BytesIO(xlsx),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=f"centrum_air_all_routes_{date.today().isoformat()}.xlsx",
    )


@admin_bp.route("/export-transit")
@admin_required
def export_transit():
    """One workbook, one sheet per connecting (transit) route."""
    routes_data = []
    for r in batch_runner.load_transit_routes():
        rows = storage.get_transit_route_rows(r["origin"], r["destination"])
        if not rows:
            continue
        stats.add_ow_comparison(r["origin"], r["destination"], rows)
        collected = rows[0].get("collected_at")
        try:
            collection_date = datetime.fromisoformat(collected).date() if collected else None
        except (ValueError, TypeError):
            collection_date = None
        via = rows[0].get("via")
        routes_data.append((r["origin"], r["destination"], via, rows, collection_date))

    if not routes_data:
        return "No collected transit data — run a collection first", 404

    xlsx = build_transit_excel_multi(routes_data)
    return send_file(
        io.BytesIO(xlsx),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=f"centrum_air_transit_routes_{date.today().isoformat()}.xlsx",
    )
