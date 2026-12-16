# Retrospective gauge comparison: read this first

**Status: the gauge scores in this folder are biased and must not be cited as evidence
for or against any model.** The ERA5 parity check is valid.

## What is valid

`era5_parity.csv` rebuilds the 2024-05..2025-08 rolling-origin benchmark from a fresh pull of
the Open-Meteo historical forecast archive and the Open-Meteo ERA5 archive. City Brier scores
match `src/data/city-summary.json` exactly for Models A and B and within 0.00004 for Model C
in all 19 cities, an independent reproduction of the published retrospective results.

## What is not valid, and why

`gauge_city_scores.csv` and `gauge_summary.json` score the models against NOAA GHCNh station
reports. In these records the precipitation group is usually absent when no rain fell: at
Science Garden (RPM00098430), only 426 of about 2,850 three-hourly reports in 2025 carry a
3-hour amount, and the file does not say whether a blank means "no rain" or "not observed".
Dropping blanks keeps mostly wet windows (wet rates of 60-91% against roughly 20-30% expected),
leaves 148-348 windows per city instead of about 1,900, and makes the model ranking depend on
how hourly forecasts are combined (Model C beat raw in 12 of 12 cities under one combination
and 6 of 12 under the other). Treating blanks as dry would be equally unjustified.

## Next step

A valid gauge comparison needs records in which dry periods are explicit, such as the DOST-ASTI
automated rain gauges (continuous tipping-bucket logs, 0.5 mm per tip). The collector and
scoring scripts can switch source once access is granted. The preregistered primary analysis
against ERA5 is unaffected.
