# Twiggy Genie – Architecture

## System Overview
Twiggy Genie is composed of three main layers:
1. **Frontend (HTML / CSS / Vanilla JS)**: Served by Flask templates (`templates/`) and static assets (`static/`). Communicates with Flask REST APIs via `fetch`. No API keys or database logic exist in the frontend.
2. **Backend & AI Orchestrator (`app.py`)**:
   - Handles session-based authentication (`werkzeug.security` password hashing).
   - Serves HTML pages and `/api/*` JSON endpoints.
   - Integrates with the Gemini API (`google-genai`) on `/api/chat`, exposing the 8 MCP tools as function declarations.
3. **MCP Server (`mcp_server.py`) & Database (`db.py`, `safety.py`)**:
   - Built with `mcp.server.fastmcp.FastMCP` and Starlette.
   - Exposes `/mcp` protected by `BearerAuthMiddleware`.
   - Enforces safety checks (`safety.py`) and persists all state in SQLite (`twiggy_genie.db`).

## Order Placement & Safety Flow
1. `add_to_cart` checks `safety.check_item_safety(user, item)` for allergy overlaps and dietary preference conflicts (`vegetarian`, `vegan`, `jain`).
2. `preview_order` verifies all restaurants in the cart are open (`is_open == 1`), computes subtotal, delivery fee (₹40), and total, stores a snapshot in `order_previews` with a 15-minute `expires_at` timestamp, and returns a unique `confirmation_id`.
3. If `total > ₹2,000`, `requires_high_value_confirm` is set to `True`.
4. `place_order` validates `confirmation_id` ownership, expiry (`expires_at`), restaurant open status, and `confirm_high_value` before creating the order in `orders` and clearing `cart_items`.
5. `app.py` communicates with `mcp_server.py` over authenticated Streamable HTTP (`/mcp` with `Authorization: Bearer <MCP_BEARER_TOKEN>`).

## Production Deployment (Render)
- Deployed as a single Render Web Service via `start.sh`:
  - `uvicorn mcp_server:app --host 127.0.0.1 --port 8000` runs internally.
  - `gunicorn app:app --bind 0.0.0.0:$PORT` serves the public web app and connects to `http://127.0.0.1:8000/mcp` with bearer-token auth.
- Both processes share the same SQLite database at `/var/data/twiggy_genie.db` with WAL mode (`PRAGMA journal_mode=WAL;`) enabled for safe concurrent access.
