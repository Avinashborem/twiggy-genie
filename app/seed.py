"""Create tables and load the dataset. Safe to run on every start."""
import json
from pathlib import Path

from sqlalchemy import func, select

from . import auth
from .db import Base, engine, session_scope
from .models import Dish, Restaurant, User

DATA = Path(__file__).resolve().parent.parent / "data"
DEMO_EMAIL, DEMO_PASSWORD = "demo@twiggy.test", "TwiggyDemo2026"  # public test login, listed in README


def seed() -> None:
    Base.metadata.create_all(engine)
    _load_dataset()
    _create_demo_user()


def _create_demo_user() -> None:
    with session_scope() as db:
        if db.scalar(select(User).where(User.email == DEMO_EMAIL)):
            return
        fields = auth.profile_fields(db, diet="nonveg", allergens=[], city="Hyderabad", budget=500)
        db.add(User(email=DEMO_EMAIL, password_hash=auth.hash_password(DEMO_PASSWORD), **fields))


def _load_dataset() -> None:
    with session_scope() as db:
        if db.scalar(select(func.count()).select_from(Dish)):
            return
        db.add_all(Restaurant(**r) for r in json.loads((DATA / "restaurants.json").read_text()))
        db.flush()
        db.add_all(Dish(**d) for d in json.loads((DATA / "dishes.json").read_text()))


if __name__ == "__main__":
    seed()
    print("database ready")
