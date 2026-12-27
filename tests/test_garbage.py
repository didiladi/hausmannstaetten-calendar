import datetime
import os
import sys
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import garbage  # noqa: E402


def ics(*entries):
    blocks = "".join(
        f"BEGIN:VEVENT\r\nUID:{i}\r\nSUMMARY:Hausmannstätten {summary}\r\n"
        f"DTSTART;VALUE=DATE:{date}\r\nDESCRIPTION:Info\r\nEND:VEVENT\r\n"
        for i, (summary, date) in enumerate(entries)
    )
    return f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\n{blocks}END:VCALENDAR\r\n".encode()


def test_keeps_area_one_and_removes_postfix():
    events = garbage.build_events(ics(
        ("R1 (Restmüll)", "20270105"),
        ("R2 (Restmüll)", "20270107"),
        ("P1 (Altpapier)", "20270208"),
        ("P2 (Altpapier)", "20270209"),
        ("GR1 (Gefäßreinigung Restmüll)", "20270720"),
        ("GR2 (Gefäßreinigung Restmüll)", "20270721"),
        ("B (Bioabfall)", "20270113"),
    ), 2027)

    assert [(garbage.event_day(e), e["summary"]) for e in events] == [
        ("2027-01-05", "Restmüll"),
        ("2027-01-13", "Bioabfall"),
        ("2027-02-08", "Altpapier"),
        ("2027-07-20", "Gefäßreinigung Restmüll"),
    ]


@pytest.mark.parametrize("summary, expected", [
    ("R (Restmüll I)", ("R", "Restmüll")),
    ("R (Restmüll) I", ("R", "Restmüll")),
    ("R (Restmüll) II", None),
])
def test_roman_postfix(summary, expected):
    assert garbage.parse_summary(f"Hausmannstätten {summary}") == expected


@pytest.mark.parametrize("date, start, end", [
    ("20270310", "2027-03-10T06:30:00", "2027-03-10T09:00:00"),  # Wednesday
    ("20270115", "2027-01-15T13:00:00", "2027-01-15T17:00:00"),  # Friday
    ("20270109", "2027-01-09T07:30:00", "2027-01-09T12:00:00"),  # Saturday
])
def test_asz_times(date, start, end):
    event = garbage.build_events(ics(("A (Altstoffsammelzentrum)", date)), 2027)[0]

    assert event["start"] == {"dateTime": start, "timeZone": "Europe/Vienna"}
    assert event["end"] == {"dateTime": end, "timeZone": "Europe/Vienna"}
    assert event["location"] == garbage.ASZ_LOCATION


@pytest.mark.parametrize("content", [
    ics(("A (Altstoffsammelzentrum)", "20270111")),  # Monday, no known hours
    ics(("R1 (Restmüll)", "20260105")),              # wrong year
    ics(),
    ics(("Something new", "20270105")),
])
def test_fails_instead_of_guessing(content):
    with pytest.raises(ValueError):
        garbage.build_events(content, 2027)


def test_target_year():
    assert garbage.target_year(datetime.date(2026, 12, 15)) == 2027
    assert garbage.target_year(datetime.date(2027, 1, 2)) == 2027


def service_with(*existing):
    service = MagicMock()
    service.events().list().execute.return_value = {"items": list(existing)}
    service.reset_mock()
    return service


def test_sync_inserts_missing_events():
    events = garbage.build_events(ics(("R1 (Restmüll)", "20270105")), 2027)
    service = service_with()

    garbage.sync(service, "cal", events, 2027)

    service.events().insert.assert_called_once_with(calendarId="cal", body=events[0])


def test_sync_is_idempotent():
    events = garbage.build_events(ics(
        ("R1 (Restmüll)", "20270105"),
        ("A (Altstoffsammelzentrum)", "20270109"),
    ), 2027)
    # Google returns dateTime values including the UTC offset.
    stored = [{**e, "id": str(i)} for i, e in enumerate(events)]
    stored[1] = {
        **stored[1],
        "start": {"dateTime": "2027-01-09T07:30:00+01:00"},
        "end": {"dateTime": "2027-01-09T12:00:00+01:00"},
    }
    service = service_with(*stored)

    garbage.sync(service, "cal", events, 2027)

    service.events().insert.assert_not_called()
    service.events().update.assert_not_called()


def test_sync_updates_changed_events():
    events = garbage.build_events(ics(("R1 (Restmüll)", "20270105")), 2027)
    service = service_with({**events[0], "id": "1", "description": "old"})

    garbage.sync(service, "cal", events, 2027)

    service.events().update.assert_called_once_with(calendarId="cal", eventId="1", body=events[0])


def test_sync_skips_events_added_by_others():
    events = garbage.build_events(ics(("R1 (Restmüll)", "20270105")), 2027)
    service = service_with({"summary": "Restmüll I", "start": {"date": "2027-01-05"}})

    garbage.sync(service, "cal", events, 2027)

    service.events().insert.assert_not_called()
