import json
import re
from collections import deque
from datetime import datetime
from pathlib import Path


def get_items(response, *possible_keys):
    """Extract a list from common API response shapes."""
    if isinstance(response, list):
        return response

    if not isinstance(response, dict):
        return []

    for key in possible_keys:
        value = response.get(key)
        if isinstance(value, list):
            return value

    data = response.get("data")
    if isinstance(data, list):
        return data

    if isinstance(data, dict):
        for key in possible_keys:
            value = data.get(key)
            if isinstance(value, list):
                return value

    return []


class HotelManager:
    def __init__(self, api):
        self.api = api
        self.booking_cache = {}

        self.cleaning_queue = deque()
        self.active_cleaning = set()
        self.repair_queue = deque()
        self.active_repair_room = None
        self.waiting_arrivals = set()

        self.handled_messages = set()
        self.notice_history = set()

        self.log_dir = Path("logs")
        self.log_dir.mkdir(exist_ok=True)
        self.state_file = self.log_dir / "automation_state.json"
        self.load_state()

    def load_state(self):
        """Restore event cursor and duplicate-protection IDs after a restart."""
        if not self.state_file.exists():
            self.event_cursor = 0
            return

        try:
            state = json.loads(self.state_file.read_text(encoding="utf-8"))
            self.event_cursor = state.get("event_cursor", 0)
            self.handled_messages = set(
                str(value) for value in state.get("handled_messages", [])
            )
            self.notice_history = set(
                str(value) for value in state.get("notice_history", [])
            )
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            print("Could not read saved state; starting with an empty state.")
            self.event_cursor = 0

    def save_state(self):
        """Save a bounded set of IDs and the latest event cursor."""
        state = {
            "event_cursor": self.event_cursor,
            "handled_messages": list(self.handled_messages)[-5000:],
            "notice_history": list(self.notice_history)[-5000:],
        }

        try:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            self.state_file.write_text(
                json.dumps(state, indent=2),
                encoding="utf-8",
            )
        except OSError as error:
            # A Windows file lock or permissions issue must not stop the run.
            print(f"Warning: could not save automation state: {error}")
            
    # ----------------------------- Booking data -----------------------------

    def refresh_bookings(self):
        response = self.api.get_bookings()

        if isinstance(response, dict):
            print(
                "DEBUG booking pagination:",
                response.get("page"),
                "of",
                response.get("pages"),
            )

        bookings = get_items(response, "bookings", "items")

        # Temporary diagnostics: show response structure and booking IDs.
        print("DEBUG bookings response type:", type(response).__name__)
        if isinstance(response, dict):
            print("DEBUG bookings response keys:", list(response.keys()))

        print("DEBUG bookings count:", len(bookings))
        print(
            "DEBUG booking ID samples:",
            [
                {
                    key: booking.get(key)
                    for key in (
                        "booking_id",
                        "bookingId",
                        "reservation_id",
                        "reservationId",
                        "id",
                    )
                    if key in booking
                }
                for booking in bookings[:5]
                if isinstance(booking, dict)
            ],
        )

        self.booking_cache = {}
        possible_id_fields = (
            "booking_id",
            "bookingId",
            "reservation_id",
            "reservationId",
            "id",
        )

        for booking in bookings:
            if not isinstance(booking, dict):
                continue

            booking_id = next(
                (
                    booking[field]
                    for field in possible_id_fields
                    if booking.get(field) is not None
                ),
                None,
            )

            if booking_id is not None:
                self.booking_cache[str(booking_id)] = booking

        return bookings

    def get_booking(self, booking_id):
        if booking_id is None:
            return None

        key = str(booking_id)

        if key not in self.booking_cache:
            self.refresh_bookings()

        return self.booking_cache.get(key)
    # ------------------------------ Room rules ------------------------------

    @staticmethod
    def room_level(room_type):
        return {"single": 1, "double": 2, "family": 3}.get(
            str(room_type or "").strip().lower(),
            0,
        )

    @staticmethod
    def room_number(room):
        return str(room.get("room", "")).strip()

    @staticmethod
    def get_room_floor(room, number):
        floor = room.get("floor")
        if floor is not None:
            try:
                return int(floor)
            except (TypeError, ValueError):
                return None

        if number.isdigit():
            return int(number) // 100

        return None

    @staticmethod
    def room_type_from_number(number):
        if not number.isdigit():
            return 0

        last_digit = int(number[-1])
        if last_digit in (1, 2):
            return 1
        if last_digit in (3, 4):
            return 2
        if last_digit == 5:
            return 3
        return 0

    def room_suits_guest(self, room, booking):
        number = self.room_number(room)
        if not number.isdigit():
            return False

        floor = self.get_room_floor(room, number)
        if floor is None:
            return False

        if booking.get("step_free") and floor != 1:
            return False

        if room.get("clean") is not True:
            return False
        if room.get("occupied_by"):
            return False
        if room.get("cleaner_inside"):
            return False

        required_level = self.room_level(booking.get("room_type"))
        available_level = (
            self.room_level(room.get("type"))
            or self.room_type_from_number(number)
        )

        if required_level == 0 or available_level < required_level:
            return False

        comment = str(booking.get("comment") or "").lower()

        requested_floor = re.search(
            r"\b(?:floor|level)\s*(?:no\.?\s*)?(\d+)\b",
            comment,
        )
        if requested_floor and floor != int(requested_floor.group(1)):
            return False

        requested_room = re.search(r"\broom\s*(\d{3})\b", comment)
        if requested_room and number != requested_room.group(1):
            return False

        return True

    # ---------------------------- Room allocation ---------------------------

    def assign_room(self, booking_id):
        booking_key = str(booking_id)
        booking = self.get_booking(booking_id)
        if not booking:
            self.waiting_arrivals.add(booking_key)
            print(
                f"Booking not found yet: {booking_id}. "
                "It will be checked again."
            )
            return False

        status = str(booking.get("status", "")).strip().lower()
        if status in {"cancelled", "canceled"}:
            self.waiting_arrivals.discard(booking_key)
            print(f"Skipping cancelled booking: {booking_id}")
            return False

        if booking.get("room"):
            self.waiting_arrivals.discard(booking_key)
            print(
                f"Booking {booking_id} already has room "
                f"{booking.get('room')}; leaving it unchanged."
            )
            return True

        rooms = get_items(self.api.get_rooms(), "rooms", "items")
        suitable_rooms = [
            room
            for room in rooms
            if isinstance(room, dict) and self.room_suits_guest(room, booking)
        ]

        if not suitable_rooms:
            self.waiting_arrivals.add(booking_key)
            print(
                f"No suitable room for booking {booking_id}. "
                "It will be checked again."
            )
            return False

        suitable_rooms.sort(
            key=lambda room: (
                self.room_level(room.get("type"))
                or self.room_type_from_number(self.room_number(room)),
                int(self.room_number(room)),
            )
        )

        room_number = suitable_rooms[0]["room"]
        self.api.assign_room(booking_id, room_number)
        self.waiting_arrivals.discard(booking_key)
        print(f"Assigned room {room_number} to booking {booking_id}.")
        return True

    def retry_waiting_arrivals(self):
        for booking_id in list(self.waiting_arrivals):
            self.assign_room(booking_id)

    # ------------------------------ Housekeeping -----------------------------

    def queue_cleaning(self, room):
        if room is None:
            return

        room_number = str(room)
        if (
            room_number not in self.cleaning_queue
            and room_number not in self.active_cleaning
        ):
            self.cleaning_queue.append(room_number)
            print(f"Cleaning queued for room {room_number}.")

    def process_cleaning(self):
        rooms = get_items(self.api.get_rooms(), "rooms", "items")
        room_map = {
            str(room.get("room")): room
            for room in rooms
            if isinstance(room, dict) and room.get("room") is not None
        }

        for room_number in list(self.active_cleaning):
            room = room_map.get(room_number)

            if room is None or room.get("clean") is True:
                self.active_cleaning.discard(room_number)
                if room is not None:
                    print(f"Room {room_number} is clean.")
                continue

            if not room.get("cleaner_inside"):
                # The API no longer reports a cleaner in the room. Allow retry.
                self.active_cleaning.discard(room_number)
                self.queue_cleaning(room_number)

        for room_number, room in room_map.items():
            if room.get("cleaner_inside") and room.get("clean") is not True:
                self.active_cleaning.add(room_number)

        remaining = deque()
        while self.cleaning_queue:
            room_number = self.cleaning_queue.popleft()
            room = room_map.get(room_number)
            if room is None or room.get("clean") is True:
                continue
            remaining.append(room_number)
        self.cleaning_queue = remaining

        while self.cleaning_queue and len(self.active_cleaning) < 2:
            room_number = self.cleaning_queue.popleft()
            room = room_map.get(room_number)

            if room is None or room.get("clean") is True:
                continue

            if room.get("occupied_by") or room.get("cleaner_inside"):
                self.cleaning_queue.append(room_number)
                if all(
                    room_map.get(item, {}).get("occupied_by")
                    or room_map.get(item, {}).get("cleaner_inside")
                    for item in self.cleaning_queue
                ):
                    break
                continue

            self.api.clean_room(room_number)
            self.active_cleaning.add(room_number)
            print(f"Cleaning started in room {room_number}.")

    # -------------------------------- Repairs -------------------------------

    def queue_repair(self, room):
        if room is None:
            print("Cannot queue repair: room number is unknown.")
            return

        room_number = str(room)
        if (
            room_number != self.active_repair_room
            and room_number not in self.repair_queue
        ):
            self.repair_queue.append(room_number)
            print(f"Repair queued for room {room_number}.")

    def process_repairs(self):
        if self.active_repair_room is not None or not self.repair_queue:
            return

        room_number = self.repair_queue[0]
        self.api.repair_room(room_number)
        self.repair_queue.popleft()
        self.active_repair_room = room_number
        print(f"Repair started for room {room_number}.")

    # ---------------------------- Guest messages ----------------------------

    @staticmethod
    def classify_message(message):
        text = str(message or "").lower()
        topics = set()

        word_groups = {
            "safety": [
                "hurt",
                "injured",
                "injury",
                "fire",
                "smoke",
                "gas leak",
                "danger",
                "unsafe",
                "emergency",
                "threat",
            ],
            "refund": ["refund", "money back", "compensation", "reimburse"],
            "room_problem": [
                "broken",
                "not working",
                "leaking",
                "leak",
                "faulty",
                "damaged",
                "not functioning",
                "doesn't work",
            ],
            "noise": ["noise", "noisy", "loud music", "disturbance"],
            "late_arrival": [
                "late arrival",
                "arriving late",
                "delayed arrival",
            ],
            "early_checkin": ["early check-in", "early check in"],
            "lost_property": [
                "lost property",
                "left behind",
                "forgotten item",
                "missing item",
            ],
        }

        for topic, phrases in word_groups.items():
            if any(phrase in text for phrase in phrases):
                topics.add(topic)

        if not topics:
            topics.add("question")

        escalate = "safety" in topics or "refund" in topics
        return sorted(topics), escalate

    @staticmethod
    def create_reply(topics):
        if "safety" in topics:
            return (
                "Thank you for informing us. Your safety is our priority. "
                "We are escalating this immediately to the manager and the "
                "appropriate team. If you are in immediate danger, move to "
                "a safe place and contact emergency services."
            )

        if "refund" in topics:
            return (
                "Thank you for contacting us. Your refund request has been "
                "forwarded to the manager for review. Only the manager can "
                "approve refunds, so we cannot promise a refund."
            )

        if "room_problem" in topics:
            return (
                "We are sorry for the inconvenience. We have notified the "
                "maintenance team and will arrange assistance as soon as possible."
            )

        if "noise" in topics:
            return (
                "We are sorry about the disturbance. We will notify the "
                "relevant team and look into the issue."
            )

        if "late_arrival" in topics:
            return (
                "Thank you for letting us know. We have noted your expected "
                "late arrival. Please contact us if your arrival time changes."
            )

        if "early_checkin" in topics:
            return (
                "Thank you for your request. We will check availability and "
                "let you know whether early check-in is possible."
            )

        if "lost_property" in topics:
            return (
                "Thank you for informing us. We will ask our team to check "
                "the lost-property records and follow up."
            )

        return (
            "Thank you for your message. We have received your request and "
            "will check with the relevant team."
        )

    def handle_message(self, event_data):
        message_id = event_data.get("message_id")
        if message_id is None:
            print("Message event has no message_id; cannot reply.")
            return

        message_key = str(message_id)
        if message_key in self.handled_messages:
            return

        message = event_data.get("text", "")
        topics, escalate = self.classify_message(message)
        reply = self.create_reply(topics)

        booking = self.get_booking(event_data.get("booking_id"))
        if "room_problem" in topics and booking:
            room = booking.get("room")
            if room:
                self.queue_repair(room)

        self.api.reply_message(message_id, reply, topics, escalate)
        self.handled_messages.add(message_key)
        self.save_state()

        print(
            f"Replied to message {message_id}. "
            f"Topics: {topics}; escalate: {escalate}."
        )

    # ----------------------------- Special notices --------------------------

    def handle_notice(self, event_data):
        notice_id = str(event_data.get("event_id", ""))
        notice_text = event_data.get("text") or str(event_data)

        if notice_id and notice_id in self.notice_history:
            return

        with open(self.log_dir / "notices.txt", "a", encoding="utf-8") as log_file:
            log_file.write(
                f"\nReceived locally: {datetime.now().isoformat()}\n"
                f"Event data: {event_data}\n"
                f"{'-' * 60}\n"
            )

        if notice_id:
            self.notice_history.add(notice_id)
            self.save_state()

        print("\n" + "!" * 60)
        print("HOTEL NOTICE - READ AND ACT BEFORE ITS DEADLINE")
        print(notice_text)
        print("Full notice data:", event_data)
        print("!" * 60 + "\n")

    # ------------------------------ Event logic -----------------------------

    def process_event(self, event):
        if not isinstance(event, dict):
            return

        event_type = event.get("type")
        data = event.get("data", {})
        if not isinstance(data, dict):
            data = {}

        print("Event received:", event_type)

        booking_id = next(
            (
                data[key]
                for key in (
                    "booking_id",
                    "bookingId",
                    "reservation_id",
                    "reservationId",
                    "id",
                )
                if data.get(key) is not None
            ),
            None,
        )

        if event_type == "guest.arrived":
            if booking_id is not None:
                self.assign_room(booking_id)
            else:
                print("Arrival event has no booking ID:", data)

        elif event_type == "guest.checked_out":
            room = data.get("room") or data.get("room_number")
            if room is not None:
                self.queue_cleaning(room)

        elif event_type == "message.received":
            self.handle_message(data)

        elif event_type == "cleaning.finished":
            room = data.get("room") or data.get("room_number")
            if room is not None:
                room_number = str(room)
                self.active_cleaning.discard(room_number)
                print(f"Cleaning finished for room {room_number}.")

        elif event_type == "repair.finished":
            finished_room = data.get("room") or data.get("room_number")
            if (
                self.active_repair_room is None
                or finished_room is None
                or str(finished_room) == self.active_repair_room
            ):
                self.active_repair_room = None
            print(f"Repair finished for room {finished_room}.")

        elif event_type in {
            "booking.created",
            "booking.changed",
            "booking.cancelled",
        }:
            try:
                self.refresh_bookings()
            except RuntimeError as error:
                # A transient bookings outage should not block unrelated events.
                print(f"Could not refresh bookings for this event: {error}")

            # Cache event-provided booking details after refresh, since refresh
            # replaces the cache. These details can support a following arrival.
            if (
                event_type != "booking.cancelled"
                and booking_id is not None
                and any(
                    key in data
                    for key in ("room_type", "room", "step_free", "comment")
                )
            ):
                cache_key = str(booking_id)
                current_booking = self.booking_cache.get(cache_key, {})
                self.booking_cache[cache_key] = {**current_booking, **data}

            if event_type == "booking.cancelled":
                if booking_id is not None:
                    self.waiting_arrivals.discard(str(booking_id))
                    self.booking_cache.pop(str(booking_id), None)

        elif event_type == "notice":
            self.handle_notice(data)
