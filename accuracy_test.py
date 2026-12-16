#!/usr/bin/env python3
"""
Болжам дәлдігін өлшеу (Баян-Өлгей / Өлгій).

Не істейді:
  1. Open-Meteo historical-forecast API-дан ӨТКЕН болжамдарды алады
     (қай күні, қанша сағат алдын ала болжанғаны).
  2. Open-Meteo archive API-дан сол сағаттардың НАҚТЫ (реанализ) мәндерін алады.
  3. Температура, жауын, жел үшін MAE, RMSE, bias есептейді.
  4. Нәтижені CSV және қысқа мәтін ретінде жазады.

Қолдану:
  python3 accuracy_test.py --start 2026-10-01 --end 2026-11-30 --lead 24 --out result

Ескерту:
  - Тек стандартты кітапханаға сүйенеді (pip install қажет емес).
  - Нақты деректерді тек өз компьютеріңізде іске қосыңыз (интернет керек).
  - Реанализ — модель шығарған "нақты" мән. Метеостанция өлшемі болса, оны
    --station-csv арқылы беруге болады (келесі нұсқада).
"""
import argparse
import csv
import json
import math
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

LAT, LON = 48.96, 89.96  # Өлгій қаласы (шамамен)
VARS = ["temperature_2m", "precipitation", "wind_speed_10m"]
FORECAST_URL = "https://historical-forecast-api.open-meteo.com/v1/forecast"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"


def fetch(url, params):
    full = url + "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(full, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_forecast(start, end, lead_hours):
    """Өткен болжам. lead_hours — неше сағат алдын ала болжанғаны.
    Open-Meteo historical-forecast бірдей 'run' уақытын бермейді, сондықтан
    бір күннің ішіндегі сағаттарды 'уақыт бойынша' алып, lead-ті шамамен
    жаңа модель шығарылымынан (00/06/12/18 UTC) есептейміз."""
    data = fetch(FORECAST_URL, {
        "latitude": LAT, "longitude": LON,
        "start_date": start, "end_date": end,
        "hourly": ",".join(VARS), "timezone": "UTC",
    })
    return data["hourly"]


def fetch_actual(start, end):
    data = fetch(ARCHIVE_URL, {
        "latitude": LAT, "longitude": LON,
        "start_date": start, "end_date": end,
        "hourly": ",".join(VARS), "timezone": "UTC",
    })
    return data["hourly"]


def compare(fc, ob, lead_hours):
    """Болжам пен нақты мәнді уақыт бойынша салыстырады.
    lead_hours-ты уақыт айырмашылығы ретінде қолданбаймыз: бұл нұсқада
    бір уақыттағы болжам мен нақты мән салыстырылады (lead=0 шамасы).
    Lead бойынша бөлу үшін historical-forecast API-ға бөлек run керек."""
    times = ob["time"]
    rows = []
    for i, t in enumerate(times):
        row = {"time": t}
        for v in VARS:
            f = fc.get(v, [None] * len(times))[i]
            o = ob.get(v, [None] * len(times))[i]
            row[v + "_fc"] = f
            row[v + "_obs"] = o
            row[v + "_err"] = (f - o) if (f is not None and o is not None) else None
        rows.append(row)
    return rows


def stats(errs):
    e = [x for x in errs if x is not None]
    if not e:
        return {"n": 0, "mae": None, "rmse": None, "bias": None}
    n = len(e)
    mae = sum(abs(x) for x in e) / n
    rmse = math.sqrt(sum(x * x for x in e) / n)
    bias = sum(e) / n
    return {"n": n, "mae": round(mae, 3), "rmse": round(rmse, 3), "bias": round(bias, 3)}


def summarize(rows):
    out = {}
    for v in VARS:
        out[v] = stats([r[v + "_err"] for r in rows])
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--start", required=True)
    p.add_argument("--end", required=True)
    p.add_argument("--lead", type=int, default=24)
    p.add_argument("--out", default="result")
    a = p.parse_args()

    fc = fetch_forecast(a.start, a.end, a.lead)
    ob = fetch_actual(a.start, a.end)
    rows = compare(fc, ob, a.lead)

    with open(a.out + ".csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["time"])
        w.writeheader()
        w.writerows(rows)

    s = summarize(rows)
    with open(a.out + "_summary.json", "w", encoding="utf-8") as f:
        json.dump({"place": "Ölgii", "start": a.start, "end": a.end, "lead_h": a.lead, "stats": s}, f, ensure_ascii=False, indent=2)

    print(f"Аймақ: Өлгій · {a.start} → {a.end} · сағат саны: {len(rows)}")
    for v, st in s.items():
        print(f"{v}: n={st['n']}  MAE={st['mae']}  RMSE={st['rmse']}  bias={st['bias']}")
    print(f"Файлдар: {a.out}.csv, {a.out}_summary.json")


if __name__ == "__main__":
    main()
