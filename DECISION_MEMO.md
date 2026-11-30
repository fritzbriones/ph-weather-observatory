# Decision Memo: Should Recalibrated Rainfall Probabilities Be Used Operationally?

**To:** Forecast users such as local disaster-risk offices, event planners and app developers · **Based on:** the frozen research results and pre-registered protocol in this repository · **Prepared:** November 2026

## Decision needed
Should users in the 19 covered Philippine cities switch from raw rainfall probabilities to the recalibrated Model C probabilities now?

## Recommendation
**Not yet.** Keep using the raw probabilities operationally until the pre-registered prospective test is scored. Adopt Model C only if it meets the success criterion declared in advance.

## Expected impact
In the historical (exploratory) evaluation, Model C improved the macro daily Brier score by **−0.0157** (95% CI −0.0189 to −0.0124) compared with raw probabilities, and improved on raw probabilities in **19 of 19 cities**. If that holds on new data, users would get better-calibrated rain probabilities in every city covered. The size of the operational benefit (for example fewer unnecessary preparations) is not estimated here.

## Evidence
- Rolling-origin, out-of-fold evaluation over 243 days per city, May 2024 – August 2025.
- Model C beat city-specific recalibration (Model B) by −0.0044 (95% CI −0.0052 to −0.0036) and was better in 18 of 19 cities (Cotabato City the exception).
- Paired daily-block bootstrap with 2,000 replicates.

## Why wait
- The historical period had already been inspected, so these results are **exploratory**.
- ERA5 is a gridded reference, not station ground truth, and lead-time provenance of the archived series cannot be verified.

## Decision rule (declared in advance)
At the close of the prospective window (**1 December 2026 – 29 May 2027**, Asia/Manila), adopt Model C if the 95% CI of the C-live minus A-live macro daily Brier difference lies **entirely below zero**. Otherwise, keep raw probabilities and report the null result.

## Next step
Let the automated archive run through the window, score it with the frozen models, and publish the outcome whichever way it goes (OSF registration doi:10.17605/OSF.IO/HYS58).
