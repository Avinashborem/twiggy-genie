"""Safety rules. Pure functions, no database, no LLM: the model cannot talk its way past them."""
import math
from datetime import datetime, time

from . import config

DIETS = ("veg", "jain", "eggetarian", "nonveg")
ALLERGENS = ("dairy", "peanut", "gluten", "egg", "tree_nut", "shellfish", "soy")


def blocked_reason(dish, diet: str, allergens: list[str]) -> str | None:
    """Why this user must not be served this dish, or None if it is safe."""
    hits = sorted(set(dish.allergens) & set(allergens))
    if hits:
        return f"contains your allergen: {', '.join(hits)}"
    if diet == "veg" and dish.veg_type != "veg":
        return "not vegetarian"
    if diet == "eggetarian" and dish.veg_type not in ("veg", "egg"):
        return "not eggetarian"
    if diet == "jain" and not (dish.jain_friendly and dish.veg_type == "veg"):
        return "not Jain-friendly"
    if diet not in DIETS:
        return "unknown diet in profile"  # fail closed
    return None


def is_open_now(restaurant, now: datetime) -> bool:
    """The is_open flag AND the opening hours in IST, including ranges past midnight."""
    if not restaurant.is_open:
        return False
    start, end = (time.fromisoformat(t) for t in restaurant.open_hours.split("-"))
    current = now.astimezone(config.IST).time()
    if start <= end:
        return start <= current < end
    return current >= start or current < end


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Haversine (great-circle) distance."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2)
    return 2 * 6371 * math.asin(math.sqrt(a))


def eta_minutes(prep_minutes: int, restaurant, lat: float, lng: float) -> int:
    travel = distance_km(restaurant.lat, restaurant.lng, lat, lng) / config.AVG_SPEED_KMPH * 60
    return prep_minutes + math.ceil(travel)
