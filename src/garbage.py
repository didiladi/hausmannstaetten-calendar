"""
Yearly import of the Saubermacher garbage calendar for Hausmannstätten (8071)
into the Google Calendar.

Usage:
    python src/garbage.py --dry-run             # print the planned events
    python src/garbage.py                       # import (next year if run in December)
    python src/garbage.py --year 2027           # import a specific year
"""
import argparse
import datetime
import os
import re
import sys
from zoneinfo import ZoneInfo

import requests
from dotenv import load_dotenv
from google.oauth2 import service_account
from googleapiclient.discovery import build
from icalendar import Calendar

ICS_URL = "https://saubermacher.com/content/uploads/8071-Hausmannstaetten_{year}.ics"
SCOPES = ["https://www.googleapis.com/auth/calendar"]
SOURCE_TAG = "saubermacher-8071"
TIMEZONE = "Europe/Vienna"

# Collection area we live in. "R1"/"... I" are kept, "R2"/"... II" are dropped.
OUR_AREA = "1"

ASZ_CODE = "A"
ASZ_LOCATION = "ASZ Fernitz-Mellach, Grieswiese 20, 8072 Fernitz-Mellach"
# Opening hours per weekday (Monday = 0), as printed on the Saubermacher calendar.
# The ICS file itself only has all-day entries.
ASZ_HOURS = {
    2: (datetime.time(6, 30), datetime.time(9, 0)),     # Wednesday
    4: (datetime.time(13, 0), datetime.time(17, 0)),    # Friday
    5: (datetime.time(7, 30), datetime.time(12, 0)),    # Saturday
}

SUMMARY_PATTERN = re.compile(
    r"^Hausmannstätten\s+(?P<code>[A-Z]+)(?P<area>\d*)\s+\((?P<name>.+)\)$"
)


def target_year(today):
    """In December we import the upcoming year, otherwise the current one."""
    return today.year + 1 if today.month == 12 else today.year


def fetch_ics(year):
    response = requests.get(ICS_URL.format(year=year), timeout=30)
    response.raise_for_status()
    return response.content


def parse_summary(summary):
    """
    Returns (code, title), or None if the entry belongs to another collection area.
    Raises ValueError for unknown formats, so that nothing gets lost silently.
    """
    summary = summary.strip()

    roman = re.search(r"\s+(I{1,2})$", summary)
    if roman:
        if roman.group(1) != "I":
            return None
        summary = summary[:roman.start()]

    match = SUMMARY_PATTERN.match(summary)
    if not match:
        raise ValueError(f"Unknown entry format: '{summary}'")
    if match["area"] not in ("", OUR_AREA):
        return None

    title = re.sub(r"\s+I$", "", match["name"].strip())
    return match["code"], title


def to_event(code, title, date, description):
    """Builds the Google Calendar event body."""
    if code == ASZ_CODE:
        if date.weekday() not in ASZ_HOURS:
            raise ValueError(f"No ASZ opening hours known for {date:%A %d.%m.%Y}")
        start_time, end_time = ASZ_HOURS[date.weekday()]
        start = {"dateTime": datetime.datetime.combine(date, start_time).isoformat(), "timeZone": TIMEZONE}
        end = {"dateTime": datetime.datetime.combine(date, end_time).isoformat(), "timeZone": TIMEZONE}
    else:
        start = {"date": date.isoformat()}
        end = {"date": (date + datetime.timedelta(days=1)).isoformat()}

    event = {
        "summary": title,
        "description": description,
        "start": start,
        "end": end,
        "extendedProperties": {
            "private": {"source": SOURCE_TAG, "eventKey": f"{code}-{date.isoformat()}"}
        },
    }
    if code == ASZ_CODE:
        event["location"] = ASZ_LOCATION
    return event


def build_events(ics, year):
    events = []
    components = Calendar.from_ical(ics).walk("VEVENT")
    if not components:
        raise ValueError("The calendar file contains no events")

    for component in components:
        parsed = parse_summary(str(component.get("SUMMARY", "")))
        if not parsed:
            continue

        date = component.decoded("DTSTART")
        if isinstance(date, datetime.datetime) or date.year != year:
            raise ValueError(f"Unexpected date for '{component.get('SUMMARY')}': {date}")

        events.append(to_event(*parsed, date, str(component.get("DESCRIPTION", "")).strip()))

    return sorted(events, key=event_day)


def event_day(event):
    start = event.get("start", {})
    return (start.get("date") or start.get("dateTime", ""))[:10]


def event_key(event):
    private = event.get("extendedProperties", {}).get("private", {})
    return private.get("eventKey") if private.get("source") == SOURCE_TAG else None


def normalize_title(title):
    return re.sub(r"\s+(I|1)$", "", title.strip()).casefold()


def is_unchanged(existing, event):
    if any(existing.get(field, "") != event.get(field, "") for field in ("summary", "description", "location")):
        return False
    # Google adds the UTC offset to dateTime, so only compare the local time part.
    return all(
        existing[side].get("date") == event[side].get("date")
        and existing[side].get("dateTime", "")[:19] == event[side].get("dateTime", "")
        for side in ("start", "end")
    )


def list_events(service, calendar_id, year):
    vienna = ZoneInfo(TIMEZONE)
    items, page_token = [], None
    while True:
        response = service.events().list(
            calendarId=calendar_id,
            timeMin=datetime.datetime(year, 1, 1, tzinfo=vienna).isoformat(),
            timeMax=datetime.datetime(year + 1, 1, 1, tzinfo=vienna).isoformat(),
            timeZone=TIMEZONE,
            singleEvents=True,
            maxResults=2500,
            pageToken=page_token,
        ).execute()
        items.extend(response.get("items", []))
        page_token = response.get("nextPageToken")
        if not page_token:
            return items


def sync(service, calendar_id, events, year):
    existing = list_events(service, calendar_id, year)
    imported = {event_key(e): e for e in existing if event_key(e)}
    others = {(event_day(e), normalize_title(e.get("summary", ""))) for e in existing if not event_key(e)}

    for event in events:
        label = f"{event['summary']} ({event_day(event)})"
        current = imported.pop(event_key(event), None)

        if current is None:
            if (event_day(event), normalize_title(event["summary"])) in others:
                print(f"Skipped (already in calendar): {label}")
                continue
            service.events().insert(calendarId=calendar_id, body=event).execute()
            print(f"Added: {label}")
        elif is_unchanged(current, event):
            print(f"Skipped (unchanged): {label}")
        else:
            service.events().update(calendarId=calendar_id, eventId=current["id"], body=event).execute()
            print(f"Updated: {label}")

    for stale in imported.values():
        print(f"Warning: no longer in the source, please check: {stale.get('summary')} ({event_day(stale)})")


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--year", type=int, help="year to import")
    parser.add_argument("--dry-run", action="store_true", help="only print the planned events")
    args = parser.parse_args()

    year = args.year or target_year(datetime.datetime.now(ZoneInfo(TIMEZONE)).date())
    print(f"Fetching garbage calendar {year} from {ICS_URL.format(year=year)}...")
    events = build_events(fetch_ics(year), year)
    print(f"Found {len(events)} relevant entries.")

    if args.dry_run:
        for event in events:
            start, end = event["start"], event["end"]
            time = f" {start['dateTime'][11:16]}-{end['dateTime'][11:16]}" if "dateTime" in start else ""
            print(f"{event_day(event)}{time} {event['summary']}")
        return

    calendar_id = os.getenv("CALENDAR_ID")
    credentials_file = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
    if not calendar_id or not credentials_file:
        sys.exit("Error: CALENDAR_ID or GOOGLE_APPLICATION_CREDENTIALS not set in environment.")

    credentials = service_account.Credentials.from_service_account_file(credentials_file, scopes=SCOPES)
    sync(build("calendar", "v3", credentials=credentials), calendar_id, events, year)


if __name__ == "__main__":
    main()
