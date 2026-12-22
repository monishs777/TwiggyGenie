import os
import time
from db import get_db_connection, init_db
from mcp_server import (
    add_to_cart,
    cancel_order,
    get_menu,
    place_order,
    preview_order,
    search_restaurants,
    track_order,
    view_cart,
)


def run_evaluation():
    init_db()
    conn = get_db_connection()
    demo_user = conn.execute("SELECT id FROM users WHERE email = 'demo@twiggygenie.in'").fetchone()
    user_id = demo_user["id"]
    conn.close()

    scenarios = []
    tool_calls = 0
    constraint_violations = 0

    def record(name, fn, expect_ok=True):
        nonlocal tool_calls, constraint_violations
        t0 = time.time()
        res = fn()
        latency_ms = round((time.time() - t0) * 1000, 2)
        tool_calls += 1
        has_error = isinstance(res, dict) and "error" in res
        if has_error and res.get("blocked"):
            constraint_violations += 1
        passed = (not has_error) if expect_ok else has_error
        scenarios.append({"name": name, "passed": passed, "latency_ms": latency_ms, "result": res})
        return res

    # 1-5: Search & Menu
    record("1. Search all restaurants", lambda: search_restaurants(user_id))
    record("2. Search veg-only restaurants", lambda: search_restaurants(user_id, veg_only=True))
    record("3. Search 'Pizza' restaurants", lambda: search_restaurants(user_id, query="Pizza"))
    record("4. Get menu for Green Leaf Kitchen (id=1)", lambda: get_menu(user_id, 1))
    record("5. Get menu for non-existent restaurant (id=999)", lambda: get_menu(user_id, 999), expect_ok=False)

    # 6-10: Safety & Allergy Blocking (demo user is vegetarian + allergic to peanuts)
    record("6. Add Paneer Butter Masala (id=1, safe)", lambda: add_to_cart(user_id, 1, 1))
    record("7. Block Peanut Masala (id=8, peanut allergy)", lambda: add_to_cart(user_id, 8, 1), expect_ok=False)
    record("8. Block Hyderabadi Chicken Biryani (id=5, non-veg)", lambda: add_to_cart(user_id, 5, 1), expect_ok=False)
    record("9. Block Kung Pao Chicken (id=17, non-veg + peanuts)", lambda: add_to_cart(user_id, 17, 1), expect_ok=False)
    record("10. Add Masala Dosa (id=13, safe)", lambda: add_to_cart(user_id, 13, 2))

    # 11-15: Cart & Order Preview / Placement
    record("11. View cart", lambda: view_cart(user_id))
    record("12. Reject invalid quantity (0)", lambda: add_to_cart(user_id, 1, 0), expect_ok=False)
    preview = record("13. Preview order", lambda: preview_order(user_id))
    conf_id = preview.get("confirmation_id", "")
    record("14. Reject place_order with invalid confirmation_id", lambda: place_order(user_id, "INVALID-ID"), expect_ok=False)
    placed = record("15. Place order with valid confirmation_id", lambda: place_order(user_id, conf_id))
    order_id = placed.get("order_id", 1)

    # 16-20: Tracking, Cancellation, Ownership
    record("16. Track placed order", lambda: track_order(user_id, order_id))
    record("17. Reject tracking non-existent order (9999)", lambda: track_order(user_id, 9999), expect_ok=False)
    record("18. Reject tracking order by another user (user_id=999)", lambda: track_order(999, order_id), expect_ok=False)
    record("19. Cancel placed order", lambda: cancel_order(user_id, order_id))
    record("20. Reject cancelling already cancelled order", lambda: cancel_order(user_id, order_id), expect_ok=False)

    # 21-25: High-Value Order (> ₹2,000) & Edge Cases
    record("21. Add 6 Paneer Tikka Pizzas (id=9, ₹2280)", lambda: add_to_cart(user_id, 9, 6))
    hv_preview = record("22. Preview high-value order (> ₹2,000)", lambda: preview_order(user_id))
    hv_conf = hv_preview.get("confirmation_id", "")
    record("23. Block high-value order without confirm_high_value", lambda: place_order(user_id, hv_conf, False), expect_ok=False)
    hv_placed = record("24. Place high-value order with confirm_high_value=True", lambda: place_order(user_id, hv_conf, True))
    record("25. Clean up high-value test order via cancel", lambda: cancel_order(user_id, hv_placed.get("order_id", 1)))

    # 26-28: Jain filtering, Closed restaurant, Confirmation ID expiry
    conn = get_db_connection()
    conn.execute("UPDATE users SET dietary_preference = 'jain' WHERE id = ?", (user_id,))
    conn.commit()
    conn.close()
    record("26. Block Garlic Naan for Jain user (contains garlic)", lambda: add_to_cart(user_id, 3, 1), expect_ok=False)

    conn = get_db_connection()
    conn.execute("UPDATE users SET dietary_preference = 'vegetarian' WHERE id = ?", (user_id,))
    conn.execute("UPDATE restaurants SET is_open = 0 WHERE id = 1")
    conn.commit()
    conn.close()
    add_to_cart(user_id, 1, 1)
    record("27. Block preview_order for closed restaurant", lambda: preview_order(user_id), expect_ok=False)

    conn = get_db_connection()
    conn.execute("UPDATE restaurants SET is_open = 1 WHERE id = 1")
    conn.commit()
    conn.close()
    exp_preview = preview_order(user_id)
    exp_conf = exp_preview.get("confirmation_id", "")
    conn = get_db_connection()
    conn.execute("UPDATE order_previews SET expires_at = '2020-01-01T00:00:00+00:00' WHERE confirmation_id = ?", (exp_conf,))
    conn.commit()
    conn.close()
    record("28. Reject expired confirmation_id in place_order", lambda: place_order(user_id, exp_conf), expect_ok=False)

    passed_count = sum(1 for s in scenarios if s["passed"])
    failed_count = len(scenarios) - passed_count
    avg_latency = round(sum(s["latency_ms"] for s in scenarios) / len(scenarios), 2)

    print("=== Twiggy Genie Evaluation Report ===")
    for s in scenarios:
        status = "PASS" if s["passed"] else "FAIL"
        print(f"[{status}] {s['name']} ({s['latency_ms']} ms)")
    print("\nSummary:")
    print(f"  Total Scenarios      : {len(scenarios)}")
    print(f"  Passed               : {passed_count}")
    print(f"  Failed               : {failed_count}")
    print(f"  Constraint Violations: {constraint_violations}")
    print(f"  Total Tool Calls     : {tool_calls}")
    print(f"  Avg Latency          : {avg_latency} ms")
    print("  Estimated AI Cost    : $0.00 (local MCP tool evaluation)")


if __name__ == "__main__":
    run_evaluation()
