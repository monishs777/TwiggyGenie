# 🧞 Twiggy Genie – AI Food Ordering Website

A complete, beginner-friendly AI-powered food ordering web application built for the **India AI Open Round 2 Hackathon**.

## Features
- **8 Complete Pages**: Login/Signup, Home (Restaurants & Search), Restaurant Menu, Shopping Cart, Order Preview & Checkout, My Orders & Tracking, User Profile, and AI Genie Chatbot.
- **SQLite Persistence**: Users, restaurants, menu items, carts, order previews, and orders are stored in SQLite (`twiggy_genie.db`).
- **MCP Server (`/mcp`)**: Separate Python MCP server using the official `mcp` SDK with bearer-token authentication and 8 exact tools:
  - `search_restaurants`
  - `get_menu`
  - `add_to_cart`
  - `view_cart`
  - `preview_order`
  - `place_order`
  - `track_order`
  - `cancel_order`
- **AI Assistant**: Powered by the Gemini API (`google-genai`) with function calling to search, add items, preview, and place orders safely.
- **Safety Guardrails**:
  - Blocks food items matching user's recorded allergies.
  - Enforces dietary preferences (`vegetarian`, `vegan`, `jain` — blocking non-veg and onion/garlic/root vegetables).
  - Blocks `preview_order` and `place_order` for closed restaurants (`is_open = 0`).
  - Requires explicit confirmation for orders exceeding ₹2,000.
  - Requires a valid, unexpired `confirmation_id` (15-minute TTL) from `preview_order` before `place_order`.
  - Validates user authentication and order ownership.

## Setup & Installation
1. Install Python 3.10+ and create a virtual environment:
   ```bash
   python -m venv venv
   venv\Scripts\activate   # On Windows
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and set your `GEMINI_API_KEY`:
   ```bash
   copy .env.example .env
   ```

## Running the Application
Open two terminals:

**Terminal 1 – Start the MCP Server:**
```bash
python mcp_server.py
```
Runs at `http://127.0.0.1:8000/mcp` (requires `Authorization: Bearer <MCP_BEARER_TOKEN>`).

**Terminal 2 – Start the Flask Web App (Frontend + Backend):**
```bash
python app.py
```
Open `http://127.0.0.1:5000` in your browser.

Demo credentials: `demo@twiggygenie.in` / `demo123`

## Running the Evaluation
```bash
python evaluate.py
```
Runs 25 ordering scenarios and reports pass/fail counts, constraint violations, tool calls, and latency.

## Deploying on Render (Single Web Service)
Deploy as **one Render Web Service** with a **Persistent Disk** so Flask and the MCP server share the same SQLite database:

- **Build Command**: `pip install -r requirements.txt`
- **Start Command**: `bash start.sh`
- **Persistent Disk**: Mount Path `/var/data` (1 GB)
- **Environment Variables**:
  - `DATABASE_PATH=/var/data/twiggy_genie.db`
  - `MCP_SERVER_URL=http://127.0.0.1:8000/mcp`
  - `MCP_BEARER_TOKEN=<your-secret-token>`
  - `FLASK_SECRET_KEY=<your-random-secret>`
  - `GEMINI_API_KEY=<your-gemini-key>`
  - `GEMINI_MODEL=gemini-2.5-flash`
