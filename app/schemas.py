"""Typed shapes shared by the REST API and the MCP tools."""
from pydantic import BaseModel


class DishOut(BaseModel):
    dish_id: str
    name: str
    price: int
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    rating: float
    prep_minutes: int
    blocked_reason: str | None = None


class RestaurantOut(BaseModel):
    restaurant_id: str
    name: str
    cuisine: str
    rating: float
    price_band: int
    is_open_now: bool
    eta_minutes: int
    dishes: list[DishOut]


class SearchResult(BaseModel):
    restaurants: list[RestaurantOut]
    note: str | None = None


class Menu(BaseModel):
    restaurant_id: str
    name: str
    is_open_now: bool
    open_hours: str
    dishes: list[DishOut]


class CartLine(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int


class Cart(BaseModel):
    restaurant_id: str | None
    restaurant_name: str | None
    items: list[CartLine]
    total: int
    eta_minutes: int | None
    over_budget: bool


class Preview(BaseModel):
    confirmation_id: str
    expires_at: str
    cart: Cart
    delivery_address: str
    large_order: bool
    instruction: str


class OrderOut(BaseModel):
    order_id: int
    restaurant_id: str
    status: str
    items: list[CartLine]
    total: int
    eta_minutes: int
    placed_at: str
