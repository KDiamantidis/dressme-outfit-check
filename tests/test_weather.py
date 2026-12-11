from datetime import date

import httpx
import respx

from app.tools.weather import FORECAST_URL, bring_hint, get_weather_window, make_window

TODAY = date(2026, 12, 11)


def forecast(times, temps, feels, probs, precip, wind):
    return {
        "timezone": "Europe/Oslo",
        "hourly": {
            "time": times,
            "temperature_2m": temps,
            "apparent_temperature": feels,
            "precipitation_probability": probs,
            "precipitation": precip,
            "wind_speed_10m": wind,
        },
    }


def test_make_window_crosses_midnight():
    assert make_window("2026-12-12", "23:00", "03:00") == ("2026-12-12T23:00", "2026-12-13T03:00")
    assert make_window("2026-12-12", "19:00", "22:30") == ("2026-12-12T19:00", "2026-12-12T22:30")


@respx.mock
def test_window_finds_coldest_and_wettest_hour():
    times = [f"2026-12-12T{h:02d}:00" for h in range(20, 24)] + [f"2026-12-13T{h:02d}:00" for h in range(0, 6)]
    temps = [6, 5, 5, 4, 3, 3, 2, 1, 1, 0]
    feels = [3, 2, 2, 1, 0, -1, -2, -3, -4, -5]
    probs = [10, 10, 20, 30, 70, 60, 40, 30, 10, 0]
    precip = [0, 0, 0, 0.2, 1.1, 0.5, 0, 0, 0, 0]
    wind = [10, 12, 15, 18, 25, 33, 20, 15, 10, 8]
    route = respx.get(FORECAST_URL).mock(
        return_value=httpx.Response(200, json=forecast(times, temps, feels, probs, precip, wind))
    )

    w = get_weather_window(59.9, 10.7, "2026-12-12T23:00", "2026-12-13T03:00", today=TODAY)

    params = route.calls.last.request.url.params
    assert params["timezone"] == "auto"
    assert params["start_date"] == "2026-12-12" and params["end_date"] == "2026-12-13"
    assert "apparent_temperature" in params["hourly"]

    assert w.available
    assert [h.time[11:13] for h in w.hours] == ["23", "00", "01", "02", "03"]
    assert w.min_temp_c == 1
    assert w.min_feels_like_c == -3 and w.coldest_time == "2026-12-13T03:00"
    assert w.max_rain_probability == 70 and w.wettest_time == "2026-12-13T00:00"
    assert w.total_precipitation_mm == 1.8
    assert w.max_wind_kmh == 33
    assert "coat" in w.bring and "rain" in w.bring and "windy" in w.bring
    assert "03:00" in w.bring


def test_too_far_ahead_has_clear_message_and_no_http_call():
    with respx.mock(assert_all_called=False) as mock:
        route = mock.get(FORECAST_URL)
        w = get_weather_window(59.9, 10.7, "2027-02-01T23:00", "2027-02-02T03:00", today=TODAY)
        assert not route.called
    assert not w.available
    assert "16 days" in w.message


def test_past_date_message():
    w = get_weather_window(59.9, 10.7, "2026-11-01T23:00", "2026-11-02T03:00", today=TODAY)
    assert not w.available and "past" in w.message


def test_bring_hint_levels():
    assert "Mild" in bring_hint(20, 0, 0, 5)
    assert "jacket" in bring_hint(8, 0, 0, 5)
    assert "winter coat" in bring_hint(-10, 0, 0, 5)
    assert "rain is likely" in bring_hint(15, 80, 2, 5)
    assert bring_hint(None, None, None, None) == ""


@respx.mock
def test_geocode_city():
    from app.tools.weather import GEOCODE_URL, geocode_city

    respx.get(GEOCODE_URL).mock(return_value=httpx.Response(200, json={"results": [
        {"name": "Trondheim", "country": "Norway", "latitude": 63.43, "longitude": 10.39}]}))
    assert geocode_city("Trondheim") == (63.43, 10.39, "Trondheim, Norway")
    respx.get(GEOCODE_URL).mock(return_value=httpx.Response(200, json={}))
    assert geocode_city("Nowhere") is None
