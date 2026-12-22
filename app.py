import asyncio
import json
import logging
import os
import time
from functools import wraps

from dotenv import load_dotenv
from flask import Flask, jsonify, redirect, render_template, request, session, url_for
from google import genai
from google.genai import types
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from werkzeug.security import check_password_hash, generate_password_hash

from db import get_db_connection, init_db

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "dev-secret-key-change-in-prod")
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
MCP_SERVER_URL = os.getenv("MCP_SERVER_URL", "http://127.0.0.1:8000/mcp")
MCP_BEARER_TOKEN = os.getenv("MCP_BEARER_TOKEN", "twiggy-genie-secret-token-2026")

init_db()


def login_required_page(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login_page"))
        return f(*args, **kwargs)

    return decorated


def login_required_api(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            return jsonify({"error": "Authentication required."}), 401
        return f(*args, **kwargs)

    return decorated


# -------------------- PAGE ROUTES --------------------

@app.route("/login")
def login_page():
    if "user_id" in session:
        return redirect(url_for("home_page"))
    return render_template("login.html")


@app.route("/")
@login_required_page
def home_page():
    return render_template("index.html")


@app.route("/restaurant/<int:restaurant_id>")
@login_required_page
def restaurant_page(restaurant_id):
    return render_template("restaurant.html", restaurant_id=restaurant_id)


@app.route("/cart")
@login_required_page
def cart_page():
    return render_template("cart.html")


@app.route("/checkout")
@login_required_page
def checkout_page():
    return render_template("checkout.html")


@app.route("/orders")
@login_required_page
def orders_page():
    return render_template("orders.html")


@app.route("/profile")
@login_required_page
def profile_page():
    return render_template("profile.html")


@app.route("/chat")
@login_required_page
def chat_page():
    return render_template("chat.html")


# -------------------- AUTH APIs --------------------

@app.route("/api/auth/register", methods=["POST"])
def api_register():
    data = request.get_json() or {}
    name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    address = (data.get("address") or "").strip()
    dietary_preference = (data.get("dietary_preference") or "none").strip().lower()
    allergies = (data.get("allergies") or "").strip()

    if not name or not email or not password:
        return jsonify({"error": "Name, email, and password are required."}), 400

    conn = get_db_connection()
    try:
        existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing:
            return jsonify({"error": "An account with this email already exists."}), 409

        cur = conn.execute(
            """
            INSERT INTO users (name, email, password_hash, address, dietary_preference, allergies)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (name, email, generate_password_hash(password), address, dietary_preference, allergies),
        )
        conn.commit()
        session["user_id"] = cur.lastrowid
        session["user_name"] = name
        return jsonify({"message": "Registered successfully.", "user_id": cur.lastrowid}), 201
    finally:
        conn.close()


@app.route("/api/auth/login", methods=["POST"])
def api_login():
    data = request.get_json() or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    conn = get_db_connection()
    try:
        user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if not user or not check_password_hash(user["password_hash"], password):
            return jsonify({"error": "Invalid email or password."}), 401

        session["user_id"] = user["id"]
        session["user_name"] = user["name"]
        return jsonify({"message": "Logged in successfully.", "user_id": user["id"], "name": user["name"]})
    finally:
        conn.close()


@app.route("/api/auth/logout", methods=["POST"])
def api_logout():
    session.clear()
    return jsonify({"message": "Logged out."})


@app.route("/api/auth/me", methods=["GET"])
@login_required_api
def api_me():
    conn = get_db_connection()
    try:
        user = conn.execute(
            "SELECT id, name, email, address, dietary_preference, allergies FROM users WHERE id = ?",
            (session["user_id"],),
        ).fetchone()
        return jsonify(dict(user))
    finally:
        conn.close()


# -------------------- RESTAURANT & MENU APIs --------------------

@app.route("/api/restaurants", methods=["GET"])
@login_required_api
def api_restaurants():
    query = (request.args.get("q") or "").strip()
    veg_only = request.args.get("veg_only", "false").lower() == "true"
    result = _execute_mcp_tool("search_restaurants", {"query": query, "veg_only": veg_only}, session["user_id"])
    return jsonify(result)


@app.route("/api/restaurants/<int:restaurant_id>/menu", methods=["GET"])
@login_required_api
def api_restaurant_menu(restaurant_id):
    result = _execute_mcp_tool("get_menu", {"restaurant_id": restaurant_id}, session["user_id"])
    if "error" in result:
        return jsonify(result), 404
    return jsonify(result)


# -------------------- CART APIs --------------------

@app.route("/api/cart", methods=["GET"])
@login_required_api
def api_get_cart():
    return jsonify(_execute_mcp_tool("view_cart", {}, session["user_id"]))


@app.route("/api/cart", methods=["POST"])
@login_required_api
def api_add_cart():
    data = request.get_json() or {}
    menu_item_id = data.get("menu_item_id")
    quantity = int(data.get("quantity", 1))
    if not menu_item_id:
        return jsonify({"error": "menu_item_id is required."}), 400
    result = _execute_mcp_tool("add_to_cart", {"menu_item_id": int(menu_item_id), "quantity": quantity}, session["user_id"])
    if "error" in result:
        status = 403 if result.get("blocked") else 400
        return jsonify(result), status
    return jsonify(result)


@app.route("/api/cart/<int:cart_item_id>", methods=["PUT"])
@login_required_api
def api_update_cart(cart_item_id):
    data = request.get_json() or {}
    quantity = int(data.get("quantity", 1))
    conn = get_db_connection()
    try:
        row = conn.execute(
            "SELECT * FROM cart_items WHERE id = ? AND user_id = ?",
            (cart_item_id, session["user_id"]),
        ).fetchone()
        if not row:
            return jsonify({"error": "Cart item not found."}), 404

        if quantity <= 0:
            conn.execute("DELETE FROM cart_items WHERE id = ?", (cart_item_id,))
        else:
            conn.execute("UPDATE cart_items SET quantity = ? WHERE id = ?", (quantity, cart_item_id))
        conn.commit()
        return jsonify(_execute_mcp_tool("view_cart", {}, session["user_id"]))
    finally:
        conn.close()


@app.route("/api/cart/<int:cart_item_id>", methods=["DELETE"])
@login_required_api
def api_delete_cart(cart_item_id):
    conn = get_db_connection()
    try:
        conn.execute(
            "DELETE FROM cart_items WHERE id = ? AND user_id = ?",
            (cart_item_id, session["user_id"]),
        )
        conn.commit()
        return jsonify(_execute_mcp_tool("view_cart", {}, session["user_id"]))
    finally:
        conn.close()


# -------------------- ORDER APIs --------------------

@app.route("/api/orders/preview", methods=["POST"])
@login_required_api
def api_preview_order():
    result = _execute_mcp_tool("preview_order", {}, session["user_id"])
    if "error" in result:
        return jsonify(result), 400
    return jsonify(result)


@app.route("/api/orders/place", methods=["POST"])
@login_required_api
def api_place_order():
    data = request.get_json() or {}
    confirmation_id = data.get("confirmation_id") or ""
    confirm_high_value = bool(data.get("confirm_high_value", False))
    result = _execute_mcp_tool("place_order", {"confirmation_id": confirmation_id, "confirm_high_value": confirm_high_value}, session["user_id"])
    if "error" in result:
        return jsonify(result), 400
    return jsonify(result), 201


@app.route("/api/orders", methods=["GET"])
@login_required_api
def api_list_orders():
    conn = get_db_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM orders WHERE user_id = ? ORDER BY created_at DESC",
            (session["user_id"],),
        ).fetchall()
        orders = []
        for r in rows:
            d = dict(r)
            d["items"] = json.loads(d.pop("items_json"))
            orders.append(d)
        return jsonify({"orders": orders})
    finally:
        conn.close()


@app.route("/api/orders/<int:order_id>", methods=["GET"])
@login_required_api
def api_track_order(order_id):
    result = _execute_mcp_tool("track_order", {"order_id": order_id}, session["user_id"])
    if "error" in result:
        return jsonify(result), 404
    return jsonify(result)


@app.route("/api/orders/<int:order_id>/cancel", methods=["POST"])
@login_required_api
def api_cancel_order(order_id):
    result = _execute_mcp_tool("cancel_order", {"order_id": order_id}, session["user_id"])
    if "error" in result:
        return jsonify(result), 400
    return jsonify(result)


# -------------------- PROFILE API --------------------

@app.route("/api/profile", methods=["GET", "PUT"])
@login_required_api
def api_profile():
    conn = get_db_connection()
    try:
        if request.method == "GET":
            user = conn.execute(
                "SELECT id, name, email, address, dietary_preference, allergies FROM users WHERE id = ?",
                (session["user_id"],),
            ).fetchone()
            return jsonify(dict(user))

        data = request.get_json() or {}
        name = (data.get("name") or "").strip()
        address = (data.get("address") or "").strip()
        dietary_preference = (data.get("dietary_preference") or "none").strip().lower()
        allergies = (data.get("allergies") or "").strip()

        conn.execute(
            """
            UPDATE users
            SET name = COALESCE(NULLIF(?, ''), name),
                address = ?,
                dietary_preference = ?,
                allergies = ?
            WHERE id = ?
            """,
            (name, address, dietary_preference, allergies, session["user_id"]),
        )
        conn.commit()
        if name:
            session["user_name"] = name
        return jsonify({"message": "Profile updated successfully."})
    finally:
        conn.close()


# -------------------- AI CHATBOT API --------------------

async def _call_mcp_http(tool_name: str, args: dict) -> dict:
    """Call an MCP tool over authenticated Streamable HTTP."""
    headers = {"Authorization": f"Bearer {MCP_BEARER_TOKEN}"}
    async with streamablehttp_client(MCP_SERVER_URL, headers=headers) as (read_stream, write_stream, _):
        async with ClientSession(read_stream, write_stream) as mcp_session:
            await mcp_session.initialize()
            result = await mcp_session.call_tool(tool_name, args)
            if result.content and hasattr(result.content[0], "text"):
                return json.loads(result.content[0].text)
            return {"error": "Empty response from MCP server."}


def _execute_mcp_tool(tool_name: str, args: dict, user_id: int) -> dict:
    """Execute one of the 8 MCP tools via authenticated HTTP to the MCP server."""
    payload = dict(args or {})
    payload["user_id"] = user_id
    try:
        return asyncio.run(_call_mcp_http(tool_name, payload))
    except Exception as exc:
        logger.exception("MCP HTTP call failed for tool=%s", tool_name)
        return {"error": f"MCP server communication error: {exc}"}


@app.route("/api/chat", methods=["POST"])
@login_required_api
def api_chat():
    if not GEMINI_API_KEY:
        return jsonify({"error": "GEMINI_API_KEY is not configured on the server."}), 500

    data = request.get_json() or {}
    user_message = (data.get("message") or "").strip()
    history = data.get("history") or []
    if not user_message:
        return jsonify({"error": "Message is required."}), 400

    user_id = session["user_id"]
    conn = get_db_connection()
    user = conn.execute(
        "SELECT name, address, dietary_preference, allergies FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    conn.close()

    system_instruction = (
        f"You are Twiggy Genie, a helpful AI food ordering assistant for {user['name']}.\n"
        f"User profile: dietary_preference='{user['dietary_preference']}', "
        f"allergies='{user['allergies']}', address='{user['address']}'.\n"
        "Use the provided tools to search restaurants, get menus, manage the cart, preview orders, "
        "place orders, track orders, and cancel orders.\n"
        "Rules:\n"
        "1. Always ask for clarification if the user's request is ambiguous.\n"
        "2. Never place an order without first calling preview_order and getting explicit user confirmation.\n"
        "3. If an order exceeds ₹2,000, explicitly ask the user to confirm the high-value order.\n"
        "4. Respect allergies and dietary preferences; if a tool blocks an item, explain why clearly.\n"
        "5. Keep responses concise and friendly."
    )

    client = genai.Client(api_key=GEMINI_API_KEY)
    start_time = time.time()
    tool_calls_log = []

    # Step 1: Extract structured JSON intent from Gemini (no native function calling)
    history_text = "\n".join(
        f"{'User' if m.get('role') == 'user' else 'Assistant'}: {m.get('text', '')}"
        for m in history[-8:]
        if m.get("text")
    )

    intent_prompt = (
        f"You are an intent parser for Twiggy Genie, a food ordering assistant.\n"
        f"User profile: dietary_preference='{user['dietary_preference']}', allergies='{user['allergies']}'.\n"
        f"Conversation history:\n{history_text}\n\n"
        f"Current user message: {user_message}\n\n"
        "Return ONLY a JSON object with these fields:\n"
        "{\n"
        '  "intent": one of ["search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order", "track_order", "cancel_order", "clarify", "chat"],\n'
        '  "query": string (restaurant or cuisine search term, or ""),\n'
        '  "veg_only": boolean,\n'
        '  "restaurant_name": string (if user named a restaurant, else ""),\n'
        '  "item_name": string (if user named a food item, else ""),\n'
        '  "quantity": integer (default 1),\n'
        '  "confirmation_id": string (if user provided or confirmed a CONF-... id, else ""),\n'
        '  "confirm_high_value": boolean (true only if user explicitly confirmed an order over 2000),\n'
        '  "order_id": integer or null,\n'
        '  "clarification_question": string (if intent is "clarify")\n'
        "}"
    )

    try:
        intent_resp = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=intent_prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json"),
        )
        parsed = json.loads(intent_resp.text or "{}")
    except Exception as exc:
        logger.exception("Gemini intent parsing failed for user_id=%s", user_id)
        return jsonify({"error": f"AI intent parsing error: {exc}"}), 500

    intent = (parsed.get("intent") or "chat").strip()
    tool_result = None

    # Step 2: Validate & execute the appropriate MCP tool
    if intent == "clarify":
        reply_text = parsed.get("clarification_question") or "Could you please clarify what you would like to order?"
        return jsonify({"reply": reply_text, "tool_calls": tool_calls_log, "latency_ms": round((time.time() - start_time) * 1000, 2)})

    if intent == "search_restaurants":
        args = {"query": parsed.get("query") or "", "veg_only": bool(parsed.get("veg_only", False))}
        tool_result = _execute_mcp_tool("search_restaurants", args, user_id)
        tool_calls_log.append({"tool": "search_restaurants", "args": args, "result": tool_result})

    elif intent == "get_menu":
        r_name = (parsed.get("restaurant_name") or parsed.get("query") or "").strip()
        search_res = _execute_mcp_tool("search_restaurants", {"query": r_name, "veg_only": False}, user_id)
        tool_calls_log.append({"tool": "search_restaurants", "args": {"query": r_name}, "result": search_res})
        restaurants = search_res.get("restaurants", [])
        if not restaurants:
            tool_result = {"error": f"No restaurant found matching '{r_name}'."}
        else:
            r_id = restaurants[0]["id"]
            tool_result = _execute_mcp_tool("get_menu", {"restaurant_id": r_id}, user_id)
            tool_calls_log.append({"tool": "get_menu", "args": {"restaurant_id": r_id}, "result": tool_result})

    elif intent == "add_to_cart":
        item_name = (parsed.get("item_name") or "").strip().lower()
        qty = int(parsed.get("quantity") or 1)
        r_name = (parsed.get("restaurant_name") or "").strip()
        search_res = _execute_mcp_tool("search_restaurants", {"query": r_name, "veg_only": False}, user_id)
        matched_item = None
        for r in search_res.get("restaurants", []):
            menu_res = _execute_mcp_tool("get_menu", {"restaurant_id": r["id"]}, user_id)
            for m in menu_res.get("menu", []):
                if item_name and item_name in m["name"].lower():
                    matched_item = m
                    break
            if matched_item:
                break

        if not matched_item:
            tool_result = {"error": f"Could not find menu item '{parsed.get('item_name', '')}'. Please check the menu first."}
        else:
            args = {"menu_item_id": matched_item["id"], "quantity": qty}
            tool_result = _execute_mcp_tool("add_to_cart", args, user_id)
            tool_calls_log.append({"tool": "add_to_cart", "args": args, "result": tool_result})

    elif intent == "view_cart":
        tool_result = _execute_mcp_tool("view_cart", {}, user_id)
        tool_calls_log.append({"tool": "view_cart", "args": {}, "result": tool_result})

    elif intent == "preview_order":
        tool_result = _execute_mcp_tool("preview_order", {}, user_id)
        tool_calls_log.append({"tool": "preview_order", "args": {}, "result": tool_result})

    elif intent == "place_order":
        conf_id = (parsed.get("confirmation_id") or "").strip()
        if not conf_id:
            tool_result = {
                "error": "Please preview your order first and provide the confirmation ID (CONF-...) to place the order."
            }
        else:
            args = {"confirmation_id": conf_id, "confirm_high_value": bool(parsed.get("confirm_high_value", False))}
            tool_result = _execute_mcp_tool("place_order", args, user_id)
            tool_calls_log.append({"tool": "place_order", "args": args, "result": tool_result})

    elif intent == "track_order":
        order_id = parsed.get("order_id")
        if not order_id:
            tool_result = {"error": "Please provide your order ID to track it."}
        else:
            args = {"order_id": int(order_id)}
            tool_result = _execute_mcp_tool("track_order", args, user_id)
            tool_calls_log.append({"tool": "track_order", "args": args, "result": tool_result})

    elif intent == "cancel_order":
        order_id = parsed.get("order_id")
        if not order_id:
            tool_result = {"error": "Please provide your order ID to cancel it."}
        else:
            args = {"order_id": int(order_id)}
            tool_result = _execute_mcp_tool("cancel_order", args, user_id)
            tool_calls_log.append({"tool": "cancel_order", "args": args, "result": tool_result})

    # Step 3: Generate friendly natural-language response from actual tool result
    response_prompt = (
        f"{system_instruction}\n\n"
        f"User message: {user_message}\n"
        f"Detected intent: {intent}\n"
        f"Actual backend tool result: {json.dumps(tool_result, ensure_ascii=False)}\n\n"
        "Respond clearly and concisely to the user based ONLY on the actual tool result above. "
        "If there is an error or safety block, explain it clearly. "
        "If preview_order succeeded, show the confirmation_id and ask for explicit confirmation before placing the order."
    )

    try:
        final_resp = client.models.generate_content(model=GEMINI_MODEL, contents=response_prompt)
        latency_ms = round((time.time() - start_time) * 1000, 2)
        reply_text = final_resp.text or "Done."
        return jsonify({"reply": reply_text, "tool_calls": tool_calls_log, "latency_ms": latency_ms})
    except Exception as exc:
        logger.exception("Gemini response generation failed for user_id=%s", user_id)
        return jsonify({"error": f"AI response error: {exc}"}), 500


if __name__ == "__main__":
    port = int(os.getenv("PORT", os.getenv("FLASK_PORT", "5000")))
    debug = os.getenv("FLASK_DEBUG", "false").lower() == "true"
    app.run(host="0.0.0.0", port=port, debug=debug)
