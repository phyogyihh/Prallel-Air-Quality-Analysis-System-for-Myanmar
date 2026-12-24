"""
AirIndx - Distributed Air Quality Analysis System (Flask Web Application & REST API)
Converted from Java RMI + Tomcat JSP to Python Flask.
"""

import os
import io
import csv
import math
import random
from datetime import datetime
from urllib.parse import urlparse
from flask import Flask, render_template, request, jsonify, redirect, url_for, session, flash, Response
import config
from core import i18n
from core.aqi_engine import compute_aqi_report, MOCK_CITIES, POLLUTANTS
from core.ai_analyzer import build_daily_recommendation
from core.waqi_client import fetch_waqi_city, fetch_all_waqi, DEFAULT_CITIES
from core.openmeteo_client import fetch_openmeteo
from core.live_aqi_service import live_aqi_service, resolve_tracked_city, TRACKED_MYANMAR_CITIES
from core.auth_service import register_user, authenticate_user
from core.parallel_engine import cluster_manager, run_parallel_job
from storage import db, local_store

app = Flask(__name__)
app.secret_key = config.SECRET_KEY


def _safe_return_url() -> str:
    candidate = request.form.get("next") or request.args.get("next")
    if candidate:
        parsed = urlparse(candidate)
        if not parsed.scheme and not parsed.netloc and candidate.startswith("/") and not candidate.startswith("//"):
            return candidate
        return "/"
    referrer = request.referrer
    if referrer:
        parsed = urlparse(referrer)
        if parsed.scheme in ("http", "https") and parsed.netloc == request.host:
            path = parsed.path or "/"
            if parsed.query:
                path += "?" + parsed.query
            return path
    return "/"


def _get_user_prefs(user_email: str) -> dict:
    if not user_email:
        return {"favorite_city": "Taungoo", "alert_threshold": 100}
    clean = user_email.strip().lower()
    row = local_store.find_one("user_prefs", "user_email", clean)
    if row:
        return {
            "favorite_city": row.get("favorite_city", "Taungoo"),
            "alert_threshold": int(row.get("alert_threshold", 100))
        }
    return {"favorite_city": "Taungoo", "alert_threshold": 100}


def _save_user_prefs(user_email: str, favorite_city: str, alert_threshold: int) -> dict:
    clean = user_email.strip().lower()
    rows = local_store.load_table("user_prefs")
    updated = False
    for r in rows:
        if str(r.get("user_email", "")).lower() == clean:
            r["favorite_city"] = favorite_city
            r["alert_threshold"] = alert_threshold
            updated = True
            break
    if not updated:
        rows.append({
            "id": len(rows) + 1,
            "user_email": clean,
            "favorite_city": favorite_city,
            "alert_threshold": alert_threshold
        })
    local_store.save_table("user_prefs", rows)
    return {"favorite_city": favorite_city, "alert_threshold": alert_threshold}


def _build_fallback_forecast(base_aqi: int) -> list:
    now_h = datetime.now().hour
    out = []
    for i in range(24):
        h = (now_h + i) % 24
        wave = round(math.sin((i / 24.0) * math.pi * 2) * max(4, base_aqi * 0.12))
        out.append({"time": f"{h:02d}:00", "aqi": max(5, base_aqi + wave)})
    return out


def _get_user_notifications(user_email: str) -> list:
    if not user_email:
        return []
    rows = local_store.load_table("notifications")
    clean = user_email.strip().lower()
    user_rows = [r for r in rows if str(r.get("user_email", "")).lower() == clean]
    return list(reversed(user_rows))


def _add_notification(user_email: str, title: str, message: str, aqi: int, color: str, kind: str = "location") -> None:
    if not user_email or not message:
        return
    clean = user_email.strip().lower()
    rows = local_store.load_table("notifications")
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    # Avoid duplicate consecutive notifications for the exact same title & message
    user_rows = [r for r in rows if str(r.get("user_email", "")).lower() == clean]
    if user_rows and user_rows[-1].get("title") == title and user_rows[-1].get("message") == message:
        return
    local_store.insert_row("notifications", {
        "user_email": clean,
        "title": title,
        "message": message,
        "aqi": aqi,
        "color": color,
        "kind": kind,
        "created_at": now_str,
        "read": False
    })


@app.context_processor
def inject_locale():
    locale = i18n.normalize_locale(session.get("locale"))
    user_email = session.get("user_email", "")
    unread_count = sum(1 for n in _get_user_notifications(user_email) if not n.get("read")) if user_email else 0
    return {
        "current_locale": locale,
        "locale_choices": i18n.locale_choices(),
        "supported_locales": i18n.SUPPORTED_LOCALES,
        "t": lambda key: i18n.translate(key, locale),
        "client_messages": i18n.client_messages(locale),
        "unread_noti_count": unread_count
    }


@app.route("/set-language", methods=["POST"])
def set_language():
    session["locale"] = i18n.normalize_locale(request.form.get("language"))
    return redirect(_safe_return_url())


# -----------------------------------------------------------------------------
# Web Page Routes
# -----------------------------------------------------------------------------

def _localize_city_name(city_name: str, locale: str) -> str:
    city_key = "city." + str(city_name or "").strip().lower().replace("-", "_").replace(" ", "_")
    translated = i18n.translate(city_key, locale)
    return translated if translated and translated != city_key else city_name


@app.route("/")
@app.route("/dashboard")
def air_quality_dashboard():
    """Main Air Quality Dashboard with interactive D3 Myanmar map and EPA gauge."""
    if not session.get("user_email"):
        return redirect(url_for("login"))

    prefs = _get_user_prefs(session.get("user_email", ""))
    raw_city_arg = request.args.get("city", "").strip()
    city_param = raw_city_arg if raw_city_arg else prefs["favorite_city"]
    locale = i18n.normalize_locale(session.get("locale"))

    ranking_dataset = live_aqi_service.get_rankings_dataset(locale=locale)
    tracked_meta = resolve_tracked_city(city_param)
    report_data = None
    if tracked_meta:
        target_low = tracked_meta["name"].lower()
        for item in ranking_dataset["cities"]:
            if item["city"].lower() == target_low:
                report_data = item
                break
    if report_data is None:
        report_data = live_aqi_service.get_city_aqi(city_param, locale=locale)

    data_source = report_data.get("api_source", "Offline Mock Fallback")
    return render_template(
        "air_quality.html",
        report=report_data,
        data_source=data_source,
        user_prefs=prefs,
        stations=ranking_dataset["stations"],
        state_heatmap=ranking_dataset["state_heatmap"],
        dataset_meta=ranking_dataset,
        has_explicit_city=bool(raw_city_arg),
    )


@app.route("/myanmar-map")
def myanmar_map():
    """Interactive Myanmar Map with States, Regions, and 330+ Townships."""
    return render_template("myanmar_map.html")


@app.route("/cluster")
def parallel_dashboard():
    """Cluster Dashboard for parallel task distribution, speedup and efficiency."""
    if not session.get("user_email"):
        session["auth_redirect"] = "parallel_dashboard"
        return redirect(url_for("login"))

    last_run = session.get("last_run_summary")
    return render_template(
        "parallel.html",
        working_count=len(cluster_manager.working_dataset),
        online_workers=cluster_manager.get_online_workers_count(),
        last_run=last_run
    )


@app.route("/cluster/run", methods=["POST"])
def cluster_run():
    """Executes single or parallel benchmark job + AI analyzer."""
    if not session.get("user_email"):
        return redirect(url_for("login"))

    locale = i18n.normalize_locale(session.get("locale"))
    algo = request.form.get("algorithm", "aqi")
    mode = request.form.get("mode", "parallel")
    chunks = 1 if mode == "single" else int(request.form.get("chunks", 4))

    # If workspace is empty, auto-seed with sample data so execution succeeds
    if not cluster_manager.working_dataset:
        sample_rows = _generate_sample_rows(500)
        cluster_manager.set_working_dataset("auto_sample.csv", "sample", sample_rows)

    summary = run_parallel_job(cluster_manager.working_dataset, chunks, algo, mode=mode, locale=locale)
    session["last_run_summary"] = summary
    rec_msg = summary.get("ai_analysis", {}).get("daily_recommendation")
    if rec_msg:
        flash(rec_msg, "daily_noti")
        _add_notification(
            session.get("user_email", ""),
            f"{summary.get('dataset_name', 'Dataset')} • AQI {summary.get('combined_aqi', 0)}",
            rec_msg,
            summary.get("combined_aqi", 0),
            summary.get("color", "#059669"),
            kind="dataset"
        )
    return redirect(url_for("parallel_dashboard"))


@app.route("/cluster/fetch-live", methods=["POST"])
def cluster_fetch_live():
    """Fetches live city readings from the shared live AQI service and populates workspace."""
    dataset = live_aqi_service.get_rankings_dataset()
    rows = []
    for c in dataset.get("cities", []):
        if c.get("is_live") and c.get("concentrations"):
            concs = c["concentrations"]
            rows.append([
                concs.get("PM2.5", 0), concs.get("PM10", 0), concs.get("O3", 0),
                concs.get("NO2", 0), concs.get("SO2", 0), concs.get("CO", 0)
            ])

    if not rows:
        rows = _generate_sample_rows(200)

    cluster_manager.set_working_dataset("live_waqi_cities.csv", "api", rows)
    return redirect(url_for("parallel_dashboard"))


@app.route("/cluster/load-sample", methods=["POST"])
def cluster_load_sample():
    """Loads 1,000 synthetic sensor rows for instant benchmark demonstrations."""
    rows = _generate_sample_rows(1000)
    cluster_manager.set_working_dataset("senior_project_sample_1000.csv", "sample", rows)
    return redirect(url_for("parallel_dashboard"))


@app.route("/cluster/upload", methods=["POST"])
def cluster_upload():
    """Handles custom CSV file/text upload, runs single computing + AI analyzer, and sends daily recommendation."""
    if not session.get("user_email"):
        return redirect(url_for("login"))

    locale = i18n.normalize_locale(session.get("locale"))
    uploaded_file = request.files.get("csv_file")
    ds_name = request.form.get("dataset_name", "").strip()
    csv_text = request.form.get("csv_text", "")

    if uploaded_file and uploaded_file.filename:
        if not ds_name:
            ds_name = uploaded_file.filename
        csv_text = uploaded_file.read().decode("utf-8", errors="replace")

    if not ds_name:
        ds_name = "upload.csv"

    try:
        valid_count, _ = cluster_manager.parse_csv(csv_text, ds_name)
        summary = run_parallel_job(cluster_manager.working_dataset, n_chunks=1, algorithm="aqi", mode="single", locale=locale)
        session["last_run_summary"] = summary
        if locale == "my":
            flash(f"ဒေတာဖိုင် '{ds_name}' ({valid_count} တန်း) ကို Single Computing နှင့် AI Analyzer ဖြင့် စစ်ဆေးပြီးပါပြီ။", "success")
        else:
            flash(f"Dataset '{ds_name}' ({valid_count} rows) uploaded and analyzed with Single Computing & AI Analyzer.", "success")
        rec_msg = summary.get("ai_analysis", {}).get("daily_recommendation")
        if rec_msg:
            flash(rec_msg, "daily_noti")
            _add_notification(
                session.get("user_email", ""),
                f"{ds_name} • AQI {summary.get('combined_aqi', 0)}",
                rec_msg,
                summary.get("combined_aqi", 0),
                summary.get("color", "#059669"),
                kind="dataset"
            )
    except Exception as e:
        flash(f"Upload error: {str(e)}", "error")
    return redirect(url_for("parallel_dashboard"))


@app.route("/cluster/clear", methods=["POST"])
def cluster_clear():
    """Clears working dataset."""
    cluster_manager.clear()
    session.pop("last_run_summary", None)
    return redirect(url_for("parallel_dashboard"))


@app.route("/login", methods=["GET", "POST"])
def login():
    """User authentication and registration."""
    if request.method == "GET" and session.get("user_email"):
        return redirect(url_for("air_quality_dashboard"))

    if request.method == "POST":
        action = request.form.get("action")
        if action == "register":
            username = request.form.get("username", "")
            email = request.form.get("email", "")
            password = request.form.get("password", "")
            res = register_user(username, email, password)
            if res.get("ok"):
                session["user_name"] = username
                session["user_email"] = email
                session["user_role"] = "user"
                return redirect(url_for("air_quality_dashboard"))
            return render_template("login.html", error=res.get("error"))

        else:  # Login
            email = request.form.get("email", "")
            password = request.form.get("password", "")
            res = authenticate_user(email, password)
            if res.get("ok"):
                session["user_name"] = res.get("username")
                session["user_email"] = res.get("email")
                session["user_role"] = res.get("role", "user")
                if res.get("role") == "admin":
                    return redirect(url_for("admin_panel"))
                redir = session.pop("auth_redirect", "air_quality_dashboard")
                return redirect(url_for(redir))
            return render_template("login.html", error=res.get("error"))

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/cluster/export-csv")
def cluster_export_csv():
    """Exports the latest cluster run & AI analysis as a downloadable CSV report."""
    if not session.get("user_email"):
        return redirect(url_for("login"))

    summary = session.get("last_run_summary")
    if not summary:
        return redirect(url_for("parallel_dashboard"))

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["AirIndx Analysis & Benchmark Report"])
    writer.writerow(["Dataset", summary.get("dataset_name", "")])
    writer.writerow(["Mode", summary.get("mode", "parallel")])
    writer.writerow(["Total Rows", summary.get("total_rows", 0)])
    writer.writerow(["Overall AQI", summary.get("combined_aqi", 0), summary.get("category", "")])
    writer.writerow(["Serial Time (ms)", summary.get("serial_ms", 0)])
    writer.writerow(["Parallel Time (ms)", summary.get("parallel_ms", 0)])
    writer.writerow(["Speedup", f"{summary.get('speedup', 1)}x"])
    writer.writerow(["Efficiency", f"{round(summary.get('efficiency', 1) * 100)}%"])
    ai = summary.get("ai_analysis") or {}
    if ai:
        writer.writerow([])
        writer.writerow(["AI Analysis", ai.get("analysis", "")])
        writer.writerow(["Daily Recommendation", ai.get("daily_recommendation", "")])
    writer.writerow([])
    writer.writerow(["Chunk ID", "Node ID", "Rows Processed", "Elapsed (ms)", "Chunk AQI", "Category"])
    for r in summary.get("chunk_results", []):
        writer.writerow([r.get("chunk_id"), r.get("node_id"), r.get("rows_processed"), r.get("elapsed_ms"), r.get("chunk_aqi"), r.get("category")])

    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=airindx_report.csv"}
    )


@app.route("/compare")
def compare_cities():
    """Myanmar Cities Live Air Quality Comparison & Ranking (shared 10-minute live cache)."""
    if not session.get("user_email"):
        session["auth_redirect"] = "compare_cities"
        return redirect(url_for("login"))

    locale = i18n.normalize_locale(session.get("locale"))
    dataset = live_aqi_service.get_rankings_dataset(locale=locale)
    for item in dataset["cities"]:
        item["localized_city"] = _localize_city_name(item["city"], locale)
    return render_template("compare.html", cities=dataset["cities"], ranking_meta=dataset)


@app.route("/admin")
def admin_panel():
    """Admin-only management dashboard."""
    if session.get("user_role") != "admin":
        return redirect(url_for("login"))
    users = db.select_rows("users")
    nodes = cluster_manager.workers
    jobs = db.select_rows("jobs")[-10:]
    return render_template("admin.html", users=users, nodes=nodes, jobs=list(reversed(jobs)))


@app.route("/admin/node/<node_id>/toggle", methods=["POST"])
def admin_toggle_node(node_id):
    if session.get("user_role") != "admin":
        return redirect(url_for("login"))
    for w in cluster_manager.workers:
        if w.get("id") == node_id:
            w["online"] = not w.get("online", True)
            break
    return redirect(url_for("admin_panel"))


@app.route("/admin/user/<int:user_id>/role", methods=["POST"])
def admin_toggle_user_role(user_id):
    if session.get("user_role") != "admin":
        return redirect(url_for("login"))
    rows = local_store.load_table("users")
    current_email = session.get("user_email", "").lower()
    for u in rows:
        if u.get("id") == user_id and str(u.get("email", "")).lower() != current_email:
            u["role"] = "user" if u.get("role") == "admin" else "admin"
            break
    local_store.save_table("users", rows)
    return redirect(url_for("admin_panel"))


@app.route("/admin/jobs/clear", methods=["POST"])
def admin_clear_jobs():
    if session.get("user_role") != "admin":
        return redirect(url_for("login"))
    local_store.save_table("jobs", [])
    return redirect(url_for("admin_panel"))


@app.route("/about")
def about_page():
    return render_template("about.html")


@app.route("/notifications")
def notifications_page():
    """Notifications & Daily Recommendations center; marks notifications as seen on view."""
    if not session.get("user_email"):
        session["auth_redirect"] = "notifications_page"
        return redirect(url_for("login"))

    clean = session["user_email"].strip().lower()
    rows = local_store.load_table("notifications")
    changed = False
    for r in rows:
        if str(r.get("user_email", "")).lower() == clean and not r.get("read"):
            r["read"] = True
            changed = True
    if changed:
        local_store.save_table("notifications", rows)

    items = _get_user_notifications(clean)
    prefs = _get_user_prefs(clean)
    return render_template("notifications.html", notifications=items, user_prefs=prefs)


@app.route("/notifications/preferences", methods=["POST"])
def notifications_save_prefs():
    if not session.get("user_email"):
        return redirect(url_for("login"))
    fav = request.form.get("favorite_city", "Taungoo").strip() or "Taungoo"
    try:
        threshold = max(25, min(300, int(request.form.get("alert_threshold", 100))))
    except ValueError:
        threshold = 100
    _save_user_prefs(session["user_email"], fav, threshold)
    return redirect(url_for("notifications_page"))


@app.route("/api/preferences", methods=["POST"])
def api_save_prefs():
    if not session.get("user_email"):
        return jsonify({"ok": False}), 401
    payload = request.get_json(silent=True) or {}
    current = _get_user_prefs(session["user_email"])
    fav = str(payload.get("favorite_city", current["favorite_city"])).strip() or current["favorite_city"]
    try:
        threshold = max(25, min(300, int(payload.get("alert_threshold", current["alert_threshold"]))))
    except (ValueError, TypeError):
        threshold = current["alert_threshold"]
    saved = _save_user_prefs(session["user_email"], fav, threshold)
    return jsonify({"ok": True, "prefs": saved})


@app.route("/notifications/read-all", methods=["POST"])
def notifications_read_all():
    if not session.get("user_email"):
        return redirect(url_for("login"))
    clean = session["user_email"].strip().lower()
    rows = local_store.load_table("notifications")
    for r in rows:
        if str(r.get("user_email", "")).lower() == clean:
            r["read"] = True
    local_store.save_table("notifications", rows)
    return redirect(url_for("notifications_page"))


@app.route("/notifications/clear", methods=["POST"])
def notifications_clear():
    if not session.get("user_email"):
        return redirect(url_for("login"))
    clean = session["user_email"].strip().lower()
    rows = local_store.load_table("notifications")
    remaining = [r for r in rows if str(r.get("user_email", "")).lower() != clean]
    local_store.save_table("notifications", remaining)
    return redirect(url_for("notifications_page"))


# -----------------------------------------------------------------------------
# RESTful API Endpoints
# -----------------------------------------------------------------------------

@app.route("/api/rankings")
def api_rankings():
    """Returns the shared 10-minute cached live AQI ranking dataset for all tracked Myanmar cities."""
    locale = i18n.normalize_locale(request.args.get("lang") or session.get("locale"))
    dataset = live_aqi_service.get_rankings_dataset(locale=locale)
    for idx, item in enumerate(dataset["cities"], start=1):
        item["rank"] = idx
        item["localized_city"] = _localize_city_name(item["city"], locale)
        item["inspect_url"] = url_for("air_quality_dashboard", city=item["city"])
    return jsonify(dataset)


@app.route("/api/aqi/<city>")
def api_aqi_city(city):
    """Returns AQI report in JSON format from the shared 10-minute live AQI service."""
    lat = request.args.get("lat", type=float)
    lon = request.args.get("lon", type=float)
    silent = request.args.get("silent") == "1"
    locale = i18n.normalize_locale(request.args.get("lang") or session.get("locale"))

    data = live_aqi_service.get_city_aqi(city, lat=lat, lon=lon, locale=locale)
    source = data.get("api_source", "Offline Mock Fallback")
    elapsed_ms = data.get("latency_ms", 0.0)

    user_email = session.get("user_email")
    threshold_alert = False
    if user_email:
        prefs = _get_user_prefs(user_email)
        threshold = prefs.get("alert_threshold", 100)
        aqi_val = data.get("overall_aqi", 0)
        threshold_alert = aqi_val >= threshold
        if not silent or threshold_alert:
            noti_title = f"{data.get('city', city)} • AQI {aqi_val}"
            if threshold_alert:
                noti_title = f"⚠️ {noti_title} (>= {threshold})"
            _add_notification(
                user_email,
                noti_title,
                data.get("daily_recommendation", ""),
                aqi_val,
                data.get("color", "#059669"),
                kind="location"
            )
    data["threshold_alert"] = threshold_alert
    unread_count = sum(1 for n in _get_user_notifications(user_email) if not n.get("read")) if user_email else 0

    return jsonify({
        "city": data.get("city", city),
        "data": data,
        "source": source,
        "data_status": data.get("data_status", "mock"),
        "origin_status": data.get("origin_status", "mock"),
        "is_live": data.get("is_live", False),
        "is_cached": data.get("is_cached", False),
        "is_fallback": data.get("is_fallback", False),
        "is_mock": data.get("is_mock", True),
        "last_updated": data.get("last_updated"),
        "last_updated_iso": data.get("last_updated_iso"),
        "next_update_iso": data.get("next_update_iso"),
        "cache_ttl_seconds": data.get("cache_ttl_seconds", 600),
        "latency_ms": elapsed_ms,
        "unread_noti_count": unread_count
    })


@app.route("/api/history")
def api_history():
    """Returns serial vs parallel benchmark times for Chart.js."""
    jobs = db.select_rows("jobs")
    labels = []
    serial_ms = []
    parallel_ms = []
    for idx, j in enumerate(jobs[-8:]):
        labels.append(f"Run #{j.get('id', idx + 1)}")
        serial_ms.append(j.get("serial_ms", 50))
        parallel_ms.append(j.get("parallel_ms", 15))

    if not labels:
        labels = ["Run 1", "Run 2", "Run 3", "Run 4"]
        serial_ms = [45, 85, 130, 180]
        parallel_ms = [14, 25, 38, 49]

    return jsonify({"labels": labels, "serial_ms": serial_ms, "parallel_ms": parallel_ms})


# -----------------------------------------------------------------------------
# Helper Utilities
# -----------------------------------------------------------------------------

def _generate_sample_rows(count: int = 500) -> list:
    """Generates synthetic ambient sensor rows for benchmark demonstrations."""
    rows = []
    for _ in range(count):
        pm25 = round(random.uniform(5.0, 95.0), 1)
        pm10 = round(pm25 * random.uniform(1.3, 2.2), 1)
        o3 = round(random.uniform(20.0, 80.0), 1)
        no2 = round(random.uniform(15.0, 60.0), 1)
        so2 = round(random.uniform(5.0, 25.0), 1)
        co = round(random.uniform(0.4, 2.5), 2)
        rows.append([pm25, pm10, o3, no2, so2, co])
    return rows


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    print(f" * AirIndx Flask App running on http://127.0.0.1:{port}")
    app.run(host="0.0.0.0", port=port, debug=True)
