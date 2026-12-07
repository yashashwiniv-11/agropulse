import os
import re
from datetime import datetime, timezone
from flask import Flask, Response, jsonify, render_template, request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from supabase import Client, create_client

from engine.analyzer import evaluate_crop_risk
from engine.fetcher import fetch_microclimate_telemetry
from engine.notifier import send_ntfy_alert

app = Flask(__name__)

# Rate limiting to protect free-tier compute and external APIs
limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=["60 per hour"],
    storage_uri="memory://",
)

# Supabase client initialization
SUPABASE_URL = os.environ.get("SUPABASE_URL", "")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "")
supabase: Client | None = (
    create_client(SUPABASE_URL, SUPABASE_KEY) if SUPABASE_URL and SUPABASE_KEY else None
)

VALID_CROPS = {"rice", "tomato", "wheat", "cotton"}
TOPIC_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{3,64}$")


@app.route("/")
def index():
    """Render the main AgroPulse dashboard with latest telemetry summary."""
    latest_summary = {
        "risk_level": "LOW",
        "temperature": "--",
        "humidity": "--",
        "water_balance": "--",
        "active_farms": 0,
    }

    if supabase:
        try:
            farms_res = supabase.table("farms").select("id", count="exact").execute()
            latest_summary["active_farms"] = farms_res.count or 0

            logs_res = (
                supabase.table("risk_logs")
                .select("*")
                .order("created_at", desc=True)
                .limit(1)
                .execute()
            )
            if logs_res.data:
                row = logs_res.data[0]
                latest_summary["risk_level"] = row.get("risk_level", "LOW")
                latest_summary["temperature"] = f"{row.get('water_balance_mm', 0):.1f} °C"
                latest_summary["humidity"] = f"{row.get('humidity_pct', 0):.0f} %"
        except Exception as exc:
            app.logger.warning(f"Dashboard summary fetch fallback: {exc}")

    return render_template("index.html", summary=latest_summary)


@app.route("/health")
@limiter.exempt
def health():
    """Health check endpoint for UptimeRobot keep-alive monitoring."""
    return jsonify(
        {
            "status": "ok",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    )


@app.route("/sitemap.xml")
@limiter.exempt
def sitemap():
    """XML sitemap for Google Search Console discovery."""
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>https://agropulse-yj7j.onrender.com/</loc>
    <changefreq>daily</changefreq>
    <priority>1.0</priority>
  </url>
</urlset>"""
    return Response(xml, mimetype="application/xml")


@app.route("/robots.txt")
@limiter.exempt
def robots():
    """Robots directive allowing full search engine indexing."""
    content = (
        "User-agent: *\n"
        "Allow: /\n"
        "Sitemap: https://agropulse-yj7j.onrender.com/sitemap.xml\n"
    )
    return Response(content, mimetype="text/plain")


@app.route("/api/register-farm", methods=["POST"])
@limiter.limit("10 per minute")
def register_farm():
    """Register a farm plot, run live risk analysis, persist, and dispatch alert."""
    payload = request.get_json(silent=True) or {}

    farm_name = str(payload.get("farm_name", "")).strip()[:80]
    crop = str(payload.get("crop", "rice")).strip().lower()
    topic = str(payload.get("ntfy_topic", "")).strip()

    try:
        lat = float(payload.get("latitude"))
        lon = float(payload.get("longitude"))
    except (TypeError, ValueError):
        return jsonify({"error": "Valid latitude and longitude are required."}), 400

    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return jsonify({"error": "Coordinates out of valid range."}), 400
    if not farm_name:
        return jsonify({"error": "Farm name is required."}), 400
    if crop not in VALID_CROPS:
        return jsonify({"error": f"Crop must be one of {sorted(VALID_CROPS)}."}), 400
    if not TOPIC_PATTERN.match(topic):
        return (
            jsonify(
                {
                    "error": "Topic must be 3-64 characters using letters, numbers, hyphens, or underscores."
                }
            ),
            400,
        )

    telemetry_df = fetch_microclimate_telemetry(lat, lon)
    analysis = evaluate_crop_risk(telemetry_df, crop)

    farm_id = None
    if supabase:
        farm_insert = (
            supabase.table("farms")
            .insert(
                {
                    "farm_name": farm_name,
                    "crop": crop,
                    "latitude": lat,
                    "longitude": lon,
                    "ntfy_topic": topic,
                }
            )
            .execute()
        )
        if farm_insert.data:
            farm_id = farm_insert.data[0]["id"]
            supabase.table("risk_logs").insert(
                {
                    "farm_id": farm_id,
                    "risk_level": analysis["risk_level"],
                    "advisory": analysis["advisory"],
                    "humidity_pct": analysis["avg_humidity"],
                    "water_balance_mm": analysis["water_balance_mm"],
                }
            ).execute()

    alert_sent = send_ntfy_alert(
        topic=topic,
        farm_name=farm_name,
        crop=crop,
        risk_level=analysis["risk_level"],
        advisory=analysis["advisory"],
    )

    return jsonify(
        {
            "status": "registered",
            "farm_id": farm_id,
            "analysis": analysis,
            "alert_sent": alert_sent,
        }
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)