#!/usr/bin/env python3
"""Exploratory: score Models A, B and C against rain gauges, retrospective period only.

Rebuilds the retrospective rolling-origin benchmark (1 May 2024 to 31 August 2025,
Dec 4-6 2024 excluded, 485 days, initial training 242 days, five forward-chaining
test folds) and scores the out-of-fold probabilities against two references:

  1. ERA5 (> 0.1 mm/h), as in the paper. This is a parity check: the city Brier
     scores should match src/data/city-summary.json. Differences are reported, not
     hidden, because ERA5 here comes from the Open-Meteo ERA5 archive, which may
     differ slightly from the Copernicus download used originally.
  2. GHCNh rain gauges (gauge-archive/), for the 13 cities with a station within
     25 km. Each station is scored at its finest non-overlapping reporting interval
     (1, 3 or 6 hours). A window is wet if the gauge total is at least 0.1 mm
     (trace = dry). The hourly forecasts are combined into a window probability in
     two ways, as a sensitivity check: the maximum hourly probability, and
     1 - prod(1 - p) (independent hours). Model ranking, not the absolute score,
     is the quantity of interest.

Never touches the prospective window: every date after 31 August 2025 is dropped
before any score is computed. Writes only gauge-archive/results/.
"""
import csv, datetime, json, os, subprocess, sys, time, urllib.request
import numpy as np, pandas as pd
from scipy.special import logit
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "gauge-archive", "results")
START, END = "2024-05-01", "2025-08-31"
EXCL = pd.to_datetime(["2024-12-04", "2024-12-05", "2024-12-06"])
FEATS = ["logit_p", "temperature_2m", "relative_humidity_2m", "cloud_cover"]
FC_API = "https://historical-forecast-api.open-meteo.com/v1/forecast"
ERA5_API = "https://archive-api.open-meteo.com/v1/archive"
REPS, SEED = 2000, 20261120
LAST_ALLOWED = pd.Timestamp("2025-08-31 23:00")


def get_json(url, tries=6):
    for a in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=180) as r:
                return json.loads(r.read())
        except Exception as e:
            err = e
            time.sleep(10 + 10 * a)
    raise RuntimeError(f"{url}: {err}")


def fetch_city(c):
    q = f"latitude={c['lat']}&longitude={c['lon']}&start_date={START}&end_date={END}&timezone=Asia%2FManila"
    f = get_json(f"{FC_API}?{q}&hourly=precipitation_probability,temperature_2m,relative_humidity_2m,cloud_cover")["hourly"]
    e = get_json(f"{ERA5_API}?{q}&hourly=precipitation&models=era5")["hourly"]
    df = pd.DataFrame(f)
    df["era5"] = pd.Series(e["precipitation"]) if e["time"] == f["time"] else np.nan
    df["time"] = pd.to_datetime(df["time"])
    return df.set_index("time")


def oof_predictions(df):
    """A, B, C out-of-fold probabilities on the 243 test days, as in the paper."""
    df = df[~df.index.normalize().isin(EXCL)]
    days = df.index.normalize().unique()
    assert len(days) == 485, len(days)
    p = df["precipitation_probability"].to_numpy(float) / 100
    y = (df["era5"].to_numpy(float) > 0.1).astype(int)
    X = pd.DataFrame({"logit_p": logit(np.clip(p, 1e-4, 1 - 1e-4)),
                      "temperature_2m": df["temperature_2m"].to_numpy(float),
                      "relative_humidity_2m": df["relative_humidity_2m"].to_numpy(float),
                      "cloud_cover": df["cloud_cover"].to_numpy(float)})
    out = []
    for k in range(5):
        b = 242 + k * 48
        d = len(days) if k == 4 else b + 48
        tr, te = np.arange(b * 24), np.arange(b * 24, d * 24)
        mb = LogisticRegression(C=1e6, solver="lbfgs", max_iter=3000).fit(X[["logit_p"]].iloc[tr], y[tr])
        sc = StandardScaler().fit(X[FEATS].iloc[tr])
        mc = LogisticRegression(C=1.0, solver="lbfgs", max_iter=3000).fit(sc.transform(X[FEATS].iloc[tr]), y[tr])
        out.append(pd.DataFrame({"time": df.index[te], "fold": k + 1, "A": p[te],
                                 "B": mb.predict_proba(X[["logit_p"]].iloc[te])[:, 1],
                                 "C": mc.predict_proba(sc.transform(X[FEATS].iloc[te]))[:, 1],
                                 "era5_wet": y[te]}))
    return pd.concat(out).set_index("time")


def gauge_windows(city, sid):
    """Non-overlapping gauge windows (Manila time) at the station's finest interval."""
    frames = []
    for year in (2024, 2025):
        path = os.path.join(ROOT, "gauge-archive", "data", f"{sid}_{year}.csv")
        if os.path.exists(path):
            frames.append(pd.read_csv(path, dtype=str))
    if not frames:
        return None, None
    g = pd.concat(frames)
    t = pd.to_datetime(dict(year=g.year.astype(int), month=g.month.astype(int), day=g.day.astype(int),
                            hour=g.hour.astype(int), minute=g.minute.astype(int)))
    g["utc_hour"] = t.dt.hour.to_numpy()
    g["on_hour"] = (t.dt.minute == 0).to_numpy()
    g["end"] = (t + pd.Timedelta(hours=8)).dt.floor("h")        # UTC -> Manila, end of window
    for k, col in ((1, "precipitation"), (3, "precipitation_3_hour"), (6, "precipitation_6_hour")):
        if col not in g:
            continue
        v = g[col].str.strip()
        v = v.where(v.str.upper() != "T", "0")                    # trace counts as dry
        v = pd.to_numeric(v, errors="coerce")
        keep = g["on_hour"] & ((g["utc_hour"] % k) == 0)       # non-overlapping windows on the UTC k-hour grid
        w = (pd.DataFrame({"end": g["end"], "mm": v})[keep].dropna()
             .drop_duplicates("end").set_index("end").sort_index())
        if len(w) >= 500:
            return k, w
    return None, None


def block_bootstrap(diff_by_day, reps=REPS, seed=SEED):
    """Paired daily-block bootstrap of the macro mean (cities x days matrix, NaN allowed)."""
    rng = np.random.default_rng(seed)
    m = diff_by_day.to_numpy()
    n = m.shape[0]
    point = np.nanmean(np.nanmean(m, axis=0))
    boots = [np.nanmean(np.nanmean(m[rng.integers(0, n, n)], axis=0)) for _ in range(reps)]
    return float(point), float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))


def main():
    os.makedirs(OUT, exist_ok=True)
    cities = json.load(open(os.path.join(ROOT, "src", "data", "cities.json"), encoding="utf-8"))
    smap = {e["city"]: e["station"] for e in json.load(open(os.path.join(ROOT, "gauge-archive", "station_map.json")))["cities"]}
    paper = {r["city"]: r for r in json.load(open(os.path.join(ROOT, "src", "data", "city-summary.json")))}
    parity, gauge_rows = [], []
    daily = {"max": {}, "indep": {}}
    for c in cities:
        print("city:", c["city"], flush=True)
        pr = oof_predictions(fetch_city(c))
        pr = pr[pr.index <= LAST_ALLOWED]
        y = pr.era5_wet
        row = {"city": c["city"]}
        for m in "ABC":
            row[f"brier_{m}_era5"] = float(((pr[m] - y) ** 2).mean())
            row[f"paper_brier_{m}"] = paper[c["city"]][f"brier_{m}"]
        parity.append(row)
        st = smap.get(c["city"])
        if not st:
            continue
        k, w = gauge_windows(c["city"], st["id"])
        if w is None:
            continue
        w = w[(w.index >= pr.index.min() + pd.Timedelta(hours=k - 1)) & (w.index <= pr.index.max())]
        recs = []
        for end, mm in w["mm"].items():
            hrs = pd.date_range(end - pd.Timedelta(hours=k - 1), end, freq="h")
            if not hrs.isin(pr.index).all():
                continue
            blk = pr.loc[hrs]
            rec = {"end": end, "wet": int(mm >= 0.1)}
            for m in "ABC":
                rec[f"{m}_max"] = blk[m].max()
                rec[f"{m}_indep"] = 1 - np.prod(1 - blk[m].to_numpy())
            recs.append(rec)
        s = pd.DataFrame(recs)
        if s.empty:
            continue
        s["day"] = (s["end"] - pd.Timedelta(hours=1)).dt.normalize()
        out = {"city": c["city"], "station": st["id"], "station_name": st["name"], "km": st["km"],
               "interval_hours": k, "windows": len(s), "wet_rate": float(s.wet.mean())}
        for comb in ("max", "indep"):
            for m in "ABC":
                s[f"se_{m}"] = (s[f"{m}_{comb}"] - s.wet) ** 2
                out[f"brier_{m}_{comb}"] = float(s[f"se_{m}"].mean())
            g = s.groupby("day")[["se_A", "se_B", "se_C"]].mean()
            daily[comb][c["city"]] = g
        gauge_rows.append(out)
    summary = {"status": "EXPLORATORY: retrospective period only (2024-05-01 to 2025-08-31); not a confirmatory test",
               "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
               "bootstrap": {"reps": REPS, "seed": SEED, "unit": "common calendar day; macro mean over gauge cities"},
               "comparisons": {}}
    for comb in ("max", "indep"):
        for a, b in (("C", "A"), ("B", "A"), ("C", "B")):
            mat = pd.concat({city: g[f"se_{a}"] - g[f"se_{b}"] for city, g in daily[comb].items()}, axis=1)
            pt, lo, hi = block_bootstrap(mat)
            summary["comparisons"][f"{a}_minus_{b}_{comb}"] = {"macro_mean_daily_brier_difference": pt,
                                                                "ci_low": lo, "ci_high": hi, "cities": mat.shape[1]}
    pd.DataFrame(parity).to_csv(os.path.join(OUT, "era5_parity.csv"), index=False)
    pd.DataFrame(gauge_rows).to_csv(os.path.join(OUT, "gauge_city_scores.csv"), index=False)
    with open(os.path.join(OUT, "gauge_summary.json"), "w") as f:
        json.dump(summary, f, indent=2)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
