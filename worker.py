import os
import requests
from dotenv import load_dotenv
from supabase import create_client

from engine.fetcher import fetch_agro_telemetry
from engine.analyzer import analyze_crop_risks

load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")

def send_telegram_alert(chat_id: str, text: str):
    if not TELEGRAM_BOT_TOKEN:
        print("TELEGRAM_BOT_TOKEN missing; skipping push notification.")
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    requests.post(url, json={"chat_id": chat_id, "text": text, "parse_mode": "Markdown"}, timeout=10)

def run_scheduled_checks():
    supabase = create_client(SUPABASE_URL, SUPABASE_KEY)
    farms = supabase.table("monitored_farms").select("*").execute().data

    for farm in farms:
        df = fetch_agro_telemetry(farm["lat"], farm["lon"])
        report = analyze_crop_risks(df, crop=farm["crop"])
        p_level = report["pathogen_risk"]["level"]
        water = report["water_stress_analytics"]

        # Log historical snapshot to Supabase
        supabase.table("risk_logs").insert({
            "farm_id": farm["id"],
            "pathogen_risk_level": p_level,
            "net_water_balance_mm": water["net_water_balance_mm"],
            "irrigation_needed": water["irrigation_needed"]
        }).execute()

        # Trigger Telegram alert if risk is HIGH or irrigation is needed
        if p_level == "HIGH" or water["irrigation_needed"]:
            msg = (
                f"🌱 *AgroPulse Alert: {farm['farm_name']}* ({farm['crop'].upper()})\n"
                f"• *{report['target_pathogen']}:* {p_level} ({report['pathogen_risk']['max_consecutive_risk_hours_72h']}h streak)\n"
                f"• *7-Day Water Balance:* {water['net_water_balance_mm']} mm\n"
                f"• *Action:* {'Irrigate soon' if water['irrigation_needed'] else 'Monitor closely'}"
            )
            send_telegram_alert(farm["telegram_chat_id"], msg)

        supabase.table("monitored_farms").update({"last_alert_level": p_level}).eq("id", farm["id"]).execute()

if __name__ == "__main__":
    run_scheduled_checks()