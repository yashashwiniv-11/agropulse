import os
import requests
from datetime import datetime, timezone
from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request
from flask_cors import CORS
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from supabase import Client, create_client

from engine.fetcher import fetch_agro_telemetry
from engine.analyzer import analyze_crop_risks

load_dotenv()

app = Flask(__name__)
CORS(app)

# --- Rate Limiting (#8) ---
limiter = Limiter(
    key_func=get_remote_address,
    app=app,
    default_limits=["200 per day", "60 per hour"],
    storage_uri="memory://",
)


@app.errorhandler(429)
def ratelimit_handler(e):
    return jsonify({
        "status": "error",
        "error": "Too many requests. Please wait a minute before trying again."
    }), 429


# --- Supabase Client ---
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")


def get_supabase() -> Client:
    if not SUPABASE_URL or not SUPABASE_KEY:
        raise RuntimeError("Missing SUPABASE_URL or SUPABASE_KEY environment variables.")
    return create_client(SUPABASE_URL, SUPABASE_KEY)


# --- Helper: Extract Latest Reading from Telemetry DataFrame ---
def extract_latest_metrics(df) -> dict:
    if df is None or df.empty:
        return {"temperature": None, "humidity": None}
    latest = df.iloc[-1]
    temp = latest.get("temperature_2m", latest.get("temperature"))
    hum = latest.get("relative_humidity_2m", latest.get("humidity"))
    return {
        "temperature": round(float(temp), 1) if temp is not None else None,
        "humidity": round(float(hum), 1) if hum is not None else None,
    }


# --- Helper: Send Push Alert via ntfy.sh ---
def send_ntfy_alert(topic: str, title: str, message: str, priority: str = "default") -> bool:
    clean_topic = topic.strip().lstrip("/")
    if not clean_topic:
        return False
    url = f"https://ntfy.sh/{clean_topic}"
    headers = {
        "Title": title,
        "Priority": priority,
        "Tags": "seedling,warning" if priority in ("high", "urgent") else "seedling",
    }
    resp = requests.post(url, data=message.encode("utf-8"), headers=headers, timeout=10)
    return resp.status_code == 200


# ==========================================
# DASHBOARD & READ ROUTES (GET)
# ==========================================

@app.route("/", methods=["GET"])
def index():
    return render_template("index.html")


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok", "timestamp": datetime.now(timezone.utc).isoformat()})


@app.route("/api/logs", methods=["GET"])
def get_risk_logs():
    try:
        sb = get_supabase()
        res = (
            sb.table("risk_logs")
            .select("*")
            .order("created_at", desc=True)
            .limit(30)
            .execute()
        )
        return jsonify({"status": "ok", "logs": res.data or []})
    except Exception as exc:
        return jsonify({"status": "error", "error": str(exc)}), 500


@app.route("/api/farms", methods=["GET"])
def get_farms():
    try:
        sb = get_supabase()
        res = sb.table("farms").select("*").order("created_at", desc=True).execute()
        return jsonify({"status": "ok", "farms": res.data or []})
    except Exception as exc:
        return jsonify({"status": "error", "error": str(exc)}), 500


# ==========================================
# FORM & ALERT ROUTES (POST - Rate Limited)
# ==========================================

@app.route("/api/subscribe", methods=["POST"])
@limiter.limit("10 per minute")
def subscribe_farm():
    """Saves a farm location + ntfy topic to Supabase and sends an instant test/risk alert."""
    data = request.get_json(silent=True) or request.form.to_dict()

    farm_name = (data.get("farm_name") or "My Farm").strip()
    crop_type = (data.get("crop_type") or "tomato").strip().lower()
    ntfy_topic = (data.get("ntfy_topic") or data.get("topic") or "").strip()

    try:
        lat = float(data.get("lat") or data.get("latitude"))
        lon = float(data.get("lon") or data.get("longitude"))
    except (TypeError, ValueError):
        return jsonify({"status": "error", "error": "Valid latitude and longitude are required."}), 400

    if not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
        return jsonify({"status": "error", "error": "Coordinates out of valid range."}), 400

    if not ntfy_topic or len(ntfy_topic) < 3:
        return jsonify({"status": "error", "error": "Please enter an ntfy topic (at least 3 characters)."}), 400

    try:
        sb = get_supabase()

        # 1. Save farm subscription in Supabase
        farm_payload = {
            "farm_name": farm_name,
            "crop_type": crop_type,
            "lat": lat,
            "lon": lon,
            "ntfy_topic": ntfy_topic,
        }
        sb.table("farms").insert(farm_payload).execute()

        # 2. Fetch live telemetry DataFrame & evaluate crop risks
        df = fetch_agro_telemetry(lat, lon)
        metrics = extract_latest_metrics(df)
        analysis = analyze_crop_risks(df, crop=crop_type)

        risk_level = (
            analysis.get("risk_level")
            or analysis.get("overall_risk")
            or analysis.get("level")
            or "LOW"
        )
        summary = (
            analysis.get("summary")
            or analysis.get("advisory")
            or analysis.get("recommendation")
            or "Telemetry check completed."
        )

        # 3. Log snapshot to risk_logs
        log_payload = {
            "farm_name": farm_name,
            "lat": lat,
            "lon": lon,
            "temperature": metrics["temperature"],
            "humidity": metrics["humidity"],
            "risk_level": risk_level,
            "summary": summary,
        }
        sb.table("risk_logs").insert(   log_payload).execute()

        # 4. Send instant ntfy.sh push confirmation + current risk status
        priority = "high" if str(risk_level).upper() in ("HIGH", "CRITICAL") else "default"
        alert_body = (
            f"Farm: {farm_name} ({crop_type})\n"
            f"Risk Level: {risk_level}\n"
            f"Details: {summary}"
        )
        ntfy_sent = send_ntfy_alert(
            topic=ntfy_topic,
            title=f"AgroPulse Subscribed: {farm_name}",
            message=alert_body,
            priority=priority,
        )

        return jsonify({
            "status": "ok",
            "message": f"Saved {farm_name} and sent alert to ntfy.sh/{ntfy_topic}",
            "ntfy_sent": ntfy_sent,
            "weather": metrics,
            "analysis": {**analysis, "risk_level": risk_level, "summary": summary},
        }), 201

    except Exception as exc:
        return jsonify({"status": "error", "error": str(exc)}), 500


@app.route("/api/alert/test", methods=["POST"])
@limiter.limit("10 per minute")
def trigger_manual_alert():
    """Runs an on-demand risk check for coordinates and pushes an immediate ntfy.sh alert."""
    data = request.get_json(silent=True) or request.form.to_dict()
    ntfy_topic = (data.get("ntfy_topic") or data.get("topic") or "farm1").strip()
    farm_name = (data.get("farm_name") or "Demo Plot").strip()
    crop_type = (data.get("crop_type") or "tomato").strip().lower()

    try:
        lat = float(data.get("lat") or data.get("latitude") or 17.55)
        lon = float(data.get("lon") or data.get("longitude") or 78.45)
    except (TypeError, ValueError):
        return jsonify({"status": "error", "error": "Invalid coordinates provided."}), 400

    try:
        df = fetch_agro_telemetry(lat, lon)
        metrics = extract_latest_metrics(df)
        analysis = analyze_crop_risks(df, crop=crop_type)

        risk_level = (
            analysis.get("risk_level")
            or analysis.get("overall_risk")
            or analysis.get("level")
            or "LOW"
        )
        summary = (
            analysis.get("summary")
            or analysis.get("advisory")
            or analysis.get("recommendation")
            or "Manual risk check completed."
        )

        priority = "high" if str(risk_level).upper() in ("HIGH", "CRITICAL") else "default"
        sent = send_ntfy_alert(
            topic=ntfy_topic,
            title=f"AgroPulse Risk Alert [{risk_level}] - {farm_name}",
            message=f"{summary}\nTemp: {metrics['temperature']}Â°C | Humidity: {metrics['humidity']}%",
            priority=priority,
        )

        return jsonify({
            "status": "ok",
            "ntfy_sent": sent,
            "topic": ntfy_topic,
            "weather": metrics,
            "analysis": {**analysis, "risk_level": risk_level, "summary": summary},
        })
    except Exception as exc:
        return jsonify({"status": "error", "error": str(exc)}), 500



from flask import Response

@app.route("/sitemap.xml")
@limiter.exempt
def sitemap():
    xml = '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://agropulse-yj7j.onrender.com/</loc><changefreq>daily</changefreq><priority>1.0</priority></url></urlset>'
    return Response(xml, mimetype="application/xml")

@app.route("/robots.txt")
@limiter.exempt
def robots():
    return Response("User-agent: *\nAllow: /\nSitemap: https://agropulse-yj7j.onrender.com/sitemap.xml\n", mimetype="text/plain")

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)

