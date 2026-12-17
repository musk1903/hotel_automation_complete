import json
import logging
import time
from pathlib import Path

from api import HotelAPI
from config import (
    POLL_INTERVAL,
    STATUS_CHECK_INTERVAL,
    validate_config,
)
from hotel import HotelManager, get_items


def day_is_finished(status):
    """Check whether the API reports that the hotel day has finished."""
    if not isinstance(status, dict):
        return False

    data = status.get("data", status)
    if not isinstance(data, dict):
        return False

    return data.get("finished") is True or data.get("day_finished") is True


def main():
    # Create the folder before configuring logging to write inside it.
    Path("logs").mkdir(parents=True, exist_ok=True)

    logging.basicConfig(
        filename="logs/automation.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    print("=" * 60)
    print("AUTONOMOUS HOTEL MANAGEMENT SYSTEM")
    print("=" * 60)

    validate_config()
    api = HotelAPI()
    hotel = HotelManager(api)

    print("\nConnecting to hotel API...")
    status = api.get_status()
    print("Hotel connection successful.")
    print(json.dumps(status, indent=2))

    # Stop before requesting bookings if this day has already ended.
    if day_is_finished(status):
        print(
            "\nThe hotel day has already ended. "
            "Start a new hotel day before running automation."
        )
        return

    # Load bookings before processing new events.
    hotel.refresh_bookings()

    event_cursor = hotel.event_cursor
    last_status_check = 0.0
    consecutive_errors = 0

    print("\nHotel automation is ready.")
    print("Keep this program running while the hotel day is active.")

    while True:
        try:
            response = api.get_events(after=event_cursor)
            events = get_items(response, "events", "items")

            for event in events:
                if not isinstance(event, dict):
                    continue

                event_id = event.get("event_id")

                # Process the event before advancing the cursor.
                hotel.process_event(event)

                # Event IDs may be text, such as "E1"; keep them as-is.
                if event_id is not None:
                    event_cursor = event_id
                    hotel.event_cursor = event_cursor
                    hotel.save_state()

            hotel.retry_waiting_arrivals()
            hotel.process_cleaning()
            hotel.process_repairs()

            now = time.monotonic()
            if now - last_status_check >= STATUS_CHECK_INTERVAL:
                status = api.get_status()
                last_status_check = now

                if day_is_finished(status):
                    print("\nHotel day completed.")
                    print(json.dumps(status, indent=2))
                    break

            consecutive_errors = 0
            time.sleep(POLL_INTERVAL)

        except KeyboardInterrupt:
            print("\nAutomation stopped manually.")
            break

        except Exception as error:
            error_text = str(error).lower()

            # The API may return HTTP 410 from /events once the day is over.
            if (
                "http 410" in error_text
                and "/events" in error_text
                and "day is over" in error_text
            ):
                print("\nHotel day completed.")
                break

            consecutive_errors += 1
            delay = min(30, 2 ** min(consecutive_errors, 5))

            logging.exception("Automation loop failed")
            print(f"\nAutomation error: {error}. Retrying in {delay} seconds.")
            time.sleep(delay)


if __name__ == "__main__":
    main()