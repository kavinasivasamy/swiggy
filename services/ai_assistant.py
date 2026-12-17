"""Campus Food AI service with optional Gemini integration and grounded local fallback."""

import re
from typing import Any
from flask import current_app
from models import MenuItem, Restaurant


def _build_catalog_snapshot() -> list[dict[str, Any]]:
    """Load non-rejected restaurants and their available menu items from SQLite."""
    restaurants = (
        Restaurant.query.filter(Restaurant.verification_status != "Rejected")
        .order_by(Restaurant.is_popular.desc(), Restaurant.created_at.desc())
        .all()
    )
    catalog = []
    for r in restaurants:
        items = [
            {
                "name": m.name,
                "price": float(m.price),
                "is_veg": m.is_veg,
                "category": m.category,
                "is_trending": m.is_trending,
            }
            for m in r.menu_items.filter_by(is_available=True).all()
        ]
        catalog.append(
            {
                "id": r.id,
                "name": r.name,
                "location": r.location,
                "category": r.category,
                "price_range": r.price_range,
                "favourite_dishes": r.favourite_dishes,
                "verification_status": r.verification_status,
                "source_badge": r.source_badge,
                "avg_rating": r.average_rating,
                "items": items,
            }
        )
    return catalog


def _rule_based_recommend(question: str, catalog: list[dict[str, Any]]) -> dict[str, Any]:
    """Generate grounded recommendations directly from the app's SQLite restaurants & menus."""
    q = (question or "").strip().lower()
    if not catalog:
        return {
            "reply": "There are no restaurants in CampusCircle yet. Try adding a campus restaurant first!",
            "engine": "Local Rule-Based Fallback",
            "suggestions": [],
        }

    # Parse budget if mentioned (e.g. "under 150", "below ₹200", "max 120")
    budget = None
    budget_match = re.search(r"(?:under|below|within|max|less than|around)\s*₹?\s*(\d+)", q)
    if not budget_match:
        budget_match = re.search(r"₹\s*(\d+)", q)
    if budget_match:
        budget = int(budget_match.group(1))
    elif any(w in q for w in ("cheap", "budget", "affordable", "pocket", "economical")):
        budget = 150

    veg_only = any(w in q for w in ("veg", "vegetarian", "pure veg", "paneer")) and "non-veg" not in q
    non_veg = "non-veg" in q or "chicken" in q or "egg" in q
    group_focus = any(w in q for w in ("group", "friends", "five", "party", "team", "sharing", "combo"))

    category_keywords = {
        "north indian": ["north indian", "thali", "paratha", "roti", "paneer", "dal", "butter chicken"],
        "south indian": ["south indian", "dosa", "idli", "vada", "uttapam", "filter coffee"],
        "biryani": ["biryani", "kebab", "pulao", "mughlai"],
        "chinese": ["chinese", "noodles", "manchurian", "momos", "fried rice"],
        "cafe": ["cafe", "coffee", "sandwich", "tea", "chai", "maggi", "snacks"],
        "fast food": ["fast food", "burger", "pizza", "fries", "roll", "wrap", "shawarma"],
        "desserts": ["dessert", "ice cream", "cake", "sweet", "brownie", "shake"],
    }

    matched_cats = [
        cat for cat, kws in category_keywords.items() if any(kw in q for kw in kws)
    ]

    scored_restaurants = []
    matching_dishes = []

    for rest in catalog:
        score = 0
        if rest["verification_status"] == "Verified":
            score += 3
        if "budget" in rest["price_range"].lower():
            score += 2 if (budget is not None and budget <= 160) else 1

        rest_text = f"{rest['name']} {rest['category']} {rest['favourite_dishes']} {rest['location']}".lower()
        for cat in matched_cats:
            if cat in rest["category"].lower() or any(kw in rest_text for kw in category_keywords[cat]):
                score += 4

        # Check specific words in query
        for word in re.findall(r"[a-z]{3,}", q):
            if word in rest_text and word not in {"suggest", "find", "food", "meal", "restaurant", "under", "with", "friends"}:
                score += 2

        eligible_items = []
        for item in rest["items"]:
            if veg_only and not item["is_veg"]:
                continue
            if non_veg and item["is_veg"]:
                continue
            if budget is not None and item["price"] > budget:
                continue
            item_score = score
            item_name_lower = item["name"].lower()
            for word in re.findall(r"[a-z]{3,}", q):
                if word in item_name_lower:
                    item_score += 5
            if item["is_trending"]:
                item_score += 1
            eligible_items.append((item_score, item))

        if eligible_items:
            eligible_items.sort(key=lambda x: (-x[0], x[1]["price"]))
            score += len(eligible_items)
            for sc, it in eligible_items[:2]:
                matching_dishes.append(
                    {
                        "restaurant_id": rest["id"],
                        "restaurant_name": rest["name"],
                        "item_name": it["name"],
                        "price": it["price"],
                        "is_veg": it["is_veg"],
                        "score": sc,
                    }
                )

        if group_focus and len(rest["items"]) >= 3:
            score += 2

        scored_restaurants.append((score, rest, [it for _, it in eligible_items[:3]]))

    scored_restaurants.sort(key=lambda x: (-x[0], -x[1]["avg_rating"]))
    top_rests = [r for r in scored_restaurants if r[0] > 0][:3] or scored_restaurants[:3]
    matching_dishes.sort(key=lambda x: (-x["score"], x["price"]))

    lines = []
    if budget is not None:
        lines.append(f"Here are the best campus options matching your budget (up to ₹{budget}):")
    elif group_focus:
        lines.append("Great picks for a group order with friends (variety + shareable prices):")
    elif veg_only:
        lines.append("Top vegetarian-friendly options available on CampusCircle:")
    else:
        lines.append("Here are my top CampusCircle recommendations based on our campus menu data:")

    suggestions = []
    for _, rest, items in top_rests:
        dish_text = (
            ", ".join(f"{it['name']} (₹{int(it['price'])})" for it in items)
            if items
            else rest["favourite_dishes"]
        )
        lines.append(
            f"• {rest['name']} ({rest['location']} · {rest['category']} · {rest['price_range']} · {rest['source_badge']}) — Try: {dish_text}"
        )
        suggestions.append({"id": rest["id"], "name": rest["name"]})

    if matching_dishes:
        top_dish_str = ", ".join(
            f"{d['item_name']} at {d['restaurant_name']} (₹{int(d['price'])})"
            for d in matching_dishes[:3]
        )
        lines.append(f"Quick Dish Picks: {top_dish_str}.")

    return {
        "reply": "\n".join(lines),
        "engine": "Campus Food AI (Local Smart Matcher)",
        "suggestions": suggestions,
    }


def ask_campus_food_ai(question: str) -> dict[str, Any]:
    """Answer student food queries using Gemini API if configured, else rule-based fallback."""
    clean_q = (question or "").strip()
    if not clean_q:
        return {
            "reply": "Ask me anything about campus food! For example: 'Suggest a meal under ₹150' or 'Find affordable vegetarian food'.",
            "engine": "Campus Food AI",
            "suggestions": [],
        }

    catalog = _build_catalog_snapshot()
    api_key = current_app.config.get("GEMINI_API_KEY", "").strip()
    model_name = current_app.config.get("GEMINI_MODEL", "gemini-2.5-flash").strip()

    if api_key:
        try:
            from google import genai

            client = genai.Client(api_key=api_key)
            compact_catalog = [
                {
                    "name": r["name"],
                    "location": r["location"],
                    "category": r["category"],
                    "price_range": r["price_range"],
                    "status": r["verification_status"],
                    "source": r["source_badge"],
                    "menu": [
                        f"{m['name']} (₹{int(m['price'])}, {'Veg' if m['is_veg'] else 'Non-Veg'})"
                        for m in r["items"][:6]
                    ],
                }
                for r in catalog[:15]
            ]
            prompt = (
                "You are Campus Food AI for Swiggy CampusCircle, a college food discovery and group ordering app in India.\n"
                "Answer concisely using ONLY the restaurants and menu items provided in the JSON catalog below.\n"
                "Never invent restaurants, prices, or live Swiggy availability. Prices are in INR (₹).\n\n"
                f"Catalog: {compact_catalog}\n\n"
                f"Student question: {clean_q}"
            )
            response = client.models.generate_content(model=model_name, contents=prompt)
            text = (getattr(response, "text", None) or "").strip()
            if text:
                return {
                    "reply": text,
                    "engine": "Campus Food AI (Gemini)",
                    "suggestions": [],
                }
        except Exception:
            # Graceful fallback if API key is invalid, quota exceeded, or network unavailable
            pass

    return _rule_based_recommend(clean_q, catalog)
