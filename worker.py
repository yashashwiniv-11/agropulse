import os
import requests
from dotenv import load_dotenv
from supabase import create_client, Client

from engine.fetcher import fetch_agro_telemetry
from engine.analyzer import analyze_crop_risks

load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")

def send_ntfy_alert(topic: str, title: str, message: str, priority: str = "high"):
    url = f"https://ntfy.sh/{topic.strip()}"
    headers = {
        "Title": title,
        "Priority": priority,
        "Tags": "seedling,warning"
    }
    res = requests.post(url, data=message.encode("utf-8"), headers=headers, timeout=10)
    res.raise_for_status()

def run_scheduled_checks():
    if not SUPABASE_URL or not SUPABASE_KEY:
        raise RuntimeError("Missing SUPABASE_URL or SUPABASE_KEY environment variables.")

    supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)
    farms = supabase.table("monitored_farms").select("*").execute().data

    for farm in farms:
        df = fetch_agro_telemetry(farm["lat"], farm["lon"])
        report = analyze_crop_risks(df, crop=farm["crop"])
        p_level = report["pathogen_risk"]["level"]
        water = report["water_stress_analytics"]

        supabase.table("risk_logs").insert({
            "farm_id": farm["id"],
            "pathogen_risk_level": p_level,
            "net_water_balance_mm": water["net_water_balance_mm"],
            "irrigation_needed": water["irrigation_needed"]
        }).execute()

        if p_level == "HIGH" or water["irrigation_needed"]:
            title = f"AgroPulse Alert: {farm['farm_name']} ({farm['crop'].upper()})"
            msg = (
                f"{report['target_pathogen']}: {p_level} ({report['pathogen_risk']['max_consecutive_risk_hours_72h']}h streak)\n"
                f"7-Day Water Balance: {water['net_water_balance_mm']} mm\n"
                f"Action: {'Irrigate soon' if water['irrigation_needed'] else 'Monitor closely'}"
            )
            send_ntfy_alert(farm["alert_topic"], title, msg)

        supabase.table("monitored_farms").update({"last_alert_level": p_level}).eq("id", farm["id"]).execute()

if __name__ == "__main__":
    run_scheduled_checks()