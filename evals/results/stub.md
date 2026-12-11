# Evaluation results: stub

Run 2026-12-12 00:52 Oslo time. `python scripts/run_evals.py --mode stub`.
RAW = the model's own answer; FINAL = what the user sees after the code guardrails.

| Scenario | Score | Conf. | RAW checks | FINAL checks | Guardrail fixes | Time |
|---|---|---|---|---|---|---|
| casual_at_vog | 74 | high | 10/12 | 3/3 | 2 | 0.1 s |
| casual_at_workwork | 86 | medium | 12/12 | 4/4 | 0 | 0.0 s |
| dressy_at_workwork | 58 | medium | 11/12 | 2/2 | 1 | 0.0 s |
| flat_lay_at_vog | 60 | high | 11/12 | 3/3 | 0 | 0.0 s |
| no_people_photos | 80 | low | 12/12 | 2/2 | 0 | 0.0 s |
| freezing_night | 84 | medium | 12/12 | 2/2 | 0 | 0.0 s |
| rain | 72 | high | 12/12 | 2/2 | 0 | 0.0 s |
| summer_photos | 62 | high | 12/12 | 2/2 | 0 | 0.0 s |

## Failed checks

- **casual_at_vog** (RAW): one change in main_change
- **casual_at_vog** (RAW): score 82 not above band 50-74 (nor > 15 below)
- casual_at_vog guardrail: main change had two changes; moved the second to alternatives
- casual_at_vog guardrail: score 82 moved to 74 (formality band 50-74)
- **dressy_at_workwork** (RAW): alternatives never repeat the main item
- dressy_at_workwork guardrail: alternative 'Grey suede sneakers again' only repeated the main change or used unknown ids
- **flat_lay_at_vog** (RAW): fit judged only from a worn photo

## Main changes

- **casual_at_vog** (74, high): A bit too relaxed for VOG CLUB — *Swap the grey hoodie for your black silk blouse*
- **casual_at_workwork** (86, medium): Fits right in — just bring a warm layer — *Wear your black leather jacket over the hoodie*
- **dressy_at_workwork** (58, medium): Sharp, but dressier than this arcade bar — *Swap the tan brogues for your grey suede sneakers*
- **flat_lay_at_vog** (60, high): Close — one smarter piece will do it — *Swap the black t-shirt for your pale pink dress shirt*
- **no_people_photos** (80, low): Probably fine for Blå — but I am not sure — *Add your black leather jacket*
- **freezing_night** (84, medium): Right style — but you need a real coat tonight — *Wear your navy wool overcoat*
- **rain** (72, high): Casual is right — but dress for rain — *Swap the denim shorts for your dark indigo jeans*
- **summer_photos** (62, high): Nearly there — one smarter piece — *Swap the grey hoodie for your dark striped button-up shirt*
