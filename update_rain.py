"""
Өлгій AI жауын болжамы: сағат сайын жаңарады.

Оқытумен бірдей белгілер (31 белгі), бірдей уақыт (UTC), бірдей модель.
Нәтиже: olgii_rain.json (сайтың түпкі папкасында).
"""
import datetime as dt
import json
import urllib.parse
import urllib.request

import joblib
import numpy as np

LAT, LON = 48.96, 89.96
MODEL_FILE = "olgii_rain_model.joblib"
OUT_FILE = "olgii_rain.json"
PREV_URL = "https://previous-runs-api.open-meteo.com/v1/forecast"
FC_URL = "https://api.open-meteo.com/v1/forecast"
VARS = ["precipitation", "temperature_2m", "wind_speed_10m",
        "relative_humidity_2m", "surface_pressure"]


def get(url, params):
    full = url + "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(full, timeout=120) as r:
        return json.loads(r.read().decode("utf-8"))["hourly"]


def arr(d, key):
    return np.array(d[key], dtype=float)


def features(j, times, F, O):
    """j — болжанатын сағат индексі, i = j-1 — соңғы бақыланған сағат.
    F: 'previous_day1' болжамы (24 сағат бұрын жасалған); O: модельдің нақты мәні."""
    i = j - 1
    hour = int(times[j][11:13])
    month = int(times[j][5:7])
    P_FC, T_FC, W_FC, H_FC, PR_FC = F["precipitation"], F["temperature_2m"], F["wind_speed_10m"], F["relative_humidity_2m"], F["surface_pressure"]
    P, T, W, H, PR = O["precipitation"], O["temperature_2m"], O["wind_speed_10m"], O["relative_humidity_2m"], O["surface_pressure"]
    return [
        P_FC[j], T_FC[j], W_FC[j], H_FC[j], PR_FC[j],
        T_FC[j] - T[i], H_FC[j] - H[i], PR_FC[j] - PR[i],
        np.nansum(P[i - 47:i + 1]), np.nansum(P[i - 23:i + 1]),
        np.nansum(P[i - 11:i + 1]), np.nansum(P[i - 5:i + 1]),
        np.nansum(P[i - 2:i + 1]),
        P[i], T[i], np.nanmean(T[i - 23:i + 1]),
        T[i] - T[i - 6], T[i] - T[i - 24],
        W[i], np.nanmax(W[i - 5:i + 1]),
        H[i], np.nanmean(H[i - 5:i + 1]), H[i] - H[i - 6],
        PR[i], PR[i] - PR[i - 3], PR[i] - PR[i - 12], PR[i] - PR[i - 24],
        np.sin(2 * np.pi * hour / 24), np.cos(2 * np.pi * hour / 24),
        np.sin(2 * np.pi * month / 12), np.cos(2 * np.pi * month / 12),
    ]


def predict_hours(bundle, times, F, O, now_idx, hours=24):
    hgb, et, gb = bundle["hgb"], bundle["et"], bundle["gb"]
    w1, w2, w3 = bundle.get("weights", (0.50, 0.25, 0.25))
    th = bundle.get("threshold", 0.30)
    out = []
    for j in range(now_idx + 1, min(now_idx + 1 + hours, len(times))):
        if j - 72 < 0:
            continue
        x = np.array([features(j, times, F, O)], dtype=float)
        if np.isnan(x).any():
            continue
        p = float(w1 * hgb.predict_proba(x)[0, 1]
                  + w2 * et.predict_proba(x)[0, 1]
                  + w3 * gb.predict_proba(x)[0, 1])
        local = dt.datetime.fromisoformat(times[j]) + dt.timedelta(hours=8)  # Ховд уақыты (UTC+8)
        out.append({
            "time": local.strftime("%Y-%m-%dT%H:%M"),
            "rain_percent": round(p * 100, 1),
            "will_rain": bool(p >= th),
            "temp": round(float(F["temperature_2m"][j]), 1),
        })
    return out


def main():
    bundle = joblib.load(MODEL_FILE)

    now = dt.datetime.now(dt.timezone.utc).replace(minute=0, second=0, microsecond=0)
    start = (now - dt.timedelta(days=8)).date().isoformat()
    end = (now + dt.timedelta(days=2)).date().isoformat()
    common = {"latitude": LAT, "longitude": LON, "start_date": start, "end_date": end, "timezone": "UTC"}

    prev = get(PREV_URL, dict(common, hourly=",".join(v + "_previous_day1" for v in VARS)))
    obs = get(FC_URL, dict(common, hourly=",".join(VARS)))
    times = prev["time"]
    if obs["time"] != times:
        raise SystemExit("Уақыт торы сәйкес емес, қайта көріңіз")

    F = {v: arr(prev, v + "_previous_day1") for v in VARS}
    O = {v: arr(obs, v) for v in VARS}

    now_key = now.strftime("%Y-%m-%dT%H:%M")
    if now_key not in times:
        raise SystemExit("Ағымдағы сағат деректерде жоқ")
    now_idx = times.index(now_key)

    hourly = predict_hours(bundle, times, F, O, now_idx)
    if not hourly:
        raise SystemExit("Болжам жасалмады: деректер жеткіліксіз")

    with open(OUT_FILE, "w", encoding="utf-8") as f:
        json.dump({
            "city": "Өлгий",
            "updated_at_utc": now.strftime("%Y-%m-%d %H:%M"),
            "timezone": "Ховд (UTC+8)",
            "note": "AI модель. Дәлдігі кепілдендірілмейді. Ресми ескертуді тексеріңіз.",
            "hourly": hourly,
        }, f, ensure_ascii=False, indent=2)
    print("Жаңартылды:", OUT_FILE, len(hourly), "сағат")


if __name__ == "__main__":
    main()
