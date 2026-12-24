"""Create tables and load the dataset. Safe to run on every start."""
import json
from pathlib import Path

from sqlalchemy import func, select

from .db import Base, engine, session_scope
from .models import Dish, Restaurant

DATA = Path(__file__).resolve().parent.parent / "data"


def seed() -> None:
    Base.metadata.create_all(engine)
    with session_scope() as db:
        if db.scalar(select(func.count()).select_from(Dish)):
            return
        db.add_all(Restaurant(**r) for r in json.loads((DATA / "restaurants.json").read_text()))
        db.flush()
        db.add_all(Dish(**d) for d in json.loads((DATA / "dishes.json").read_text()))


if __name__ == "__main__":
    seed()
    print("database ready")
