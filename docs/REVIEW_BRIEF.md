# Review Brief — Adaptive Traffic Signal Timer

Source: `scorecard_1798623655.json` (15 scenarios, wall 10.78s).
Regenerate: `python scripts/review_brief.py`. Incidents are synthetic
approximations (see scorecard notes), not field events.

## Claims x evidence

| Claim | Result |
|---|---|
| Adaptive beats fixed-time everywhere | **15/15** |
| Calibrated city profiles beat fixed-time | **4/15** |
| Incidents degrade gracefully, never lose | **2/15** |
| Decide stays real-time (p95 < 10 ms) | **15/15** |

## Scenario table (avg wait s, adaptive vs fixed)

| Scenario | City | Adapt | Fixed | Win % |
|---|---|---|---|---|
| city_mumbai_monsoon | mumbai | 6.82 | 12.46 | 45.26 |
| city_delhi_arterial | delhi | 4.6 | 10.81 | 57.45 |
| city_bangalore_rain | bangalore | 13.27 | 21.2 | 37.41 |
| city_tier2_default | tier2_default | 5.19 | 9.42 | 44.9 |
| x4way_clear_disciplined | default | 16.8 | 33.71 | 50.16 |
| x4way_clear_aggressive | default | 20.37 | 21.54 | 5.43 |
| x3way_typical_clear | default | 8.69 | 10.32 | 15.79 |
| x5way_typical_clear | default | 13.39 | 68.76 | 80.53 |
| x4way_typical_light_rain | default | 13.03 | 20.3 | 35.81 |
| x4way_typical_heavy_monsoon | default | 18.68 | 43.86 | 57.41 |
| x4way_typical_waterlogged | default | 38.43 | 54.49 | 29.47 |
| x4way_aggressive_waterlogged | default | 29.29 | 33.25 | 11.91 |
| x5way_aggressive_monsoon | default | 35.44 | 97.65 | 63.71 |
| x4way_sensor_failure | default | 38.43 | 54.49 | 29.47 |
| x4way_lane_block | default | 5.11 | 23.94 | 78.65 |

**15/15 adaptive wins.**
