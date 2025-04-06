import os
import requests
from bs4 import BeautifulSoup
from google.oauth2 import service_account
from googleapiclient.discovery import build
import datetime

def fetch_calendar_events(url):
    response = requests.get(url)
    if response.status_code != 200:
        print(f"Failed to fetch the page: {response.status_code}")
        return []

    soup = BeautifulSoup(response.content, 'html.parser')
    events = []

    for event_div in soup.select('.article'):
        title = event_div.select_one('span[itemprop="name"]').text.strip()
        if title == "Gemeinderatssitzung" or title.endswith("II"):
            continue  # Skip this event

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
    try:
        if ' - ' in date_str:
            date_part, time_part = date_str.split('   ')
            start_time, end_time = time_part.split(' - ')
            start_datetime = datetime.datetime.strptime(f"{date_part} {start_time}", '%d.%m.%Y %H:%M')
            end_datetime = datetime.datetime.strptime(f"{date_part} {end_time}", '%d.%m.%Y %H:%M')
            return start_datetime, end_datetime
        else:
            return datetime.datetime.strptime(date_str, '%d.%m.%Y %H:%M Uhr')
    except ValueError:
        return datetime.datetime.strptime(date_str, '%d.%m.%Y').date()

def save_to_google_calendar(events):
    calendar_id = os.getenv('CALENDAR_ID')
    credentials_file = os.getenv('GOOGLE_APPLICATION_CREDENTIALS')
    
    SCOPES = ['https://www.googleapis.com/auth/calendar']
    credentials = service_account.Credentials.from_service_account_file(credentials_file, scopes=SCOPES)
    service = build('calendar', 'v3', credentials=credentials)

    for event in events:
        try:
            parsed_date = parse_date(event['date_time'])
            print(f"Original parsed date: {parsed_date}")  # Debugging information

            if isinstance(parsed_date, tuple):
                start_datetime, end_datetime = parsed_date
                event_body = {
                    'summary': event['title'],
                    'description': event['description'],
                    'start': {
                        'dateTime': start_datetime.isoformat(),
                        'timeZone': 'Europe/Vienna',
                    },
                    'end': {
                        'dateTime': end_datetime.isoformat(),
                        'timeZone': 'Europe/Vienna',
                    },
                    'location': event['location']
                }            
            elif parsed_date.isoformat().count('T') == 1:
                # Timed event with only start time
                event_body = {
                    'summary': event['title'],
                    'description': event['description'],
                    'start': {
                        'dateTime': parsed_date.isoformat(),
                        'timeZone': 'Europe/Vienna',
                    },
                    'end': {
                        'dateTime': (parsed_date + datetime.timedelta(hours=1)).isoformat(),
                        'timeZone': 'Europe/Vienna',
                    },
                    'location': event['location']
                }
            else:
                # All-day event
                event_body = {
                    'summary': event['title'],
                    'description': event['description'],
                    'start': {
                        'date': parsed_date.isoformat(),
                    },
                    'end': {
                        'date': (parsed_date + datetime.timedelta(days=1)).isoformat(),
                    },
                    'location': event['location']
                }                

            print(f"Attempting to insert event: {event_body}")  # Debugging information

            existing_events = service.events().list(calendarId=calendar_id, q=event['title']).execute()
            for e in existing_events.get('items', []):
                print(f"Existing event: {e['summary']}, {e['start'].get('dateTime')}, {e['start'].get('date')}")
                #service.events().delete(calendarId=calendar_id, eventId=e['id']).execute()

            if not any(e['summary'] == event['title'] and ((e['start'].get('dateTime') == event_body['start'].get('dateTime') and event_body['start'].get('dateTime') != None) or e['start'].get('date') == event_body['start'].get('date')) for e in existing_events.get('items', [])):
                
                service.events().insert(calendarId=calendar_id, body=event_body).execute()
                print(f"Event '{event['title']}' added to Google Calendar.")
            else:
                print(f"Event '{event['title']}' already exists in Google Calendar.")

            print(f"---------------")
        except Exception as e:
            print(f"An error occurred: {e}")

if __name__ == "__main__":
    url = "https://hausmannstaetten.gv.at/terminkalender"
    events = fetch_calendar_events(url)
    save_to_google_calendar(events)