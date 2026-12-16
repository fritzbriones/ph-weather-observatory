# Rain-gauge archive (exploratory secondary reference)

This folder holds hourly station rainfall near the 19 study cities, taken from NOAA's
Global Historical Climatology Network-hourly (GHCNh, version 1,
[doi:10.25921/jp3d-3v19](https://doi.org/10.25921/jp3d-3v19)). In the Philippines these are
mainly PAGASA synoptic stations. A GitHub Action (`.github/workflows/gauge-archive.yml`)
refreshes it once a day.

## What it contains

- `station_map.json`: the GHCNh station chosen for each city. It is the nearest station within
  25 km that reported rain in 2025, built on the first run and then kept unchanged. Cities with
  no such station are listed with `"station": null`.
- `data/<station>_<year>.csv`: time fields (UTC) and every precipitation column (hourly and
  multi-hour totals, in mm, with their measurement and quality codes) for 2024 to 2027.
- `manifest.json`: the source URL, row count and SHA-256 of every raw file downloaded.

## Rules

- The collector writes only to this folder and refuses to run if the frozen research
  artifacts fail their checksum (`research/verify_frozen_artifacts.py`).
- It stores observations only. It does not join forecasts or compute scores.
- The preregistered primary analysis (ERA5, OSF
  [doi:10.17605/OSF.IO/HYS58](https://doi.org/10.17605/OSF.IO/HYS58)) is unchanged. Any
  comparison with these gauges is secondary and exploratory.
- Station reports are often 3-hourly or 6-hourly rather than hourly; a gauge comparison must
  state how wet hours or wet periods are defined from them.

## Text for the OSF amendment (to be filed before unblinding)

> **Amendment 1 (date).** (1) Section 4.1 states the wet-hour rule as ≥ 0.1 mm. The frozen
> models were trained with ERA5 precipitation > 0.1 mm/h, and prospective scoring uses the same
> rule so that training and evaluation match. (2) Section P0-2 states that final-fold training
> ended in August 2025; the coefficient file shows 11 July 2025 (10,416 hours per city).
> (3) A secondary, exploratory analysis is added: Models A, B and C will also be scored against
> rainfall from the nearest GHCNh station within 25 km of each city (station map fixed on
> its first build, before any prospective outcome was examined), using the same scores,
> daily-block bootstrap and seed as the primary analysis, with wet periods defined from the
> station's reporting interval. This analysis carries no confirmatory claim. No outcome data
> had been examined when this amendment was filed. No other part of the protocol changes.
