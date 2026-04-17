# Hausmannstätten Calendar sync

A Python utility to sync events from the [Hausmannstätten official website](https://hausmannstaetten.gv.at/terminkalender) to a Google Calendar.

## Overview
This project automatically scrapes local events from the Hausmannstätten community calendar and adds them to a specified Google Calendar. It includes smart filtering to exclude garbage collection events (which are often unreliable or redundant on the website) and prevents duplicate entries.

## Features
- **Automatic Scraping**: Fetches events directly from the official community calendar.
- **Smart Filtering**: Automatically filters out:
  - Garbage collection events (Restmüll, Bioabfall, etc.)
  - Council meetings (Gemeinderatssitzung)
  - Duplicate entries (e.g., area-specific duplicates marked with I/II)
- **Robust Date Parsing**: Handles various time formats used on the website.
- **Google Calendar Integration**: Syncs events seamlessly with your Google account.
- **Duplicate Prevention**: Checks for existing events before adding new ones to avoid clutter.
- **Automated Daily Sync**: Pre-configured GitHub Actions workflow runs the script automatically every day.

## Installation

1. Clone the repository.
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Set up your Google Cloud Project and download the service account `credentials.json`.

## Configuration

Set the following environment variables:
- `CALENDAR_ID`: Your Google Calendar ID.
- `GOOGLE_APPLICATION_CREDENTIALS`: Path to your `credentials.json` file.

Example `.env` or export:
```bash
export CALENDAR_ID="your_calendar_id@group.calendar.google.com"
export GOOGLE_APPLICATION_CREDENTIALS="path/to/credentials.json"
```

## Usage

Run the main script manually:
```bash
python src/main.py
```

## Automation

This project includes a GitHub Actions workflow (`.github/workflows/run_daily.yml`) that runs the sync automatically every day. To use it on your own fork:
1. Go to your repository's **Settings** > **Secrets and variables** > **Actions**.
2. Add a new repository secret named `CALENDAR_ID` with your Google Calendar ID.
3. Add a new repository secret named `GOOGLE_CREDENTIALS_JSON` with the *entire contents* of your `credentials.json` file.

## Contributing
Contributions are welcome! Please see the [CONTRIBUTING.md](CONTRIBUTING.md) file for guidelines and our [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).

## Future Improvements
- Automate garbage collection sync via Saubermacher API.
- Improve error reporting and logging.

## License
MIT License