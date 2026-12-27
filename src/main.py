import os
import requests
from bs4 import BeautifulSoup
from google.oauth2 import service_account
from googleapiclient.discovery import build
import datetime
import re
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Keywords to filter out garbage collection and other unwanted events
EXCLUDE_KEYWORDS = [
    "Bioabfall",
    "Restmüll",
    "Altpapier",
    "Sperrmüll",
    "Leicht- und Metallverpackung",
    "Gelber Sack",
    "Gemeinderatssitzung",
    "Grünschnitt",
    "Strauchschnitt",
    "Problemstoffe",
    "Christbaum",
    "Gefäßreinigung",
    "Altstoffsammelzentrum",
    "ASZ-Fernitz"
]

def fetch_calendar_events(url):
    response = requests.get(url)
    if response.status_code != 200:
        print(f"Failed to fetch the page: {response.status_code}")
        return []

    soup = BeautifulSoup(response.content, 'html.parser')
    events = []
    print(f"Filtering unwanted events from Hausmannstätten calendar...")

    for event_div in soup.select('.article'):
        name_tag = event_div.select_one('span[itemprop="name"]')
        if not name_tag:
            continue
            
        title = name_tag.text.strip()
        
        # Filter out unwanted events
        if any(keyword.lower() in title.lower() for keyword in EXCLUDE_KEYWORDS):
            print(f"Filtering out excluded event: {title}")
            continue
            
        # Specific filter for titles ending with II (usually area-specific duplicates)
        if title.endswith(" II") or title.endswith(" I"):
             continue

        date_time_str = event_div.select_one('time[itemprop="startDate"]').text.strip()
        description = event_div.select_one('div[itemprop="about"]').text.strip() if event_div.select_one('div[itemprop="about"]') else "No description"
        location = event_div.select_one('div[class="news-list-place"]').text.strip() if event_div.select_one('div[class="news-list-place"]') else "No location"
        link = event_div.select_one('a')['href'].strip() if event_div.select_one('a') else ""
        
        events.append({
            'title': title,
            'date_time': date_time_str,
            'description': description + f"\n\n https://hausmannstaetten.gv.at{link}",
            'location' : location
        })

    return events

def parse_date(date_str):
    """
    Parses various date and time formats from the Hausmannstätten calendar.
    Examples:
    - '18.04.2026   09:00-13:00'
    - '17.04.2026   18:00 Uhr'
    - '30.04.2026'
    """
    date_str = date_str.strip()
    try:
        # Handle formats with time ranges or specific times
        if '   ' in date_str:
            date_part, time_part = re.split(r'\s{2,}', date_str)
            time_part = time_part.replace(' Uhr', '').strip()
            
            if '-' in time_part:
                # Range: 09:00-13:00 or 09:00 - 13:00
                start_time, end_time = [t.strip() for t in time_part.split('-')]
                start_datetime = datetime.datetime.strptime(f"{date_part} {start_time}", '%d.%m.%Y %H:%M')
                end_datetime = datetime.datetime.strptime(f"{date_part} {end_time}", '%d.%m.%Y %H:%M')
                return start_datetime, end_datetime
            else:
                # Single time: 18:00
                dt = datetime.datetime.strptime(f"{date_part} {time_part}", '%d.%m.%Y %H:%M')
                return dt
        
        # Fallback to date only
        return datetime.datetime.strptime(date_str, '%d.%m.%Y').date()
        
    except Exception as e:
        print(f"Error parsing date '{date_str}': {e}")
        # Return just the date if possible
        try:
            date_match = re.search(r'\d{2}\.\d{2}\.\d{4}', date_str)
            if date_match:
                return datetime.datetime.strptime(date_match.group(), '%d.%m.%Y').date()
        except:
            pass
        return None

def save_to_google_calendar(events):
    calendar_id = os.getenv('CALENDAR_ID')
    credentials_file = os.getenv('GOOGLE_APPLICATION_CREDENTIALS')
    
    if not calendar_id or not credentials_file:
        print("Error: CALENDAR_ID or GOOGLE_APPLICATION_CREDENTIALS not set in environment.")
        return

    SCOPES = ['https://www.googleapis.com/auth/calendar']
    credentials = service_account.Credentials.from_service_account_file(credentials_file, scopes=SCOPES)
    service = build('calendar', 'v3', credentials=credentials)

    for event in events:
        try:
            parsed_date = parse_date(event['date_time'])
            if not parsed_date:
                continue

            if isinstance(parsed_date, tuple):
                start_datetime, end_datetime = parsed_date
                start = {'dateTime': start_datetime.isoformat(), 'timeZone': 'Europe/Vienna'}
                end = {'dateTime': end_datetime.isoformat(), 'timeZone': 'Europe/Vienna'}
            elif isinstance(parsed_date, datetime.datetime):
                start = {'dateTime': parsed_date.isoformat(), 'timeZone': 'Europe/Vienna'}
                end = {'dateTime': (parsed_date + datetime.timedelta(hours=1)).isoformat(), 'timeZone': 'Europe/Vienna'}
            else:
                # All-day event
                start = {'date': parsed_date.isoformat()}
                end = {'date': (parsed_date + datetime.timedelta(days=1)).isoformat()}

            event_body = {
                'summary': event['title'],
                'description': event['description'],
                'start': start,
                'end': end,
                'location': event['location']
            }

            # De-duplication logic
            # Search for events with the same title around the same time
            time_min = None
            if 'dateTime' in start:
                time_min = start['dateTime']
            else:
                time_min = datetime.datetime.combine(parsed_date, datetime.time.min).isoformat() + 'Z'

            existing_events = service.events().list(
                calendarId=calendar_id, 
                q=event['title'],
                timeMin=time_min
            ).execute()
            
            is_duplicate = False
            for e in existing_events.get('items', []):
                # Check if it's the exact same time/date
                if e.get('summary') == event['title']:
                    if e.get('start', {}).get('dateTime') == start.get('dateTime') or \
                       e.get('start', {}).get('date') == start.get('date'):
                        is_duplicate = True
                        break

            if not is_duplicate:
                service.events().insert(calendarId=calendar_id, body=event_body).execute()
                print(f"Added: {event['title']} ({event['date_time']})")
            else:
                print(f"Skipped (already exists): {event['title']} ({event['date_time']})")

        except Exception as e:
            print(f"Error processing event '{event['title']}': {e}")

if __name__ == "__main__":
    url = "https://hausmannstaetten.gv.at/terminkalender"
    print(f"Fetching events from {url}...")
    events = fetch_calendar_events(url)
    print(f"Found {len(events)} relevant events. Saving to Google Calendar...")
    save_to_google_calendar(events)