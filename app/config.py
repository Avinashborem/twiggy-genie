"""All tunable settings in one place, read from environment variables."""
import os
from datetime import timedelta, timezone

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./twiggy.db")
SIM_STEP_SECONDS = int(os.getenv("SIM_STEP_SECONDS", "60"))  # time spent in each order status

IST = timezone(timedelta(hours=5, minutes=30))
CONFIRMATION_TTL = timedelta(minutes=10)
TOKEN_TTL = timedelta(days=90)
LARGE_ORDER_LIMIT = 2000  # rupees; above this the user is asked a second time
AVG_SPEED_KMPH = 25       # used to turn distance into travel minutes
MAX_QUANTITY = 50
