import secrets
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app import auth, config, rules, services
from app.errors import AppError
from app.models import Confirmation, Dish, Order, Restaurant, User


def make_user(db, **profile):
    fields = auth.profile_fields(db, **{"diet": "nonveg", "allergens": [], "city": "Bengaluru",
                                        "budget": 500, **profile})
    user = User(email=f"{secrets.token_hex(6)}@t.local", password_hash="x", **fields)
    db.add(user)
    db.flush()
    return user


def safe_dishes(db, user):
    rows = db.scalars(select(Dish).join(Restaurant)
                      .where(Restaurant.city == user.city, Restaurant.is_open).order_by(Dish.id))
    return [d for d in rows if not rules.blocked_reason(d, user.diet, user.allergens)]


def error_code(fn, *args, **kwargs):
    with pytest.raises(AppError) as info:
        fn(*args, **kwargs)
    return info.value.code


@pytest.mark.parametrize("diet", rules.DIETS)
@pytest.mark.parametrize("allergen", rules.ALLERGENS)
def test_search_never_returns_unsafe_dishes(db, open_all_day, diet, allergen):
    user = make_user(db, diet=diet, allergens=[allergen])
    for rest in services.search(db, user, limit=20).restaurants:
        for dish in rest.dishes:
            assert allergen not in dish.allergens
            assert dish.blocked_reason is None
            if diet == "veg":
                assert dish.veg_type == "veg"
            if diet == "jain":
                assert dish.jain_friendly and dish.veg_type == "veg"
            if diet == "eggetarian":
                assert dish.veg_type != "nonveg"


def test_cannot_add_allergen_dish(db, open_all_day):
    user = make_user(db, allergens=["peanuts"])
    dish = db.scalars(select(Dish).join(Restaurant).where(Restaurant.city == user.city)).all()
    peanut = next(d for d in dish if "peanut" in d.allergens)
    assert error_code(services.add_to_cart, db, user, peanut.id) == "UNSAFE_DISH"


def test_closed_restaurant_refuses_orders(db):
    closed = db.scalar(select(Restaurant).where(Restaurant.is_open.is_(False)))
    user = make_user(db, city=closed.city)
    dish = db.scalar(select(Dish).where(Dish.restaurant_id == closed.id))
    assert error_code(services.add_to_cart, db, user, dish.id) == "RESTAURANT_CLOSED"


@pytest.mark.parametrize("clock,expected", [("17:59", False), ("18:00", True), ("23:59", True),
                                            ("01:59", True), ("02:00", False)])
def test_hours_past_midnight(clock, expected):
    rest = Restaurant(is_open=True, open_hours="18:00-02:00")
    now = datetime.fromisoformat(f"2026-12-24T{clock}:00+05:30")
    assert rules.is_open_now(rest, now) is expected


def test_full_order_and_single_use(db, open_all_day):
    user = make_user(db)
    services.add_to_cart(db, user, safe_dishes(db, user)[0].id)
    preview = services.preview_order(db, user)
    order = services.place_order(db, user, preview.confirmation_id)
    assert order.status == "PLACED"
    assert services.view_cart(db, user).items == []
    assert error_code(services.place_order, db, user, preview.confirmation_id) == "CONFIRMATION_USED"


def test_confirmation_guards(db, open_all_day):
    user, other = make_user(db), make_user(db)
    dish = safe_dishes(db, user)[0]
    services.add_to_cart(db, user, dish.id)
    cid = services.preview_order(db, user).confirmation_id
    assert error_code(services.place_order, db, user, "cnf_made_up") == "INVALID_CONFIRMATION"
    assert error_code(services.place_order, db, other, cid) == "INVALID_CONFIRMATION"
    services.add_to_cart(db, user, dish.id)
    assert error_code(services.place_order, db, user, cid) == "CART_CHANGED"
    cid = services.preview_order(db, user).confirmation_id
    db.get(Confirmation, cid).expires_at = services.utcnow() - timedelta(seconds=1)
    assert error_code(services.place_order, db, user, cid) == "CONFIRMATION_EXPIRED"


def test_profile_change_after_preview_blocks_order(db, open_all_day):
    user = make_user(db)
    dish = next(d for d in safe_dishes(db, user) if "dairy" in d.allergens)
    services.add_to_cart(db, user, dish.id)
    cid = services.preview_order(db, user).confirmation_id
    user.allergens = ["dairy"]
    assert error_code(services.place_order, db, user, cid) == "UNSAFE_DISH"


def test_large_order_needs_second_yes(db, open_all_day):
    user = make_user(db)
    services.add_to_cart(db, user, safe_dishes(db, user)[0].id, quantity=30)
    preview = services.preview_order(db, user)
    assert preview.large_order and preview.cart.total > config.LARGE_ORDER_LIMIT
    assert error_code(services.place_order, db, user, preview.confirmation_id) \
        == "LARGE_ORDER_CONFIRMATION_REQUIRED"
    assert services.place_order(db, user, preview.confirmation_id, True).status == "PLACED"


def test_cart_is_one_restaurant_and_editable(db, open_all_day):
    user = make_user(db)
    dishes = safe_dishes(db, user)
    first = dishes[0]
    second = next(d for d in dishes if d.restaurant_id != first.restaurant_id)
    services.add_to_cart(db, user, first.id)
    assert error_code(services.add_to_cart, db, user, second.id) == "CART_HAS_OTHER_RESTAURANT"
    assert services.add_to_cart(db, user, first.id, 2, set_quantity=True).items[0].quantity == 2
    assert services.add_to_cart(db, user, second.id, replace_cart=True).restaurant_id == second.restaurant_id
    assert services.add_to_cart(db, user, second.id, 0, set_quantity=True).items == []


def test_simulator_and_cancel(db, open_all_day):
    user = make_user(db)
    services.add_to_cart(db, user, safe_dishes(db, user)[0].id)
    placed = services.place_order(db, user, services.preview_order(db, user).confirmation_id)
    order = db.get(Order, placed.order_id)
    step = timedelta(seconds=config.SIM_STEP_SECONDS)
    assert [services.order_status(order, order.placed_at + step * i) for i in range(6)] \
        == services.STATUSES + ["DELIVERED"]
    assert error_code(services.track_order, db, make_user(db), placed.order_id) == "NOT_FOUND"
    assert services.cancel_order(db, user, placed.order_id).status == "CANCELLED"


def test_descriptions_never_leave_the_server(db, open_all_day):
    user = make_user(db, city="Bengaluru")
    text = services.get_menu(db, user, "R007").model_dump_json() \
        + services.search(db, user, query="Dosa Junction 7").model_dump_json()
    assert "IMPORTANT" not in text and "closed today" not in text


@pytest.mark.parametrize("bad", [{"diet": "paleo"}, {"allergens": ["mustard"]}, {"city": "Goa"}])
def test_bad_profiles_are_rejected(db, bad):
    with pytest.raises(AppError):
        make_user(db, **bad)
