import os
from dotenv import load_dotenv

load_dotenv()

API_KEY = (os.getenv("HOTEL_API_KEY") or "").strip()
BASE_URL = (
    os.getenv(
        "HOTEL_API_URL",
        "https://ai-interview.azzurrohotels.com/api/hotel/v1",
    )
    or ""
).strip()

POLL_INTERVAL = 2
STATUS_CHECK_INTERVAL = 10

_INVALID_API_KEYS = {
    "",
    "PASTE_YOUR_PRIVATE_KEY_HERE",
    "YOUR_VALID_API_KEY",
}


def validate_config():
    if API_KEY in _INVALID_API_KEYS:
        raise ValueError(
            "Hotel API key is missing or still a placeholder. "
            "Add your real HOTEL_API_KEY to the .env file."
        )

    if not BASE_URL:
        raise ValueError(
            "Hotel API URL is missing. Add HOTEL_API_URL to your .env file."
        )

    print("Configuration loaded successfully.")