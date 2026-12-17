import time

import requests

from config import API_KEY, BASE_URL


class HotelAPI:
    """REST client for the hotel simulation API."""

    def __init__(self):
        if not API_KEY:
            raise ValueError(
                "Hotel API key is missing. Set HOTEL_API_KEY in .env."
            )
        if not BASE_URL:
            raise ValueError(
                "Hotel API URL is missing. Set HOTEL_API_URL in .env."
            )

        self.base_url = BASE_URL.rstrip("/")
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {API_KEY}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            }
        )

        self.minimum_request_interval = 0.25
        self.last_request_time = 0.0

    def request(self, method, endpoint, params=None, data=None):
        elapsed = time.monotonic() - self.last_request_time
        if elapsed < self.minimum_request_interval:
            time.sleep(self.minimum_request_interval - elapsed)

        url = f"{self.base_url}/{endpoint.lstrip('/')}"

        try:
            response = self.session.request(
                method=method.upper(),
                url=url,
                params=params,
                json=data,
                timeout=(5, 15),
            )
            self.last_request_time = time.monotonic()

            if not response.ok:
                details = response.text.strip()
                if len(details) > 1000:
                    details = details[:1000] + "..."

                message = (
                    f"Hotel API returned HTTP {response.status_code} "
                    f"for {endpoint}."
                )
                if details:
                    message += f" Server response: {details}"

                raise RuntimeError(message)

            if response.status_code == 204 or not response.content:
                return {}

            try:
                return response.json()
            except ValueError as error:
                raise RuntimeError(
                    f"Hotel API returned invalid JSON for {endpoint}."
                ) from error

        except requests.exceptions.RequestException as error:
            raise RuntimeError(f"Hotel API request failed: {error}") from error

    def get_status(self):
        return self.request("GET", "/status")

    def get_rooms(self):
        return self.request("GET", "/rooms")

    def get_bookings(self):
        return self.request("GET", "/bookings")

    def get_events(self, after=0):
        return self.request("GET", "/events", params={"after": after})

    def assign_room(self, booking_id, room):
        return self.request(
            "POST",
            "/assign",
            data={"booking_id": booking_id, "room": room},
        )

    def clean_room(self, room):
        return self.request("POST", "/clean", data={"room": room})

    def repair_room(self, room):
        return self.request("POST", "/repair", data={"room": room})

    def reply_message(self, message_id, text, topics, escalate):
        return self.request(
            "POST",
            "/reply",
            data={
                "message_id": message_id,
                "text": text,
                "topics": topics,
                "escalate": bool(escalate),
            },
        )