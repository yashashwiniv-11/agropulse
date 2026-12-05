import pandas as pd

CROP_PROFILES = {
    "tomato": {
        "disease_name": "Late Blight (Phytophthora infestans)",
        "min_temp": 15.0,
        "max_temp": 25.0,
        "min_humidity": 85.0,
        "high_risk_hours": 10,
        "water_deficit_threshold_mm": -15.0,
        "critical_soil_moisture": 0.12
    },
    "rice": {
        "disease_name": "Rice Blast (Magnaporthe oryzae)",
        "min_temp": 20.0,
        "max_temp": 28.0,
        "min_humidity": 89.0,
        "high_risk_hours": 12,
        "water_deficit_threshold_mm": -10.0,
        "critical_soil_moisture": 0.25
    },
    "wheat": {
        "disease_name": "Stripe Rust (Puccinia striiformis)",
        "min_temp": 10.0,
        "max_temp": 18.0,
        "min_humidity": 80.0,
        "high_risk_hours": 8,
        "water_deficit_threshold_mm": -20.0,
        "critical_soil_moisture": 0.10
    },
    "cotton": {
        "disease_name": "Boll Rot / Alternaria Leaf Spot",
        "min_temp": 22.0,
        "max_temp": 32.0,
        "min_humidity": 85.0,
        "high_risk_hours": 12,
        "water_deficit_threshold_mm": -25.0,
        "critical_soil_moisture": 0.09
    }
}

def analyze_crop_risks(df: pd.DataFrame, crop: str = "tomato") -> dict:
    crop_key = crop.lower().strip()
    if crop_key not in CROP_PROFILES:
        raise ValueError(f"Unsupported crop '{crop}'. Choose from: {list(CROP_PROFILES.keys())}")

    profile = CROP_PROFILES[crop_key]

    now = pd.Timestamp.now(tz=df.index.tz) if df.index.tz else pd.Timestamp.now()
    future_df = df[df.index >= now]
    next_72h = future_df.iloc[:72]
    next_48h = future_df.iloc[:48]

    # 1. Consecutive Pathogen Streak Detection
    pathogen_condition = (
        (next_72h["relative_humidity_2m"] >= profile["min_humidity"]) &
        (next_72h["temperature_2m"].between(profile["min_temp"], profile["max_temp"]))
    )
    streaks = pathogen_condition.groupby((~pathogen_condition).cumsum()).cumsum()
    max_streak = int(streaks.max()) if not streaks.empty else 0

    if max_streak >= profile["high_risk_hours"]:
        risk_level = "HIGH"
    elif max_streak >= (profile["high_risk_hours"] // 2):
        risk_level = "MODERATE"
    else:
        risk_level = "LOW"

    # 2. 7-Day Evapotranspiration vs. Precipitation Balance
    total_et0 = float(future_df["et0_fao_evapotranspiration"].sum())
    total_rain = float(future_df["precipitation"].sum())
    net_water_balance_mm = round(total_rain - total_et0, 2)
    avg_soil_moisture = round(float(next_72h["soil_moisture_3_to_9cm"].mean()), 3)

    irrigation_needed = (
        net_water_balance_mm < profile["water_deficit_threshold_mm"] or
        avg_soil_moisture < profile["critical_soil_moisture"]
    )

    # 3. Daylight-Only Safe Spraying Windows (06:00-18:00, low wind, low rain)
    daylight_48h = next_48h[(next_48h.index.hour >= 6) & (next_48h.index.hour <= 18)]
    safe_spray_hours = daylight_48h[
        (daylight_48h["wind_speed_10m"] < 15.0) &
        (daylight_48h["precipitation_probability"] < 20)
    ]
    spray_timestamps = [ts.strftime("%Y-%m-%d %H:%M") for ts in safe_spray_hours.index[:6]]

    return {
        "crop": crop_key,
        "target_pathogen": profile["disease_name"],
        "pathogen_risk": {
            "level": risk_level,
            "max_consecutive_risk_hours_72h": max_streak,
            "threshold_hours": profile["high_risk_hours"]
        },
        "water_stress_analytics": {
            "total_evapotranspiration_mm": round(total_et0, 2),
            "total_precipitation_mm": round(total_rain, 2),
            "net_water_balance_mm": net_water_balance_mm,
            "avg_root_soil_moisture_m3": avg_soil_moisture,
            "critical_soil_moisture_m3": profile["critical_soil_moisture"],
            "irrigation_needed": bool(irrigation_needed)
        },
        "optimal_daylight_spray_windows": spray_timestamps
    }

def build_chart_timeseries(df: pd.DataFrame) -> dict:
    daily = df.resample("D").agg({
        "temperature_2m": ["max", "min"],
        "precipitation": "sum",
        "et0_fao_evapotranspiration": "sum",
        "soil_moisture_3_to_9cm": "mean",
        "relative_humidity_2m": "mean"
    })

    return {
        "dates": [d.strftime("%Y-%m-%d") for d in daily.index],
        "temp_max_c": [round(float(x), 1) for x in daily[("temperature_2m", "max")]],
        "temp_min_c": [round(float(x), 1) for x in daily[("temperature_2m", "min")]],
        "precipitation_mm": [round(float(x), 2) for x in daily[("precipitation", "sum")]],
        "evapotranspiration_mm": [round(float(x), 2) for x in daily[("et0_fao_evapotranspiration", "sum")]],
        "soil_moisture_m3": [round(float(x), 3) for x in daily[("soil_moisture_3_to_9cm", "mean")]],
        "avg_humidity_pct": [round(float(x), 1) for x in daily[("relative_humidity_2m", "mean")]]
    }