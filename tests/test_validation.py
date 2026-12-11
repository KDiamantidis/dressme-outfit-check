from datetime import date

import pytest

from app.validation import InputError, clean_text, parse_time, validate_check

TODAY = date(2026, 12, 12)


def ok(**kw):
    args = {"venue": "Work-Work", "city": "Trondheim", "day": "2026-12-12", "start": "23:00", "end": "03:00",
            "outfit_text": "black jeans", **kw}
    return validate_check(args.pop("venue"), args.pop("city"), args.pop("day"), args.pop("start"),
                          args.pop("end"), args.pop("outfit_text"), today=TODAY)


def test_normal_night_out_after_midnight():
    form = ok()
    assert (form.start, form.end, form.notes) == ("23:00", "03:00", ())


@pytest.mark.parametrize("value,expected", [("9:05", "09:05"), ("21:30:00", "21:30"), (" 23:00 ", "23:00")])
def test_time_formats(value, expected):
    assert parse_time(value) == expected


@pytest.mark.parametrize("bad", ["25:99", "24:00", "noon", "", "2300"])
def test_impossible_times(bad):
    with pytest.raises(InputError, match="like 23:00"):
        ok(start=bad)


def test_same_start_and_end():
    with pytest.raises(InputError, match="same"):
        ok(start="22:00", end="22:00")


def test_past_date_is_refused_but_yesterday_is_fine():
    ok(day="2026-12-11")  # time zones: the venue may still be on "yesterday"
    with pytest.raises(InputError, match="past"):
        ok(day="2026-12-01")


def test_far_dates():
    assert ok(day="2026-12-27").notes == ()  # day 16 still has a forecast
    form = ok(day="2027-01-20")
    assert len(form.notes) == 1 and "16 days" in form.notes[0]
    with pytest.raises(InputError, match="next year"):
        ok(day="2028-06-01")


@pytest.mark.parametrize("bad", ["", "12/12/2026", "2026-13-40"])
def test_bad_dates(bad):
    with pytest.raises(InputError, match="valid date"):
        ok(day=bad)


def test_missing_venue_or_city():
    with pytest.raises(InputError, match="venue name and the city"):
        ok(venue="   ")
    with pytest.raises(InputError):
        ok(city="\t")


def test_non_english_text_is_kept():
    form = ok(venue="Μπουζούκια Θεσσαλονίκη", city="Θεσσαλονίκη", outfit_text="svart jakke, blå jeans, hvite joggesko")
    assert form.venue == "Μπουζούκια Θεσσαλονίκη"
    assert form.outfit_text == "svart jakke, blå jeans, hvite joggesko"


def test_long_and_odd_text_is_cleaned():
    form = ok(outfit_text="a" * 5000, venue="Blå\x00 \x07 bar   ", city="Oslo")
    assert len(form.outfit_text) == 1000
    assert form.venue == "Blå bar"


def test_clean_text_normalises_unicode():
    decomposed = "Blå"  # 'å' written as a + combining ring
    assert clean_text(decomposed, 10) == "Blå"
