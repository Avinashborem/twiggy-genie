"""Every read and write goes through here, so REST, MCP and Genie obey the same rules."""
import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from . import config, rules, schemas
from .errors import AppError
from .models import CartItem, Confirmation, Dish, Order, Restaurant, User

STATUSES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
CANCELLABLE = {"PLACED", "ACCEPTED"}


def utcnow() -> datetime:
    """Naive UTC, which SQLite and Postgres both store the same way."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _aware(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc)


def _dish_out(dish: Dish, user: User) -> schemas.DishOut:
    return schemas.DishOut(
        dish_id=dish.id, name=dish.name, price=dish.price, veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly, spice_level=dish.spice_level,
        allergens=dish.allergens, rating=dish.rating, prep_minutes=dish.prep_minutes,
        blocked_reason=rules.blocked_reason(dish, user.diet, user.allergens))


# --- search and menus -------------------------------------------------------

def search(db: Session, user: User, *, query: str | None = None, cuisine: str | None = None,
           veg_only: bool = False, max_price: int | None = None, min_rating: float | None = None,
           min_spice: int | None = None, max_eta_minutes: int | None = None,
           open_only: bool = True, limit: int = 8, now: datetime | None = None) -> schemas.SearchResult:
    """Restaurants in the user's city, each with matching dishes that are safe for this user."""
    now = now or _aware(utcnow())
    stmt = select(Dish, Restaurant).join(Restaurant).where(Restaurant.city == user.city)
    if cuisine:
        stmt = stmt.where(Restaurant.cuisine.ilike(cuisine.strip()))
    if query:
        text = query.strip()
        stmt = stmt.where(Dish.name.icontains(text, autoescape=True)
                          | Restaurant.name.icontains(text, autoescape=True))
    if veg_only:
        stmt = stmt.where(Dish.veg_type == "veg")
    if max_price is not None:
        stmt = stmt.where(Dish.price <= max_price)
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    if min_spice is not None:
        stmt = stmt.where(Dish.spice_level >= min_spice)

    found: dict[str, tuple[Restaurant, list[tuple[Dish, int]]]] = {}
    for dish, rest in db.execute(stmt):
        if rules.blocked_reason(dish, user.diet, user.allergens):
            continue
        if open_only and not rules.is_open_now(rest, now):
            continue
        eta = rules.eta_minutes(dish.prep_minutes, rest, user.lat, user.lng)
        if max_eta_minutes is not None and eta > max_eta_minutes:
            continue
        found.setdefault(rest.id, (rest, []))[1].append((dish, eta))

    out = []
    for rest, pairs in found.values():
        pairs.sort(key=lambda p: (-p[0].rating, p[0].price, p[0].id))
        top = pairs[:5]
        out.append(schemas.RestaurantOut(
            restaurant_id=rest.id, name=rest.name, cuisine=rest.cuisine, rating=rest.rating,
            price_band=rest.price_band, is_open_now=rules.is_open_now(rest, now),
            eta_minutes=max(eta for _, eta in top), dishes=[_dish_out(d, user) for d, _ in top]))
    out.sort(key=lambda r: (-r.rating, r.eta_minutes, r.restaurant_id))
    note = None if out else ("Nothing matches these filters together with your diet and allergens. "
                             "Do not relax diet or allergens; suggest changing another filter.")
    return schemas.SearchResult(restaurants=out[: max(1, min(limit, 20))], note=note)


def get_menu(db: Session, user: User, restaurant_id: str, now: datetime | None = None) -> schemas.Menu:
    now = now or _aware(utcnow())
    rest = db.get(Restaurant, restaurant_id)
    if not rest:
        raise AppError("NOT_FOUND", f"No restaurant {restaurant_id}", 404)
    dishes = db.scalars(select(Dish).where(Dish.restaurant_id == rest.id).order_by(Dish.id))
    return schemas.Menu(restaurant_id=rest.id, name=rest.name, open_hours=rest.open_hours,
                        is_open_now=rules.is_open_now(rest, now),
                        dishes=[_dish_out(d, user) for d in dishes])


# --- cart -------------------------------------------------------------------

def _cart_items(db: Session, user: User) -> list[CartItem]:
    return list(db.scalars(select(CartItem).where(CartItem.user_id == user.id)
                           .order_by(CartItem.dish_id)))


def view_cart(db: Session, user: User) -> schemas.Cart:
    items = _cart_items(db, user)
    lines = [schemas.CartLine(dish_id=i.dish_id, name=i.dish.name, quantity=i.quantity,
                              unit_price=i.dish.price, line_total=i.dish.price * i.quantity)
             for i in items]
    rest = items[0].dish.restaurant if items else None
    total = sum(line.line_total for line in lines)
    eta = rules.eta_minutes(max(i.dish.prep_minutes for i in items), rest,
                            user.lat, user.lng) if items else None
    return schemas.Cart(restaurant_id=rest.id if rest else None,
                        restaurant_name=rest.name if rest else None,
                        items=lines, total=total, eta_minutes=eta, over_budget=total > user.budget)


def _check_orderable(user: User, dish: Dish, now: datetime) -> None:
    reason = rules.blocked_reason(dish, user.diet, user.allergens)
    if reason:
        raise AppError("UNSAFE_DISH", f"{dish.name} ({dish.id}) {reason}")
    if dish.restaurant.city != user.city:
        raise AppError("OUT_OF_AREA", f"{dish.restaurant.name} does not deliver to {user.city}")
    if not rules.is_open_now(dish.restaurant, now):
        raise AppError("RESTAURANT_CLOSED",
                       f"{dish.restaurant.name} is not taking orders now (hours {dish.restaurant.open_hours} IST)")


def add_to_cart(db: Session, user: User, dish_id: str, quantity: int = 1,
                set_quantity: bool = False, replace_cart: bool = False,
                now: datetime | None = None) -> schemas.Cart:
    """Add to the quantity, or overwrite it with set_quantity. Setting 0 removes the dish."""
    now = now or _aware(utcnow())
    item = db.get(CartItem, (user.id, dish_id))
    if set_quantity and quantity == 0:
        if item:
            db.delete(item)
            db.flush()
        return view_cart(db, user)
    if not 1 <= quantity <= config.MAX_QUANTITY:
        raise AppError("BAD_QUANTITY", f"Quantity must be 1 to {config.MAX_QUANTITY}")
    dish = db.get(Dish, dish_id)
    if not dish:
        raise AppError("NOT_FOUND", f"No dish {dish_id}", 404)
    _check_orderable(user, dish, now)

    others = [i for i in _cart_items(db, user) if i.dish.restaurant_id != dish.restaurant_id]
    if others:
        if not replace_cart:
            raise AppError("CART_HAS_OTHER_RESTAURANT",
                           f"Cart holds items from {others[0].dish.restaurant.name}. "
                           "Ask the user, then retry with replace_cart=true.")
        db.execute(delete(CartItem).where(CartItem.user_id == user.id))
        item = None

    new_quantity = quantity if set_quantity or not item else item.quantity + quantity
    if new_quantity > config.MAX_QUANTITY:
        raise AppError("BAD_QUANTITY", f"At most {config.MAX_QUANTITY} of one dish")
    if item:
        item.quantity = new_quantity
    else:
        db.add(CartItem(user_id=user.id, dish_id=dish_id, quantity=new_quantity))
    db.flush()
    return view_cart(db, user)


# --- preview and place ------------------------------------------------------

def _cart_hash(user: User, items: list[CartItem]) -> str:
    """Fingerprint of everything the user approved. Any change invalidates the confirmation."""
    snapshot = [[i.dish_id, i.quantity, i.dish.price] for i in items]
    raw = json.dumps([user.id, snapshot, user.address, user.lat, user.lng])
    return hashlib.sha256(raw.encode()).hexdigest()


def _checked_items(db: Session, user: User, now: datetime) -> list[CartItem]:
    items = _cart_items(db, user)
    if not items:
        raise AppError("EMPTY_CART", "The cart is empty")
    for i in items:
        _check_orderable(user, i.dish, now)  # the profile may have changed since it was added
    return items


def preview_order(db: Session, user: User, now: datetime | None = None) -> schemas.Preview:
    now = now or _aware(utcnow())
    items = _checked_items(db, user, now)
    cart = view_cart(db, user)
    expires = utcnow() + config.CONFIRMATION_TTL
    confirmation = Confirmation(id="cnf_" + secrets.token_urlsafe(18), user_id=user.id,
                                cart_hash=_cart_hash(user, items), total=cart.total, expires_at=expires)
    db.add(confirmation)
    large = cart.total > config.LARGE_ORDER_LIMIT
    instruction = "Show this cart to the user and place the order only after they say yes."
    if large:
        instruction += (f" The total is above ₹{config.LARGE_ORDER_LIMIT}: ask the user a second time, "
                        "then pass confirm_large_order=true.")
    return schemas.Preview(confirmation_id=confirmation.id, expires_at=_aware(expires).isoformat(),
                           cart=cart, delivery_address=user.address or f"{user.city} (city centre)",
                           large_order=large, instruction=instruction)


def place_order(db: Session, user: User, confirmation_id: str, confirm_large_order: bool = False,
                now: datetime | None = None) -> schemas.OrderOut:
    now = now or _aware(utcnow())
    conf = db.get(Confirmation, confirmation_id)
    if not conf or conf.user_id != user.id:
        raise AppError("INVALID_CONFIRMATION", "Unknown confirmation id. Call preview_order first.")
    if conf.used_at:
        raise AppError("CONFIRMATION_USED", "This confirmation id was already used")
    if conf.expires_at < utcnow():
        raise AppError("CONFIRMATION_EXPIRED", "Confirmation expired. Call preview_order again.")
    items = _checked_items(db, user, now)
    if _cart_hash(user, items) != conf.cart_hash:
        raise AppError("CART_CHANGED", "The cart changed after the preview. Call preview_order again.")
    if conf.total > config.LARGE_ORDER_LIMIT and not confirm_large_order:
        raise AppError("LARGE_ORDER_CONFIRMATION_REQUIRED",
                       f"Total ₹{conf.total} is above ₹{config.LARGE_ORDER_LIMIT}. Ask the user again.")
    # Single use, even if two requests arrive together: only one UPDATE can match.
    claimed = db.execute(update(Confirmation)
                         .where(Confirmation.id == conf.id, Confirmation.used_at.is_(None))
                         .values(used_at=utcnow()))
    if claimed.rowcount != 1:
        raise AppError("CONFIRMATION_USED", "This confirmation id was already used")
    cart = view_cart(db, user)
    order = Order(user_id=user.id, restaurant_id=cart.restaurant_id,
                  items=[line.model_dump() for line in cart.items], total=cart.total,
                  eta_minutes=cart.eta_minutes, placed_at=utcnow())
    db.add(order)
    db.execute(delete(CartItem).where(CartItem.user_id == user.id))
    db.flush()
    return _order_out(order)


# --- tracking ---------------------------------------------------------------

def order_status(order: Order, at: datetime | None = None) -> str:
    """The simulator: status follows from elapsed time, so a restart cannot freeze an order."""
    if order.cancelled_at:
        return "CANCELLED"
    elapsed = ((at or utcnow()) - order.placed_at) // timedelta(seconds=config.SIM_STEP_SECONDS)
    return STATUSES[max(0, min(elapsed, len(STATUSES) - 1))]


def _order_out(order: Order) -> schemas.OrderOut:
    return schemas.OrderOut(order_id=order.id, restaurant_id=order.restaurant_id,
                            status=order_status(order), items=order.items, total=order.total,
                            eta_minutes=order.eta_minutes, placed_at=_aware(order.placed_at).isoformat())


def _own_order(db: Session, user: User, order_id: int | None) -> Order:
    stmt = select(Order).where(Order.user_id == user.id)
    stmt = stmt.where(Order.id == order_id) if order_id else stmt.order_by(Order.id.desc()).limit(1)
    order = db.scalar(stmt)
    if not order:
        raise AppError("NOT_FOUND", "No such order", 404)
    return order


def track_order(db: Session, user: User, order_id: int | None = None) -> schemas.OrderOut:
    return _order_out(_own_order(db, user, order_id))


def cancel_order(db: Session, user: User, order_id: int) -> schemas.OrderOut:
    order = _own_order(db, user, order_id)
    status = order_status(order)
    if status not in CANCELLABLE:
        raise AppError("CANNOT_CANCEL", f"Order is {status}; only PLACED or ACCEPTED can be cancelled")
    order.cancelled_at = utcnow()
    db.flush()
    return _order_out(order)
