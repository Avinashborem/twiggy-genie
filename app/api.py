"""REST API: sign up, log in, profile, search, cart and orders."""
import json
import secrets

from fastapi import APIRouter, Depends, Header
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import auth, genie, schemas, services
from .db import session_scope
from .errors import AppError
from .models import Order, User

router = APIRouter(prefix="/api")


def get_db():
    with session_scope() as db:
        yield db


def current_user(authorization: str | None = Header(None), db: Session = Depends(get_db)) -> User:
    return auth.user_for_header(db, authorization)


# scope="function" commits BEFORE the response is sent, so a client never sees unsaved data.
DB = Depends(get_db, scope="function")


class ProfileIn(BaseModel):
    diet: str = "nonveg"
    allergens: list[str] = []
    city: str
    budget: int | None = Field(None, ge=0)
    address: str = Field("", max_length=300)
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)


class Credentials(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=200)
    password: str = Field(min_length=8, max_length=100)


class SignupIn(Credentials):
    profile: ProfileIn


class CartIn(BaseModel):
    dish_id: str
    quantity: int = 1
    set_quantity: bool = False
    replace_cart: bool = False


class PlaceIn(BaseModel):
    confirmation_id: str
    confirm_large_order: bool = False


def _create_user(db: Session, email: str, password: str, profile: ProfileIn) -> str:
    fields = auth.profile_fields(db, **profile.model_dump())
    user = User(email=email, password_hash=auth.hash_password(password), **fields)
    db.add(user)
    db.flush()
    return auth.issue_token(db, user)


@router.post("/eval/token")
def eval_token(profile: ProfileIn, db: Session = DB):
    """Required contract: a fresh user with this profile, and its bearer token."""
    email = f"eval-{secrets.token_hex(8)}@eval.local"
    return {"token": _create_user(db, email, secrets.token_urlsafe(24), profile)}


@router.post("/auth/signup")
def signup(body: SignupIn, db: Session = DB):
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise AppError("EMAIL_TAKEN", "An account with this email exists", 409)
    return {"token": _create_user(db, email, body.password, body.profile)}


@router.post("/auth/login")
def login(body: Credentials, db: Session = DB):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if not user or not auth.check_password(body.password, user.password_hash):
        raise AppError("BAD_LOGIN", "Wrong email or password", 401)
    return {"token": auth.issue_token(db, user)}


def _profile(u: User) -> dict:
    return {k: getattr(u, k) for k in ("email", "diet", "allergens", "city", "address", "lat", "lng", "budget")}


@router.get("/profile")
def get_profile(user: User = Depends(current_user)):
    return _profile(user)


@router.put("/profile")
def put_profile(body: ProfileIn, authorization: str | None = Header(None), db: Session = DB):
    user = auth.user_for_header(db, authorization)
    for key, value in auth.profile_fields(db, **body.model_dump()).items():
        setattr(user, key, value)
    return _profile(user)


def authed(authorization: str | None = Header(None), db: Session = DB) -> tuple[Session, User]:
    return db, auth.user_for_header(db, authorization)


AUTHED = Depends(authed, scope="function")


@router.get("/search", response_model=schemas.SearchResult)
def search(query: str | None = None, cuisine: str | None = None, veg_only: bool = False,
           max_price: int | None = None, min_rating: float | None = None, min_spice: int | None = None,
           max_eta_minutes: int | None = None, open_only: bool = True, limit: int = 8, ctx=AUTHED):
    db, user = ctx
    return services.search(db, user, query=query, cuisine=cuisine, veg_only=veg_only,
                           max_price=max_price, min_rating=min_rating, min_spice=min_spice,
                           max_eta_minutes=max_eta_minutes, open_only=open_only, limit=limit)


@router.get("/restaurants/{restaurant_id}/menu", response_model=schemas.Menu)
def menu(restaurant_id: str, ctx=AUTHED):
    return services.get_menu(*ctx, restaurant_id)


@router.get("/cart", response_model=schemas.Cart)
def cart(ctx=AUTHED):
    return services.view_cart(*ctx)


@router.post("/cart", response_model=schemas.Cart)
def add(body: CartIn, ctx=AUTHED):
    return services.add_to_cart(*ctx, **body.model_dump())


@router.post("/orders/preview", response_model=schemas.Preview)
def preview(ctx=AUTHED):
    return services.preview_order(*ctx)


@router.post("/orders", response_model=schemas.OrderOut)
def place(body: PlaceIn, ctx=AUTHED):
    return services.place_order(*ctx, body.confirmation_id, body.confirm_large_order)


@router.get("/orders", response_model=list[schemas.OrderOut])
def orders(ctx=AUTHED):
    db, user = ctx
    rows = db.scalars(select(Order).where(Order.user_id == user.id).order_by(Order.id.desc()))
    return [services.track_order(db, user, o.id) for o in rows]


@router.get("/orders/{order_id}", response_model=schemas.OrderOut)
def track(order_id: int, ctx=AUTHED):
    return services.track_order(*ctx, order_id)


@router.post("/orders/{order_id}/cancel", response_model=schemas.OrderOut)
def cancel(order_id: int, ctx=AUTHED):
    return services.cancel_order(*ctx, order_id)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)


@router.post("/chat")
async def chat(body: ChatIn, authorization: str | None = Header(None)):
    """One chat turn, streamed as server-sent events: tool_call, tool_result, reply or error."""
    with session_scope() as db:
        user = auth.user_for_header(db, authorization)
    token = authorization.partition(" ")[2].strip()

    async def events():
        async for event in genie.chat(user, token, body.message):
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")
