#!/usr/bin/env python3
"""Rain-gauge archive for the 19 study cities (exploratory secondary reference).

Pulls hourly station observations from NOAA's Global Historical Climatology
Network-hourly (GHCNh, https://doi.org/10.25921/jp3d-3v19) for the GHCNh
station nearest each study city, and keeps only the precipitation fields.

Governance rules, by design:
  * Writes ONLY under gauge-archive/. Never reads or modifies research/,
    except running verify_frozen_artifacts.py as a guard.
  * Records OBSERVATIONS only. It never joins forecasts, never computes
    scores and never compares models. The primary prospective analysis stays
    as preregistered (ERA5, OSF DOI 10.17605/OSF.IO/HYS58); a comparison
    against these gauges is a secondary, exploratory analysis that must be
    declared in an OSF amendment before the prospective window is unblinded.
  * The city-to-station map is built once (gauge-archive/station_map.json)
    and then reused unchanged, so the reference stations cannot drift after
    outcomes are seen. Delete the file only through a recorded deviation.

Each run refreshes the by-year files for every year from FIRST_YEAR to the
current year (NCEI revises recent files), writes one compact CSV per
station-year under gauge-archive/data/, and records the SHA-256 of every raw
file it downloaded in gauge-archive/manifest.json.
"""
import csv, datetime, hashlib, io, json, math, os, subprocess, sys, time, urllib.error, urllib.request

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
CITIES_FILE = os.path.join(REPO_ROOT, "src", "data", "cities.json")
OUT_ROOT = os.path.join(REPO_ROOT, "gauge-archive")
DATA_DIR = os.path.join(OUT_ROOT, "data")
MAP_FILE = os.path.join(OUT_ROOT, "station_map.json")
MANIFEST_FILE = os.path.join(OUT_ROOT, "manifest.json")

BASE = "https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly"
STATION_LIST_URL = f"{BASE}/doc/ghcnh-station-list.txt"
BY_YEAR_URL = BASE + "/access/by-year/{year}/psv/GHCNh_{sid}_{year}.psv"

COUNTRY_PREFIX = "RP"        # GHCN country code for the Philippines
MAX_KM = 25.0                # a city with no station this close gets none
CANDIDATES = 10              # stations tried per city when building the map
FIRST_YEAR = 2024            # covers the retrospective benchmark (May 2024 on)
LAST_YEAR = 2027             # covers the prospective window (to 29 May 2027)
CHECK_YEAR = 2025            # a candidate must report rain in this year

KEEP = ["year", "month", "day", "hour", "minute"]
PRECIP_PREFIX = "precipitation"


def verify_frozen():
    """Hash guard: refuse to run unless the frozen research state is intact."""
    r = subprocess.run([sys.executable, "research/verify_frozen_artifacts.py", "verify"],
                       cwd=REPO_ROOT, capture_output=True, text=True)
    if r.returncode != 0 or "[OK]" not in r.stdout:
        print("FROZEN MANIFEST VERIFICATION FAILED - aborting gauge archive.", file=sys.stderr)
        print(r.stdout[-2000:], file=sys.stderr)
        sys.exit(2)


def download(url, tries=5):
    """Return the bytes at url, or None if the file does not exist (HTTP 404)."""
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "ph-weather-observatory/1.0"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            err = e
        except Exception as e:  # network hiccup: retry
            err = e
        time.sleep(5 + attempt * 10)
    raise RuntimeError(f"download failed after {tries} tries: {url} ({err})")


def parse_station_list(text):
    """Fixed-width GHCNh station list: id 1-11, lat 13-20, lon 22-30, name 42-71."""
    out = []
    for line in text.splitlines():
        sid = line[0:11].strip()
        if not sid.startswith(COUNTRY_PREFIX):
            continue
        try:
            lat, lon = float(line[12:20]), float(line[21:30])
        except ValueError:
            continue
        out.append({"id": sid, "lat": lat, "lon": lon, "name": line[41:71].strip()})
    return out


def km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(a))


def parse_psv(raw):
    """Return (header, rows) keeping time fields and every precipitation column."""
    text = raw.decode("utf-8", errors="replace")
    reader = csv.reader(io.StringIO(text), delimiter="|")
    header = next(reader, [])
    low = [h.strip().lower() for h in header]
    idx = [i for i, h in enumerate(low) if h in KEEP or h.startswith(PRECIP_PREFIX)]
    sid_i = next((i for i, h in enumerate(low) if h in ("station_id", "station")), None)
    cols = (["station_id"] if sid_i is not None else []) + [low[i] for i in idx]
    rows = []
    for rec in reader:
        if len(rec) < len(header):
            continue
        rows.append(([rec[sid_i]] if sid_i is not None else []) + [rec[i] for i in idx])
    return cols, rows


def has_rain_values(cols, rows):
    """True if any hourly or multi-hour precipitation total is reported."""
    js = [j for j, c in enumerate(cols) if c.startswith(PRECIP_PREFIX) and not c.endswith("_code")]
    return any(r[j].strip() not in ("", "NA") for r in rows for j in js)


def build_map(cities):
    raw = download(STATION_LIST_URL)
    if raw is None:
        raise RuntimeError("GHCNh station list not found")
    stations = parse_station_list(raw.decode("utf-8", errors="replace"))
    out = {"built_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
           "station_list_url": STATION_LIST_URL,
           "station_list_sha256": hashlib.sha256(raw).hexdigest(),
           "max_km": MAX_KM, "check_year": CHECK_YEAR, "cities": []}
    for c in cities:
        near = sorted(((km(c["lat"], c["lon"], s["lat"], s["lon"]), s) for s in stations),
                      key=lambda t: t[0])
        near = [(d, s) for d, s in near if d <= MAX_KM][:CANDIDATES]
        chosen, tried = None, []
        for d, s in near:
            data = download(BY_YEAR_URL.format(year=CHECK_YEAR, sid=s["id"]))
            ok = data is not None and has_rain_values(*parse_psv(data))
            tried.append({"id": s["id"], "name": s["name"], "km": round(d, 1), "reports_rain": ok})
            if ok:
                chosen = {"id": s["id"], "name": s["name"], "lat": s["lat"], "lon": s["lon"],
                          "km": round(d, 1)}
                break
        out["cities"].append({"city": c["city"], "island": c["island"], "station": chosen,
                              "candidates_tried": tried})
        print(f"{c['city']}: {chosen['id'] + ' ' + chosen['name'] + ' (' + str(chosen['km']) + ' km)' if chosen else 'no station within ' + str(MAX_KM) + ' km reporting rain'}")
    return out


def main():
    verify_frozen()
    os.makedirs(DATA_DIR, exist_ok=True)
    cities = json.load(open(CITIES_FILE, encoding="utf-8"))
    if os.path.exists(MAP_FILE):
        smap = json.load(open(MAP_FILE, encoding="utf-8"))
    else:
        smap = build_map(cities)
        with open(MAP_FILE, "w", encoding="utf-8") as f:
            json.dump(smap, f, indent=2)
    manifest = json.load(open(MANIFEST_FILE, encoding="utf-8")) if os.path.exists(MANIFEST_FILE) else {"files": {}}
    this_year = min(datetime.date.today().year, LAST_YEAR)
    failures = 0
    for entry in smap["cities"]:
        st = entry["station"]
        if not st:
            continue
        for year in range(FIRST_YEAR, this_year + 1):
            url = BY_YEAR_URL.format(year=year, sid=st["id"])
            try:
                raw = download(url)
            except RuntimeError as e:
                print(e, file=sys.stderr)
                failures += 1
                continue
            if raw is None:
                continue
            cols, rows = parse_psv(raw)
            name = f"{st['id']}_{year}.csv"
            with open(os.path.join(DATA_DIR, name), "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(cols)
                w.writerows(rows)
            digest = hashlib.sha256(raw).hexdigest()
            if manifest["files"].get(name, {}).get("raw_sha256") != digest:   # record only changes
                manifest["files"][name] = {
                    "city": entry["city"], "url": url, "raw_sha256": digest, "rows": len(rows),
                    "fetched_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}
            print(f"{entry['city']} {year}: {len(rows)} rows")
    manifest["source"] = "NOAA NCEI GHCNh v1, https://doi.org/10.25921/jp3d-3v19 (times in UTC)"
    with open(MANIFEST_FILE, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, sort_keys=True)
    if failures:
        sys.exit(1)


if __name__ == "__main__":
    main()
