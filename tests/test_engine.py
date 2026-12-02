import json
import sys
import os

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from engine.fetcher import fetch_agro_telemetry
from engine.analyzer import analyze_crop_risks

if __name__ == "__main__":
    # Test coordinates (e.g., agricultural belt near Hyderabad)
    lat, lon = 17.3850, 78.4867
    print(f"Fetching telemetry for ({lat}, {lon})...")
    
    df = fetch_agro_telemetry(lat, lon)
    report = analyze_crop_risks(df, crop="tomato")
    
    print(json.dumps(report, indent=2))