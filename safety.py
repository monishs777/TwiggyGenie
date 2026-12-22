HIGH_VALUE_THRESHOLD = 2000.0
JAIN_PROHIBITED_INGREDIENTS = {
    "onion",
    "garlic",
    "potato",
    "ginger",
    "carrot",
    "beetroot",
    "radish",
}


def parse_csv_set(value: str) -> set[str]:
    """Parse a comma-separated string into a lowercase set of non-empty tokens."""
    if not value:
        return set()
    return {item.strip().lower() for item in value.split(",") if item.strip()}


def check_item_safety(user_row, item_row) -> tuple[bool, str | None]:
    """
    Validate a menu item against a user's allergies and dietary preferences.
    Returns (is_safe, error_message).
    """
    user_allergies = parse_csv_set(user_row["allergies"] or "")
    item_allergens = parse_csv_set(item_row["allergens"] or "")

    overlap = user_allergies & item_allergens
    if overlap:
        allergen_list = ", ".join(sorted(overlap))
        return (
            False,
            f"Safety block: '{item_row['name']}' contains {allergen_list}, which matches your recorded allergy.",
        )

    pref = (user_row["dietary_preference"] or "none").strip().lower()
    if pref == "vegetarian" and not item_row["is_veg"]:
        return (
            False,
            f"Dietary block: '{item_row['name']}' is non-vegetarian, which conflicts with your vegetarian preference.",
        )
    if pref == "vegan" and not item_row["is_vegan"]:
        return (
            False,
            f"Dietary block: '{item_row['name']}' is not vegan, which conflicts with your vegan preference.",
        )
    if pref == "jain":
        if not item_row["is_veg"]:
            return (
                False,
                f"Dietary block: '{item_row['name']}' is non-vegetarian, which conflicts with your Jain preference.",
            )
        text = f"{item_row['name']} {item_row['description']} {item_row['allergens']}".lower()
        found = [ing for ing in sorted(JAIN_PROHIBITED_INGREDIENTS) if ing in text]
        if found:
            return (
                False,
                f"Dietary block (Jain): '{item_row['name']}' contains prohibited ingredient(s): {', '.join(found)}.",
            )

    return True, None


def requires_high_value_confirmation(total: float) -> bool:
    """Return True if the order total exceeds ₹2,000."""
    return float(total) > HIGH_VALUE_THRESHOLD
