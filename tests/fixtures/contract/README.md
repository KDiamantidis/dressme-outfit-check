# Recorded API responses (contract fixtures)

Real responses from Google Places API (New) and Open-Meteo, recorded on 12 Dec 2026
(5 Places calls, 4 Open-Meteo calls). The tests in `tests/test_contract.py` run our parsers on them,
so a change in the real response shape shows up as a failing test.

To follow the Google Maps Platform terms and to keep reviewers' personal data out of the repo,
review texts were replaced with short made-up texts (same language codes), and author names,
author photos and Maps links were removed. Field names and structure are unchanged.
