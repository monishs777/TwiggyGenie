# 🧞 Twiggy Genie – AI Food Ordering Website

An AI-powered food ordering web application built for the **India AI Open Round 2 Hackathon**. Twiggy Genie combines a Swiggy-inspired web interface with a Gemini-powered natural-language ordering assistant and a dedicated Python MCP (Model Context Protocol) server.

- **Live Website**: https://twiggygenie.onrender.com
- **GitHub Repository**: https://github.com/monishs777/TwiggyGenie

---

## Main Features & AI Capabilities
- **8 Complete Pages**: Login/Signup, Home (Restaurants & Search), Restaurant Menu, Shopping Cart, Order Preview & Checkout, My Orders & Tracking, User Profile, and AI Genie Chatbot.
- **Natural-Language AI Ordering**: Understands user requests (e.g., *"Find vegetarian restaurants"*, *"Show me the menu for Pizza Genie"*, *"Add two Paneer Tikka Pizzas"*, *"Preview my order"*) using structured JSON intent extraction with Gemini, executes real MCP tools, and generates friendly responses from actual database results.
- **Clarification & Confirmation**: Asks clarifying questions when requests are ambiguous and requires explicit confirmation before placing orders.

## Technology Stack
- **Frontend**: HTML, CSS, Vanilla JavaScript
- **Backend**: Python Flask (`gunicorn` in production)
- **Database**: SQLite (WAL mode enabled)
- **AI**: Google Gemini API (`google-genai`)
- **MCP Server**: Python `mcp` SDK (`FastMCP` with Streamable HTTP transport & Uvicorn)

## Architecture Overview
```
User -> Flask Web App (app.py)
          ├── Web Pages & REST APIs (/api/*)
          ├── Gemini AI (/api/chat): Structured JSON Intent -> MCP Tool -> Friendly Response
          └── Authenticated HTTP Client (/mcp + Bearer Token)
                    └── MCP Server (mcp_server.py) -> SQLite (twiggy_genie.db)
```
See [ARCHITECTURE.md](ARCHITECTURE.md) for full details.

## MCP Server & Tools
The separate MCP server exposes `/mcp` protected by `Authorization: Bearer <MCP_BEARER_TOKEN>` and provides these eight tools:
1. `search_restaurants` — Search restaurants by name/cuisine or pure-veg filter.
2. `get_menu` — Retrieve restaurant menu annotated with user safety warnings.
3. `add_to_cart` — Add items to cart after allergy and dietary checks.
4. `view_cart` — View cart items, subtotal, delivery fee, and total.
5. `preview_order` — Validate open restaurants, generate a `CONF-...` confirmation ID with 15-minute expiry.
6. `place_order` — Place order using a valid, unexpired confirmation ID.
7. `track_order` — Track order status (ownership-validated).
8. `cancel_order` — Cancel an active order (ownership-validated).

## Safety & Guardrails
- **Allergy Blocking**: Blocks food items matching the user's recorded allergies.
- **Dietary Preferences**: Enforces `vegetarian`, `vegan`, and `jain` (blocking non-veg items and onion/garlic/root vegetables).
- **Closed Restaurant Protection**: Blocks `preview_order` and `place_order` for closed restaurants (`is_open = 0`).
- **High-Value Order Confirmation**: Requires explicit confirmation for orders exceeding ₹2,000.
- **Confirmation ID Validation**: Requires a valid, unexpired, single-use `confirmation_id` from `preview_order`.
- **Authentication & Ownership**: Session-based user auth and strict `user_id` ownership checks on carts and orders.

## Local Installation & Setup
1. Clone the repository and create a virtual environment:
   ```bash
   git clone https://github.com/monishs777/TwiggyGenie.git
   cd TwiggyGenie
   python -m venv venv
   venv\Scripts\activate   # Windows
   pip install -r requirements.txt
   ```
2. Configure environment variables:
   ```bash
   copy .env.example .env
   ```
   Set `GEMINI_API_KEY`, `FLASK_SECRET_KEY`, and `MCP_BEARER_TOKEN` in `.env` (never commit `.env`).
3. Run locally in two terminals:
   ```bash
   # Terminal 1
   python mcp_server.py

   # Terminal 2
   python app.py
   ```
   Open `http://127.0.0.1:5000` (Demo user: `demo@twiggygenie.in` / `demo123`).

## Evaluation Results
Run the automated evaluation suite:
```bash
python evaluate.py
```
- **Total Scenarios**: 28
- **Passed**: 28
- **Failed**: 0

Covers restaurant search, menu retrieval, cart management, order preview, confirmation ID validation & expiry, order placement, tracking, cancellation, allergy blocking, vegetarian/vegan/Jain restrictions, closed restaurant blocking, ₹2,000 high-value confirmation, and user ownership.

## Deployment (Render)
Deployed as a **single Render Web Service** using `start.sh` and a **Persistent Disk** (`/var/data`):
- **Build Command**: `pip install -r requirements.txt`
- **Start Command**: `bash start.sh`
- **Environment Variables**: `DATABASE_PATH=/var/data/twiggy_genie.db`, `MCP_SERVER_URL=http://127.0.0.1:8000/mcp`, `MCP_BEARER_TOKEN`, `FLASK_SECRET_KEY`, `GEMINI_API_KEY`, `GEMINI_MODEL`

## Known Limitations
- Uses SQLite on a single-service Persistent Disk rather than a distributed database.
- Sample restaurant and menu data are seeded locally for demonstration.
