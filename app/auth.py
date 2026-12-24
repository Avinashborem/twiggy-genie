"""Passwords (scrypt) and opaque bearer tokens."""
import hashlib
import hmac
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config, rules
from .errors import AppError
from .models import Restaurant, Token, User
from .services import utcnow


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}${digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    salt = bytes.fromhex(stored.split("$")[0])
    return hmac.compare_digest(hash_password(password, salt), stored)


def _sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_token(db: Session, user: User) -> str:
    token = "tg_" + secrets.token_urlsafe(32)
    db.add(Token(token_hash=_sha(token), user_id=user.id, expires_at=utcnow() + config.TOKEN_TTL))
    return token


def user_for_header(db: Session, header: str | None) -> User:
    scheme, _, token = (header or "").partition(" ")
    if scheme.lower() == "bearer" and token:
        row = db.get(Token, _sha(token.strip()))
        if row and row.expires_at > utcnow():
            return db.get(User, row.user_id)
    raise AppError("UNAUTHORIZED", "Missing, invalid or expired bearer token", 401)


def profile_fields(db: Session, *, diet: str, allergens: list[str], city: str,
                   budget: int | None, address: str = "",
                   lat: float | None = None, lng: float | None = None) -> dict:
    """Validate a profile. Unknown allergens are rejected, never silently ignored."""
    diet = diet.strip().lower()
    if diet not in rules.DIETS:
        raise AppError("BAD_DIET", f"diet must be one of {', '.join(rules.DIETS)}")
    cleaned = sorted({a.strip().lower().replace(" ", "_").replace("-", "_") for a in allergens})
    cleaned = sorted({a if a in rules.ALLERGENS else a.removesuffix("s") for a in cleaned})
    unknown = [a for a in cleaned if a not in rules.ALLERGENS]
    if unknown:
        raise AppError("BAD_ALLERGEN", f"Unknown: {', '.join(unknown)}. Known: {', '.join(rules.ALLERGENS)}")
    cities = {c.lower(): c for c in db.scalars(select(Restaurant.city).distinct())}
    cities["bangalore"] = cities.get("bengaluru")
    known = cities.get(city.strip().lower())
    if not known:
        raise AppError("BAD_CITY", f"We deliver in: {', '.join(sorted(set(cities.values())))}")
    if lat is None or lng is None:  # no pin given: use the middle of the city's restaurants
        points = db.execute(select(Restaurant.lat, Restaurant.lng).where(Restaurant.city == known)).all()
        lat = sum(p.lat for p in points) / len(points)
        lng = sum(p.lng for p in points) / len(points)
    return dict(diet=diet, allergens=cleaned, city=known, address=address, lat=lat, lng=lng,
                budget=500 if budget is None else budget)
