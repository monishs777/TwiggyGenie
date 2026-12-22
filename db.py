import os
import sqlite3
from werkzeug.security import generate_password_hash

DATABASE_PATH = os.getenv("DATABASE_PATH", "twiggy_genie.db")


def get_db_connection():
    """Return a SQLite connection with row_factory set to sqlite3.Row."""
    conn = sqlite3.connect(DATABASE_PATH, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_db():
    """Create tables if they do not exist and seed sample data if empty."""
    conn = get_db_connection()
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            address TEXT DEFAULT '',
            dietary_preference TEXT DEFAULT 'none',
            allergies TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS restaurants (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            cuisine TEXT NOT NULL,
            rating REAL DEFAULT 4.2,
            delivery_time TEXT DEFAULT '30-35 mins',
            is_veg_only INTEGER DEFAULT 0,
            is_open INTEGER DEFAULT 1,
            image_emoji TEXT DEFAULT '🍽️',
            address TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS menu_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            restaurant_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            description TEXT DEFAULT '',
            price REAL NOT NULL,
            is_veg INTEGER DEFAULT 1,
            is_vegan INTEGER DEFAULT 0,
            allergens TEXT DEFAULT '',
            category TEXT DEFAULT 'Main Course',
            FOREIGN KEY (restaurant_id) REFERENCES restaurants(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS cart_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            menu_item_id INTEGER NOT NULL,
            quantity INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, menu_item_id),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (menu_item_id) REFERENCES menu_items(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS order_previews (
            confirmation_id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            items_json TEXT NOT NULL,
            subtotal REAL NOT NULL,
            delivery_fee REAL NOT NULL,
            total REAL NOT NULL,
            requires_high_value_confirm INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            expires_at TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            restaurant_id INTEGER,
            items_json TEXT NOT NULL,
            total REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'confirmed',
            delivery_address TEXT NOT NULL,
            confirmation_id TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );
        """
    )

    # Lightweight migrations for existing databases
    rest_cols = {row[1] for row in cur.execute("PRAGMA table_info(restaurants)").fetchall()}
    if "is_open" not in rest_cols:
        cur.execute("ALTER TABLE restaurants ADD COLUMN is_open INTEGER DEFAULT 1")

    prev_cols = {row[1] for row in cur.execute("PRAGMA table_info(order_previews)").fetchall()}
    if "expires_at" not in prev_cols:
        cur.execute("ALTER TABLE order_previews ADD COLUMN expires_at TEXT")

    # Seed sample data only if restaurants table is empty
    count = cur.execute("SELECT COUNT(*) FROM restaurants").fetchone()[0]
    if count == 0:
        _seed_data(cur)

    conn.commit()
    conn.close()


def _seed_data(cur):
    """Insert sample restaurants, menu items, and a demo user."""
    # Demo user for quick testing
    cur.execute(
        """
        INSERT INTO users (name, email, password_hash, address, dietary_preference, allergies)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            "Aarav Sharma",
            "demo@twiggygenie.in",
            generate_password_hash("demo123"),
            "42 MG Road, Indiranagar, Bengaluru 560038",
            "vegetarian",
            "peanuts",
        ),
    )

    restaurants = [
        ("Green Leaf Kitchen", "North Indian, Pure Veg", 4.6, "25-30 mins", 1, "🥗", "Indiranagar, Bengaluru"),
        ("Spice Route Biryani", "Hyderabadi, Mughlai", 4.4, "30-40 mins", 0, "🍛", "Koramangala, Bengaluru"),
        ("Pizza Genie", "Italian, Fast Food", 4.5, "20-25 mins", 0, "🍕", "HSR Layout, Bengaluru"),
        ("Dosa Plaza", "South Indian, Pure Veg", 4.7, "15-20 mins", 1, "🥞", "Jayanagar, Bengaluru"),
        ("Wok & Bowl", "Asian, Chinese, Thai", 4.3, "35-40 mins", 0, "🍜", "Whitefield, Bengaluru"),
    ]
    cur.executemany(
        """
        INSERT INTO restaurants (name, cuisine, rating, delivery_time, is_veg_only, image_emoji, address)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        restaurants,
    )

    menu_items = [
        # 1: Green Leaf Kitchen (Pure Veg)
        (1, "Paneer Butter Masala", "Rich creamy tomato gravy with soft paneer cubes", 280.0, 1, 0, "dairy", "Main Course"),
        (1, "Dal Tadka", "Yellow lentils tempered with cumin and garlic", 190.0, 1, 1, "", "Main Course"),
        (1, "Garlic Naan", "Tandoor-baked flatbread with fresh garlic", 60.0, 1, 0, "gluten,dairy", "Breads"),
        (1, "Veg Pulao", "Fragrant basmati rice cooked with seasonal vegetables", 220.0, 1, 1, "", "Rice"),
        # 2: Spice Route Biryani
        (2, "Hyderabadi Chicken Biryani", "Slow-cooked basmati rice with spiced chicken", 340.0, 0, 0, "", "Biryani"),
        (2, "Veg Dum Biryani", "Aromatic vegetable biryani served with raita", 260.0, 1, 0, "dairy", "Biryani"),
        (2, "Mutton Rogan Josh", "Tender mutton in Kashmiri spices", 420.0, 0, 0, "", "Main Course"),
        (2, "Peanut Masala", "Roasted peanuts tossed with onions and spices", 140.0, 1, 1, "peanuts", "Starters"),
        # 3: Pizza Genie
        (3, "Paneer Tikka Pizza", "Wood-fired pizza topped with spiced paneer and peppers", 380.0, 1, 0, "gluten,dairy", "Pizza"),
        (3, "Margherita Pizza", "Classic tomato sauce, mozzarella, and basil", 290.0, 1, 0, "gluten,dairy", "Pizza"),
        (3, "Pepperoni Feast Pizza", "Loaded with chicken pepperoni and mozzarella", 450.0, 0, 0, "gluten,dairy", "Pizza"),
        (3, "Vegan Margherita", "Plant-based cheese with fresh basil on thin crust", 320.0, 1, 1, "gluten", "Pizza"),
        # 4: Dosa Plaza (Pure Veg)
        (4, "Masala Dosa", "Crispy rice crepe stuffed with spiced potato", 130.0, 1, 1, "", "South Indian"),
        (4, "Ghee Roast Dosa", "Crispy dosa roasted in pure cow ghee", 160.0, 1, 0, "dairy", "South Indian"),
        (4, "Idli Sambar (3 pcs)", "Steamed rice cakes with lentil sambar and chutney", 90.0, 1, 1, "", "South Indian"),
        (4, "Filter Coffee", "Traditional South Indian filter coffee", 50.0, 1, 0, "dairy", "Beverages"),
        # 5: Wok & Bowl
        (5, "Kung Pao Chicken", "Stir-fried chicken with peanuts, chilies, and veggies", 310.0, 0, 0, "peanuts,soy", "Main Course"),
        (5, "Veg Hakka Noodles", "Wok-tossed noodles with crisp vegetables", 210.0, 1, 1, "gluten,soy", "Noodles"),
        (5, "Thai Green Curry (Veg)", "Coconut milk curry with exotic vegetables", 290.0, 1, 1, "", "Main Course"),
        (5, "Prawn Tempura", "Crispy battered prawns with sweet chili dip", 390.0, 0, 0, "shellfish,gluten", "Starters"),
    ]
    cur.executemany(
        """
        INSERT INTO menu_items (restaurant_id, name, description, price, is_veg, is_vegan, allergens, category)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        menu_items,
    )


if __name__ == "__main__":
    init_db()
    print(f"Database initialized at {DATABASE_PATH}")
