import os
from flask import Flask, request, jsonify, render_template
from flask_cors import CORS
from dotenv import load_dotenv
from supabase import create_client, Client
import requests

from engine.fetcher import fetch_agro_telemetry
from engine.analyzer import analyze_crop_risks, build_chart_timeseries, CROP_PROFILES

load_dotenv()

app = Flask(__name__)
CORS(app)

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY) if SUPABASE_URL and SUPABASE_KEY else None

@app.route("/", methods=["GET"])
def home():
    return render_template("index.html")

@app.route("/api/health", methods=["GET"])
def health_check():
    return jsonify({
        "status": "healthy",
        "database_connected": supabase is not None,
        "supported_crops": list(CROP_PROFILES.keys())
    }), 200

@app.route("/api/analyze", methods=["POST"])
def analyze_farm():
    payload = request.get_json(silent=True)
    if not payload:
        return jsonify({"error": "Request body must be valid JSON"}), 400

    try:
        lat = float(payload.get("lat"))
        lon = float(payload.get("lon"))
    except (TypeError, ValueError):
        return jsonify({"error": "Valid numeric 'lat' and 'lon' are required"}), 400

    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return jsonify({"error": "Coordinates out of bounds"}), 400

    crop = payload.get("crop", "tomato")

    try:
        df = fetch_agro_telemetry(lat, lon)
        risk_report = analyze_crop_risks(df, crop=crop)
        chart_data = build_chart_timeseries(df)

        return jsonify({
            "location": {"lat": lat, "lon": lon},
            "analytics": risk_report,
            "timeseries_7d": chart_data
        }), 200

    except ValueError as ve:
        return jsonify({"error": str(ve)}), 400
    except requests.RequestException as re:
        return jsonify({"error": f"Upstream telemetry API error: {str(re)}"}), 502
    except Exception as e:
        return jsonify({"error": f"Internal analysis error: {str(e)}"}), 500

@app.route("/api/farms", methods=["GET", "POST"])
def manage_farms():
    if not supabase:
        return jsonify({"error": "Supabase credentials not configured"}), 500

    if request.method == "GET":
        res = supabase.table("monitored_farms").select("*").order("created_at", desc=True).execute()
        return jsonify({"farms": res.data}), 200

    payload = request.get_json(silent=True) or {}
    required = ["farm_name", "lat", "lon", "crop", "telegram_chat_id"]
    if not all(payload.get(k) not in (None, "") for k in required):
        return jsonify({"error": f"Missing required fields: {required}"}), 400

    crop_key = str(payload["crop"]).lower().strip()
    if crop_key not in CROP_PROFILES:
        return jsonify({"error": f"Unsupported crop '{crop_key}'"}), 400

    new_farm = {
        "farm_name": str(payload["farm_name"]).strip(),
        "lat": float(payload["lat"]),
        "lon": float(payload["lon"]),
        "crop": crop_key,
        "telegram_chat_id": str(payload["telegram_chat_id"]).strip()
    }

    res = supabase.table("monitored_farms").insert(new_farm).execute()
    return jsonify({"message": "Farm subscribed", "farm": res.data[0]}), 201

if __name__ == "__main__":
    app.run(debug=True, port=5000)