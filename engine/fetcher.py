import requests
import pandas as pd

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"

def fetch_agro_telemetry(lat: float, lon: float) -> pd.DataFrame:
    """
    Fetches 7-day hourly meteorological and root-zone soil telemetry
    from Open-Meteo (no API key required) as a time-indexed DataFrame.
    """
    params = {
        "latitude": lat,
        "longitude": lon,
        "hourly": [
            "temperature_2m",
            "relative_humidity_2m",
            "precipitation_probability",
            "precipitation",
            "wind_speed_10m",
            "et0_fao_evapotranspiration",
            "soil_moisture_3_to_9cm"
        ],
        "timezone": "auto",
        "forecast_days": 7
    }

    response = requests.get(OPEN_METEO_URL, params=params, timeout=12)
    response.raise_for_status()
    data = response.json()

    df = pd.DataFrame(data.get("hourly", {}))
    df["time"] = pd.to_datetime(df["time"])
    df.set_index("time", inplace=True)
    return df