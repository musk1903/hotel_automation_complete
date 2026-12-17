# Hotel Operations Automation

A Python command-line application that connects to the Azzurro Hotels hotel simulation API and automates routine front-desk and operations tasks during an active hotel day.

## What it does

The program polls the hotel API for events and responds to supported operational events:

- **Guest arrivals:** looks up the booking, checks room requirements and availability, then assigns the smallest suitable clean room.
- **Room availability:** loads booking records across the API's reported pages and retries arrivals when a booking or suitable room is temporarily unavailable.
- **Checkouts and housekeeping:** queues checked-out rooms for cleaning and starts work while observing the two-cleaner limit represented in the project logic.
- **Maintenance:** queues room repair requests and processes them one at a time.
- **Guest messages:** classifies common topics such as safety, refunds, room problems, noise, late arrival, early check-in, and lost property; sends a prepared reply and escalates safety and refund messages.
- **Notices:** writes special notices to a local log and displays them in the terminal for staff review.
- **Operational resilience:** spaces API requests, retries transient failures, logs errors, and saves selected progress data locally.

The application does not automatically move guests in response to notices. It displays those instructions for a person to act on because the supplied API client does not define a guest-move operation.

## Technology

- Python 3.10 or newer
- `requests` for HTTP communication with the hotel API
- `python-dotenv` for loading credentials from a local `.env` file
- Python standard library modules for event polling, queues, logging, and local state

## Project files

```text
hotel-automation/
├── api.py              # Authenticated API client and endpoint methods
├── config.py           # Environment configuration and validation
├── hotel.py            # Booking, room, cleaning, repair, message, and notice logic
├── main.py             # Program entry point and event polling loop
├── requirements.txt    # Python package dependencies
├── .env.example        # Example environment configuration (no real key)
├── .gitignore          # Excludes secrets, logs, and Python cache files
└── logs/               # Created at runtime for logs and saved state
```

## Requirements

- Python 3.10 or newer installed and available as `python` in your terminal.
- A valid hotel simulation API key.
- Access to the hotel task page and an active practice or assessment day.
- Internet access to reach the configured API URL.

## Setup

Open PowerShell in the project directory.

### 1. Create and activate a virtual environment (recommended)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation, you can install dependencies and run Python without activating the environment by using `python -m pip` and `python main.py` as shown below.

### 2. Install dependencies

```powershell
python -m pip install -r requirements.txt
```

### 3. Create the `.env` file

Copy `.env.example` to `.env`, then replace the placeholder with your private API key:

```dotenv
HOTEL_API_KEY=your_real_api_key_here
HOTEL_API_URL=https://ai-interview.azzurrohotels.com/api/hotel/v1
```

Keep `.env` private. It is excluded by `.gitignore`; never commit it to GitHub, paste it into chat, or include it in a screen recording. If a key is exposed, regenerate it with the service provider when possible.

### 4. Start a hotel day

Open the hotel task page and start a new practice or assessment day before launching the program. The API reports an error if no day is active or the day has already ended.

### 5. Run the program

From the project directory, run:

```powershell
python main.py
```

Keep the terminal open while the hotel day is active. Stop the program with `Ctrl+C` if necessary.

## Typical startup output

A successful connection prints the hotel status and begins polling for events. If the API reports that the day has already ended, the program exits with a message asking you to start a new day.

Useful terminal messages include:

- `Assigned room ...` — a room assignment request succeeded.
- `Cleaning started ...` / `Cleaning finished ...` — housekeeping activity.
- `Repair started ...` / `Repair finished ...` — maintenance activity.
- `Replied to message ...` — a guest message reply was accepted.
- `HOTEL NOTICE` — a notice needs review and may require a staff action.
- `HTTP 503` — the hotel API is temporarily unavailable; the program retries.
- `HTTP 410` with “day is over” — the hotel day has ended; the program stops normally.

## Logs and saved state

The program creates a `logs/` directory in the current project folder. Depending on the version in use, it may contain:

- `automation.log` — timestamped runtime errors and diagnostics.
- `notices.txt` — notices displayed during the run.
- `automation_state.json` — selected event and duplicate-protection state.

Do not edit these files while the program is running. They are local runtime data and are excluded from version control.

## API behavior and pagination

The bookings endpoint returns pagination metadata (`page` and `pages`). The client requests bookings page by page using the `page` query parameter and builds a lookup cache from the returned booking IDs. This behavior is based on the response shape observed in the practice environment. If the API reports a page that does not advance, inspect the terminal warning and confirm the endpoint's pagination parameter with the API provider before relying on the run.

The program recognizes common booking ID fields, including `booking_id`, `bookingId`, `reservation_id`, `reservationId`, and `id`. Booking and room assignment still depend on the API returning the fields expected by the room suitability logic.

## Troubleshooting

### “The hotel day has already ended”

Start a new day on the task page, then run `python main.py` again.

### HTTP 409 on `/status`

The API indicates that the current hotel-day state conflicts with the request, often because no day is running. Start the day on the task page.

### HTTP 503

The API says the hotel system is temporarily unavailable. The program retries, but it cannot make the remote service recover. Keep one instance running and avoid starting several copies.

### “Booking not found”

Check the booking pagination messages and booking ID samples. If the ID is not in the loaded pages, the API response or pagination parameter may differ from what the program expects. Do not assume that a guest was assigned a room unless the terminal confirms the assignment and the task page reflects it.

### Guests leave after waiting or room assignment remains at zero

Check for missing booking IDs, API errors, no suitable-room messages, and room type/cleanliness mismatches. A guest that cannot be matched to a booking or suitable available room may remain unassigned. Confirm behavior in a practice day before an assessment.

### Notice tasks

The program logs and displays notices, but does not automatically move guests or guarantee that notice-specific rooms remain empty and clean. Follow the task page's notice instructions or add a guest-move feature only after confirming a documented API operation and its request format.

### API key or configuration error

Confirm `.env` is in the same folder from which you run `main.py`, that it is named `.env` rather than `.env.txt`, and that `HOTEL_API_KEY` is set to a valid key.

## GitHub and secret safety

Before uploading the project:

1. Confirm `.env` is not staged or committed (`.gitignore` excludes it).
2. Do not include screenshots or logs that expose credentials or personal guest data.
3. Use a placeholder in `.env.example`; never put a real key there.
4. If a key has been shared publicly, rotate it if the provider allows.

## Scope and limitations

This is an API-driven automation prototype for a hotel simulation. It can only perform operations exposed by the API client. In particular:

- It cannot recover from a prolonged remote API outage.
- It does not invent a guest departure or room-move action.
- It displays notices for staff rather than automatically completing notice instructions.
- The correct booking page parameter and booking response fields should be confirmed against the service contract if the API behavior changes.
- A practice run is needed to verify actual room assignments, cleaning actions, message replies, and notice handling in the live environment.

