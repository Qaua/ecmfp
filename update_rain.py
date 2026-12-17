# ==========================================================================
# Өлгій AI жауын болжамы (v2). GitHub Actions әр сағат сайын іске қосады.
# Кіріс: olgii_rain_model_v2.joblib (оқыту коды шығарған модель)
# Шығыс: olgii_rain.json (сайт карточкасы оқиды), olgii_history.csv (тарих)
# ==========================================================================
import csv
import datetime as dt
import json
import os
import urllib.parse
import urllib.request

import joblib
import numpy as np

LAT, LON = 48.96, 89.96
MODEL_FILE = "olgii_rain_model_v2.joblib"
OUT_FILE = "olgii_rain.json"
HIST_FILE = "olgii_history.csv"
FC_URL = "https://api.open-meteo.com/v1/forecast"
HOURLY = ["precipitation", "temperature_2m", "relative_humidity_2m", "dew_point_2m",
          "surface_pressure", "wind_speed_10m", "wind_direction_10m", "cloud_cover"]
RAIN = 0.1  # оқытумен бірдей шек, мм/сағ


def fetch():
    q = {"latitude": LAT, "longitude": LON, "hourly": ",".join(HOURLY),
         "past_days": 4, "forecast_days": 2, "timezone": "UTC"}
    url = FC_URL + "?" + urllib.parse.urlencode(q)
    with urllib.request.urlopen(url, timeout=120) as r:
        return json.loads(r.read().decode("utf-8"))["hourly"]


def features(i, times, A):
    """Оқыту кодындағы features() функциясының дәл көшірмесі (34 белгі)."""
    p, t, h = A["precipitation"], A["temperature_2m"], A["relative_humidity_2m"]
    td, pr = A["dew_point_2m"], A["surface_pressure"]
    w, wd, cc = A["wind_speed_10m"], A["wind_direction_10m"], A["cloud_cover"]
    hour = int(times[i][11:13]); month = int(times[i][5:7])
    wr = np.deg2rad(wd[i])
    return [
        p[i], p[i-1], p[i-2], p[i-3],
        np.nansum(p[i-5:i+1]), np.nansum(p[i-11:i+1]), np.nansum(p[i-23:i+1]), np.nansum(p[i-71:i+1]),
        t[i], t[i]-t[i-1], t[i]-t[i-6], t[i]-t[i-24], np.nanmean(t[i-23:i+1]),
        h[i], h[i]-h[i-6], np.nanmean(h[i-5:i+1]),
        td[i], t[i]-td[i],
        pr[i], pr[i]-pr[i-3], pr[i]-pr[i-12], pr[i]-pr[i-24],
        w[i], np.nanmax(w[i-5:i+1]), np.nanmean(w[i-23:i+1]),
        np.sin(wr), np.cos(wr),
        cc[i], cc[i]-cc[i-6], np.nanmean(cc[i-23:i+1]),
        np.sin(2*np.pi*hour/24), np.cos(2*np.pi*hour/24),
        np.sin(2*np.pi*month/12), np.cos(2*np.pi*month/12),
    ]


def ensemble(bundle, x):
    w1, w2, w3 = bundle["weights"]
    return float(w1 * bundle["hgb"].predict_proba(x)[0, 1]
                 + w2 * bundle["et"].predict_proba(x)[0, 1]
                 + w3 * bundle["gb"].predict_proba(x)[0, 1])


def main():
    bundle = joblib.load(MODEL_FILE)
    th = bundle["threshold"]
    h = fetch()
    times = h["time"]
    A = {k: np.array(h[k], dtype=float) for k in HOURLY}

    now = dt.datetime.now(dt.timezone.utc).replace(minute=0, second=0, microsecond=0)
    now_key = now.strftime("%Y-%m-%dT%H:%M")
    if now_key not in times:
        raise SystemExit("Ағымдағы сағат деректерде жоқ, кейінірек қайталаңыз")
    now_idx = times.index(now_key)

    run_at = now.strftime("%Y-%m-%d %H:%M")
    rows = []
    for k in range(24):
        i = now_idx + k          # соңғы "белгілі" сағат
        if i + 1 >= len(times) or i - 72 < 0:
            break
        f = features(i, times, A)
        if np.isnan(np.array(f, dtype=float)).any():
            continue
        if "feature_names" in bundle and len(bundle["feature_names"]) != len(f):
            raise SystemExit("Белгі саны модельге сәйкес емес")
        prob = ensemble(bundle, np.array([f], dtype=float))
        model_rain = prob >= th
        fc_mm = A["precipitation"][i + 1]
        fc_rain = bool(fc_mm > RAIN) if not np.isnan(fc_mm) else None
        target_utc = times[i + 1]
        local = (dt.datetime.fromisoformat(target_utc) + dt.timedelta(hours=8)).strftime("%Y-%m-%dT%H:%M")
        rows.append({
            "time": local,
            "rain_percent": round(prob * 100, 1),
            "will_rain": bool(model_rain),
            "temp": round(float(A["temperature_2m"][i + 1]), 1),
            "forecast_rain_mm": round(float(fc_mm), 2) if not np.isnan(fc_mm) else None,
            "disagree": fc_rain is not None and fc_rain != bool(model_rain),
        })

    if not rows:
        raise SystemExit("Болжам жасалмады: деректер жеткіліксіз")

    with open(OUT_FILE, "w", encoding="utf-8") as f:
        json.dump({
            "city": "Өлгий",
            "updated_at_utc": run_at,
            "timezone": "Ховд (UTC+8)",
            "model": "v2",
            "note": "AI модель. Дәлдігі кепілдендірілмейді. Ресми ескертуді тексеріңіз.",
            "hourly": rows,
        }, f, ensure_ascii=False, indent=2)

    # Тарих: келесі апталарда нақты өлшемен салыстыру үшін әр іске қосудың нәтижесі жазылады
    new_file = not os.path.exists(HIST_FILE)
    with open(HIST_FILE, "a", newline="", encoding="utf-8") as f:
        wr_ = csv.writer(f)
        if new_file:
            wr_.writerow(["run_utc", "target_local", "rain_percent", "model_rain", "forecast_rain_mm", "disagree"])
        for r in rows:
            wr_.writerow([run_at, r["time"], r["rain_percent"], int(r["will_rain"]),
                          r["forecast_rain_mm"], int(r["disagree"])])
    print("Жаңартылды:", OUT_FILE, len(rows), "сағат; келіспеген:", sum(r["disagree"] for r in rows))


if __name__ == "__main__":
    main()
