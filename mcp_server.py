import json
import os
import uuid
from datetime import datetime, timedelta, timezone
import uvicorn
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from db import get_db_connection, init_db
from safety import check_item_safety, requires_high_value_confirmation

load_dotenv()

MCP_PORT = int(os.getenv("PORT", os.getenv("MCP_PORT", "8000")))
MCP_BEARER_TOKEN = os.getenv("MCP_BEARER_TOKEN", "twiggy-genie-secret-token-2026")
DELIVERY_FEE = 40.0

mcp = FastMCP("TwiggyGenieMCP", streamable_http_path="/mcp")


def _get_user(conn, user_id: int):
    return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


@mcp.tool()
def search_restaurants(user_id: int, query: str = "", veg_only: bool = False) -> dict:
    """Search restaurants by name or cuisine, optionally filtering for pure-veg restaurants."""
    conn = get_db_connection()
    try:
        user = _get_user(conn, user_id)
        if not user:
            return {"error": "Unauthorized: user not found."}

        sql = "SELECT id, name, cuisine, rating, delivery_time, is_veg_only, is_open, image_emoji, address FROM restaurants WHERE 1=1"
        params = []
        if query:
            sql += " AND (LOWER(name) LIKE ? OR LOWER(cuisine) LIKE ?)"
            q = f"%{query.strip().lower()}%"
            params.extend([q, q])
        if veg_only or (user["dietary_preference"] or "").lower() in ("vegetarian", "vegan"):
            if veg_only:
                sql += " AND is_veg_only = 1"

        rows = conn.execute(sql, params).fetchall()
        return {
            "restaurants": [dict(r) for r in rows],
            "count": len(rows),
        }
    finally:
        conn.close()


@mcp.tool()
def get_menu(user_id: int, restaurant_id: int) -> dict:
    """Retrieve the menu for a given restaurant, annotated with safety warnings for the user."""
    conn = get_db_connection()
    try:
        user = _get_user(conn, user_id)
        if not user:
            return {"error": "Unauthorized: user not found."}

        restaurant = conn.execute(
            "SELECT id, name, cuisine, rating, delivery_time, is_veg_only FROM restaurants WHERE id = ?",
            (restaurant_id,),
        ).fetchone()
        if not restaurant:
            return {"error": f"Restaurant {restaurant_id} not found."}

        items = conn.execute(
            "SELECT * FROM menu_items WHERE restaurant_id = ? ORDER BY category, name",
            (restaurant_id,),
        ).fetchall()

        menu = []
        for item in items:
            safe, reason = check_item_safety(user, item)
            d = dict(item)
            d["is_safe_for_user"] = safe
            if not safe:
                d["safety_warning"] = reason
            menu.append(d)

        return {"restaurant": dict(restaurant), "menu": menu}
    finally:
        conn.close()


@mcp.tool()
def add_to_cart(user_id: int, menu_item_id: int, quantity: int = 1) -> dict:
    """Add a menu item to the user's cart after checking allergy and dietary safety."""
    if quantity <= 0:
        return {"error": "Quantity must be at least 1."}

    conn = get_db_connection()
    try:
        user = _get_user(conn, user_id)
        if not user:
            return {"error": "Unauthorized: user not found."}

        item = conn.execute("SELECT * FROM menu_items WHERE id = ?", (menu_item_id,)).fetchone()
        if not item:
            return {"error": f"Menu item {menu_item_id} not found."}

        safe, reason = check_item_safety(user, item)
        if not safe:
            return {"error": reason, "blocked": True}

        existing = conn.execute(
            "SELECT id, quantity FROM cart_items WHERE user_id = ? AND menu_item_id = ?",
            (user_id, menu_item_id),
        ).fetchone()
        if existing:
            new_qty = existing["quantity"] + quantity
            conn.execute("UPDATE cart_items SET quantity = ? WHERE id = ?", (new_qty, existing["id"]))
        else:
            conn.execute(
                "INSERT INTO cart_items (user_id, menu_item_id, quantity) VALUES (?, ?, ?)",
                (user_id, menu_item_id, quantity),
            )
        conn.commit()
        return {
            "status": "added",
            "item_name": item["name"],
            "quantity_added": quantity,
        }
    finally:
        conn.close()


@mcp.tool()
def view_cart(user_id: int) -> dict:
    """View all items currently in the user's shopping cart and the calculated subtotal."""
    conn = get_db_connection()
    try:
        user = _get_user(conn, user_id)
        if not user:
            return {"error": "Unauthorized: user not found."}

        rows = conn.execute(
            """
            SELECT c.id AS cart_item_id, c.quantity, m.id AS menu_item_id, m.name, m.price,
                   m.restaurant_id, r.name AS restaurant_name
            FROM cart_items c
            JOIN menu_items m ON c.menu_item_id = m.id
            JOIN restaurants r ON m.restaurant_id = r.id
            WHERE c.user_id = ?
            """,
            (user_id,),
        ).fetchall()

        items = []
        subtotal = 0.0
        for row in rows:
            line_total = row["price"] * row["quantity"]
            subtotal += line_total
            d = dict(row)
            d["line_total"] = line_total
            items.append(d)

        return {
            "items": items,
            "subtotal": subtotal,
            "delivery_fee": DELIVERY_FEE if items else 0.0,
            "total": (subtotal + DELIVERY_FEE) if items else 0.0,
        }
    finally:
        conn.close()


@mcp.tool()
def preview_order(user_id: int) -> dict:
    """Generate an order preview and a unique confirmation_id required to place the order."""
    conn = get_db_connection()
    try:
        user = _get_user(conn, user_id)
        if not user:
            return {"error": "Unauthorized: user not found."}

        if not (user["address"] or "").strip():
            return {"error": "Please set a delivery address in your profile before previewing an order."}

        cart = view_cart(user_id)
        if not cart.get("items"):
            return {"error": "Your cart is empty."}

        rest_ids = {item["restaurant_id"] for item in cart["items"]}
        for rid in rest_ids:
            rest = conn.execute("SELECT name, is_open FROM restaurants WHERE id = ?", (rid,)).fetchone()
            if not rest or not rest["is_open"]:
                r_name = rest["name"] if rest else f"ID {rid}"
                return {"error": f"Sorry, '{r_name}' is currently closed and not accepting orders."}

        confirmation_id = f"CONF-{uuid.uuid4().hex[:10].upper()}"
        high_value = requires_high_value_confirmation(cart["total"])
        expires_at = (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat()

        conn.execute(
            """
            INSERT INTO order_previews (confirmation_id, user_id, items_json, subtotal, delivery_fee, total, requires_high_value_confirm, expires_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                confirmation_id,
                user_id,
                json.dumps(cart["items"]),
                cart["subtotal"],
                cart["delivery_fee"],
                cart["total"],
                1 if high_value else 0,
                expires_at,
            ),
        )
        conn.commit()

        return {
            "confirmation_id": confirmation_id,
            "expires_at": expires_at,
            "items": cart["items"],
            "subtotal": cart["subtotal"],
            "delivery_fee": cart["delivery_fee"],
            "total": cart["total"],
            "delivery_address": user["address"],
            "requires_high_value_confirm": high_value,
            "message": (
                "Order total exceeds ₹2,000. Explicit high-value confirmation is required."
                if high_value
                else "Review your order and pass confirmation_id to place_order."
            ),
        }
    finally:
        conn.close()


@mcp.tool()
def place_order(user_id: int, confirmation_id: str, confirm_high_value: bool = False) -> dict:
    """Place an order using a valid confirmation_id obtained from preview_order."""
    conn = get_db_connection()
    try:
        user = _get_user(conn, user_id)
        if not user:
            return {"error": "Unauthorized: user not found."}

        preview = conn.execute(
            "SELECT * FROM order_previews WHERE confirmation_id = ? AND user_id = ?",
            (confirmation_id, user_id),
        ).fetchone()
        if not preview:
            return {"error": "Invalid or already-used confirmation_id. Please run preview_order first."}

        if preview["expires_at"]:
            if datetime.now(timezone.utc) > datetime.fromisoformat(preview["expires_at"]):
                conn.execute("DELETE FROM order_previews WHERE confirmation_id = ?", (confirmation_id,))
                conn.commit()
                return {"error": "Confirmation ID has expired. Please run preview_order again."}

        if preview["requires_high_value_confirm"] and not confirm_high_value:
            return {
                "error": "Order exceeds ₹2,000. Please confirm high-value order (confirm_high_value=True).",
                "requires_high_value_confirm": True,
            }

        items = json.loads(preview["items_json"])
        for item in items:
            rest = conn.execute(
                "SELECT name, is_open FROM restaurants WHERE id = ?", (item["restaurant_id"],)
            ).fetchone()
            if not rest or not rest["is_open"]:
                r_name = rest["name"] if rest else f"ID {item['restaurant_id']}"
                return {"error": f"Sorry, '{r_name}' is currently closed and cannot accept this order."}

        restaurant_id = items[0]["restaurant_id"] if items else None

        cur = conn.execute(
            """
            INSERT INTO orders (user_id, restaurant_id, items_json, total, status, delivery_address, confirmation_id)
            VALUES (?, ?, ?, ?, 'confirmed', ?, ?)
            """,
            (
                user_id,
                restaurant_id,
                preview["items_json"],
                preview["total"],
                user["address"],
                confirmation_id,
            ),
        )
        order_id = cur.lastrowid

        # Clear cart and consume preview
        conn.execute("DELETE FROM cart_items WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM order_previews WHERE confirmation_id = ?", (confirmation_id,))
        conn.commit()

        return {
            "order_id": order_id,
            "status": "confirmed",
            "total": preview["total"],
            "delivery_address": user["address"],
        }
    finally:
        conn.close()


@mcp.tool()
def track_order(user_id: int, order_id: int) -> dict:
    """Track the status of an order owned by the user."""
    conn = get_db_connection()
    try:
        order = conn.execute(
            "SELECT * FROM orders WHERE id = ? AND user_id = ?",
            (order_id, user_id),
        ).fetchone()
        if not order:
            return {"error": "Order not found or you do not have permission to view it."}

        d = dict(order)
        d["items"] = json.loads(d.pop("items_json"))
        return d
    finally:
        conn.close()


@mcp.tool()
def cancel_order(user_id: int, order_id: int) -> dict:
    """Cancel an order owned by the user if it has not been delivered yet."""
    conn = get_db_connection()
    try:
        order = conn.execute(
            "SELECT * FROM orders WHERE id = ? AND user_id = ?",
            (order_id, user_id),
        ).fetchone()
        if not order:
            return {"error": "Order not found or you do not have permission to cancel it."}

        if order["status"] in ("delivered", "cancelled"):
            return {"error": f"Cannot cancel an order that is already {order['status']}."}

        conn.execute("UPDATE orders SET status = 'cancelled' WHERE id = ?", (order_id,))
        conn.commit()
        return {"order_id": order_id, "status": "cancelled"}
    finally:
        conn.close()


class BearerAuthMiddleware(BaseHTTPMiddleware):
    """Require Authorization: Bearer <MCP_BEARER_TOKEN> on /mcp."""

    async def dispatch(self, request, call_next):
        if request.url.path.startswith("/mcp"):
            auth_header = request.headers.get("Authorization", "")
            expected = f"Bearer {MCP_BEARER_TOKEN}"
            if auth_header != expected:
                return JSONResponse({"error": "Unauthorized: invalid or missing bearer token."}, status_code=401)
        return await call_next(request)


def create_app():
    init_db()
    if hasattr(mcp, "streamable_http_app"):
        starlette_app = mcp.streamable_http_app()
    else:
        starlette_app = mcp.sse_app()
    starlette_app.add_middleware(BearerAuthMiddleware)
    return starlette_app


app = create_app()

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=MCP_PORT)
