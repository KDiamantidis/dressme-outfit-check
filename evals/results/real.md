# Evaluation results: real

Run 2026-12-12 09:03 Oslo time. `python scripts/run_evals.py --mode real`.
RAW = the model's own answer; FINAL = what the user sees after the code guardrails.

| Scenario | Score | Conf. | RAW checks | FINAL checks | Guardrail fixes | Time |
|---|---|---|---|---|---|---|
| casual_at_vog | 65 | high | 12/12 | 3/3 | 0 | 4.1 s |
| dressy_at_workwork | 58 | medium | 11/12 | 2/2 | 1 | 3.3 s |
| flat_lay_at_vog | 72 | high | 12/12 | 3/3 | 0 | 3.4 s |
| no_people_photos | 85 | low | 12/12 | 2/2 | 0 | 3.5 s |
| summer_photos | 68 | medium | 11/12 | 2/2 | 1 | 3.2 s |

## Failed checks

- **dressy_at_workwork** (RAW): one change in main_change
- dressy_at_workwork guardrail: main change had two changes; moved the second to alternatives
- **summer_photos** (RAW): confidence not above the evidence
- summer_photos guardrail: confidence high capped to medium

## Main changes

- **casual_at_vog** (65, high): A bit too casual — swap the hoodie for a shirt and add a jacket — *Swap your grey hoodie for your pale pink button-up shirt.*
- **dressy_at_workwork** (58, medium): Overdressed — dress it down for a casual arcade bar — *Take off your charcoal blazer and pink dress shirt*
- **flat_lay_at_vog** (72, high): Great base — smarten up the shoes and top — *Swap your grey suede sneakers for your brown leather Chelsea boots*
- **no_people_photos** (85, low): Great fit for the room — just add a warm outer coat — *Add your navy wool overcoat before heading out*
- **summer_photos** (68, medium): Almost there — swap the hoodie for a shirt and add a warm coat — *Swap your grey hoodie for your dark striped button-up shirt*
