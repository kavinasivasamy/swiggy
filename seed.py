"""Database initialization and idempotent seed data for Swiggy CampusCircle."""

from decimal import Decimal
from models import (
    MenuItem,
    Poll,
    PollOption,
    Restaurant,
    RestaurantReview,
    User,
    db,
)
from services.rewards_service import award_points, get_or_create_reward_account


def seed_database() -> None:
    """Create tables and populate realistic Indian campus seed data if empty."""
    db.create_all()

    if User.query.first() is not None:
        return

    # 1. Seed Demo Users
    admin = User(
        name="CampusCircle Admin",
        email="admin@campuscircle.edu",
        college_name="CampusCircle Central",
        role="admin",
    )
    admin.set_password("Admin@123")

    aarav = User(
        name="Aarav Sharma",
        email="aarav@iitcampus.edu",
        college_name="IIT Bombay Campus",
        role="student",
    )
    aarav.set_password("Campus@123")

    priya = User(
        name="Priya Nair",
        email="priya@iitcampus.edu",
        college_name="IIT Bombay Campus",
        role="student",
    )
    priya.set_password("Campus@123")

    rohan = User(
        name="Rohan Kulkarni",
        email="rohan@nitcampus.edu",
        college_name="NIT Surathkal Campus",
        role="student",
    )
    rohan.set_password("Campus@123")

    db.session.add_all([admin, aarav, priya, rohan])
    db.session.flush()

    for u in (admin, aarav, priya, rohan):
        get_or_create_reward_account(u.id)

    # 2. Seed Restaurants (clearly separating Community Submitted vs Sample Swiggy-Style Listing)
    seed_restaurants = [
        {
            "name": "Sharma Ji Ki Tapri & Maggi Point",
            "location": "Main Gate Road, Opposite Hostel 4",
            "category": "Cafe",
            "price_range": "Budget (₹50-₹150)",
            "favourite_dishes": "Masala Cheese Maggi, Adrak Chai, Bun Maska",
            "description": "Late-night campus hangout loved by hostelers for quick hot snacks and ginger chai.",
            "student_recommendation": "Best post-lab snack under ₹100. Ask for extra butter on the bun maska!",
            "verification_status": "Verified",
            "source_type": "community",
            "is_popular": True,
            "submitted_by": aarav,
            "menu": [
                ("Special Cheese Masala Maggi", "Loaded campus-style Maggi with sweet corn and cheese", "Snacks", "70.00", True, True),
                ("Adrak Elaichi Chai (2 Cups)", "Freshly brewed campus ginger cardamom tea", "Beverages", "40.00", True, True),
                ("Crispy Bun Maska", "Toasted sweet bun layered with salted butter", "Snacks", "45.00", True, False),
                ("Paneer Grilled Sandwich", "Three-layer grilled sandwich with mint chutney", "Snacks", "95.00", True, False),
            ],
        },
        {
            "name": "Madras Anna Dosa Corner",
            "location": "Academic Block Back Lane",
            "category": "South Indian",
            "price_range": "Budget (₹50-₹150)",
            "favourite_dishes": "Mysore Masala Dosa, Ghee Podi Idli, Filter Coffee",
            "description": "Authentic crispy dosas and steaming idlis served fast between lectures.",
            "student_recommendation": "Super affordable vegetarian breakfast and lunch with unlimited sambar!",
            "verification_status": "Verified",
            "source_type": "community",
            "is_popular": True,
            "submitted_by": priya,
            "menu": [
                ("Mysore Masala Dosa", "Crisp dosa with spicy red chutney and potato masala", "Dosa", "90.00", True, True),
                ("Ghee Podi Idli (3 pcs)", "Soft idlis tossed in roasted gun-powder and ghee", "Idli", "75.00", True, True),
                ("Onion Rava Uttapam", "Thick semolina pancake topped with onions and coriander", "Uttapam", "105.00", True, False),
                ("Traditional Filter Coffee", "Brass tumbler South Indian filter coffee", "Beverages", "35.00", True, False),
            ],
        },
        {
            "name": "Punjabi Rasoi Dhaba",
            "location": "North Campus Market, Shop 12",
            "category": "North Indian",
            "price_range": "Moderate (₹150-₹350)",
            "favourite_dishes": "Paneer Butter Masala Thali, Aloo Paratha, Dal Makhani",
            "description": "Hearty North Indian meals and hostel dinner combos built for hungry student groups.",
            "student_recommendation": "One Deluxe Thali easily fills you up after sports practice.",
            "verification_status": "Verified",
            "source_type": "swiggy_sample",
            "is_popular": True,
            "submitted_by": rohan,
            "menu": [
                ("Student Paneer Deluxe Thali", "Paneer butter masala, dal, 2 butter naan, jeera rice & gulab jamun", "Thali", "180.00", True, True),
                ("Butter Chicken Meal Box", "Creamy butter chicken served with 2 tandoori rotis", "Combos", "210.00", False, True),
                ("Stuffed Aloo Paratha (2 pcs)", "Served with curd, butter & mango pickle", "Breads", "110.00", True, False),
                ("Sweet Mango Lassi", "Thick chilled yogurt lassi topped with pistachio", "Beverages", "70.00", True, False),
            ],
        },
        {
            "name": "Nizam Biryani & Rolls",
            "location": "South Plaza, Near Metro Pillar 18",
            "category": "Biryani",
            "price_range": "Moderate (₹150-₹350)",
            "favourite_dishes": "Hyderabadi Chicken Dum Biryani, Paneer Tikka Roll",
            "description": "Fragrant dum biryanis and kathi rolls ideal for weekend hostel group feasts.",
            "student_recommendation": "Great for 5-friend orders because rolls and half biryanis split cleanly.",
            "verification_status": "Verified",
            "source_type": "swiggy_sample",
            "is_popular": True,
            "submitted_by": aarav,
            "menu": [
                ("Hyderabadi Chicken Dum Biryani", "Slow-cooked basmati biryani with mirchi ka salan & raita", "Biryani", "190.00", False, True),
                ("Subz Veg Dum Biryani", "Spiced vegetable biryani with paneer cubes and raita", "Biryani", "150.00", True, False),
                ("Double Egg Chicken Kathi Roll", "Flaky paratha stuffed with spiced chicken & egg", "Rolls", "130.00", False, True),
                ("Paneer Tikka Kathi Roll", "Char-grilled paneer cubes wrapped in laccha paratha", "Rolls", "120.00", True, False),
            ],
        },
        {
            "name": "Wok & Momos Hub",
            "location": "Student Activity Centre Lane",
            "category": "Chinese",
            "price_range": "Budget (₹50-₹150)",
            "favourite_dishes": "Kurkure Veg Momos, Chilli Garlic Noodles",
            "description": "Indo-Chinese street bowls and steamed/fried momos right outside the SAC.",
            "student_recommendation": "Veg Hakka Noodles + Momos combo is unbeatable for under ₹150.",
            "verification_status": "Verified",
            "source_type": "community",
            "is_popular": False,
            "submitted_by": rohan,
            "menu": [
                ("Steamed Veg Momos (8 pcs)", "Served with fiery red chilli garlic chutney", "Momos", "85.00", True, True),
                ("Veg Hakka Noodles", "Wok-tossed noodles with crisp bell peppers and cabbage", "Noodles", "115.00", True, False),
                ("Chicken Schezwan Fried Rice", "Spicy fried rice tossed with shredded chicken", "Rice", "145.00", False, False),
                ("Crispy Veg Manchurian", "8 Manchurian balls in tangy soy garlic sauce", "Starters", "125.00", True, False),
            ],
        },
        {
            "name": "Campus Bakehouse & Shakes",
            "location": "Library Courtyard Kiosk",
            "category": "Desserts",
            "price_range": "Budget (₹50-₹150)",
            "favourite_dishes": "Belgian Chocolate Brownie, Cold Coffee Frappe",
            "description": "Fresh bakery snacks, iced coffees and birthday treats on campus.",
            "student_recommendation": "Pending admin check — newly opened near the central library!",
            "verification_status": "Pending",
            "source_type": "community",
            "is_popular": False,
            "submitted_by": priya,
            "menu": [
                ("Thick Cold Coffee Frappe", "Blended espresso with vanilla ice cream", "Beverages", "95.00", True, True),
                ("Warm Choco Walnut Brownie", "Fudgy chocolate brownie served warm", "Desserts", "85.00", True, False),
                ("Classic Veg Cheese Burger", "Crispy herb patty with cheddar slice", "Snacks", "105.00", True, False),
            ],
        },
    ]

    created_restaurants = []
    for r_data in seed_restaurants:
        rest = Restaurant(
            name=r_data["name"],
            normalized_key=Restaurant.make_normalized_key(r_data["name"], r_data["location"]),
            location=r_data["location"],
            category=r_data["category"],
            price_range=r_data["price_range"],
            favourite_dishes=r_data["favourite_dishes"],
            description=r_data["description"],
            student_recommendation=r_data["student_recommendation"],
            verification_status=r_data["verification_status"],
            source_type=r_data["source_type"],
            is_popular=r_data["is_popular"],
            submitted_by_id=r_data["submitted_by"].id,
        )
        db.session.add(rest)
        db.session.flush()
        created_restaurants.append(rest)

        for item_name, desc, cat, price, is_veg, is_trending in r_data["menu"]:
            db.session.add(
                MenuItem(
                    restaurant_id=rest.id,
                    name=item_name,
                    description=desc,
                    category=cat,
                    price=Decimal(price),
                    is_veg=is_veg,
                    is_trending=is_trending,
                )
            )

        award_points(
            r_data["submitted_by"].id,
            "restaurant_added",
            rest.id,
            f"Submitted campus restaurant: {rest.name}",
        )
        if rest.verification_status == "Verified":
            award_points(
                r_data["submitted_by"].id,
                "restaurant_verified",
                rest.id,
                f"Restaurant verified by admin: {rest.name}",
            )

    # 3. Seed Reviews
    r_maggi, r_dosa, r_dhaba, r_biryani = created_restaurants[:4]
    seed_reviews = [
        (r_maggi, priya, 5, "Life saver during exam week! Cheese Maggi + Chai hits the spot."),
        (r_dosa, aarav, 5, "Super fast service and Mysore Masala Dosa is genuinely crisp."),
        (r_dhaba, priya, 4, "Big portions and great value when splitting a hostel dinner."),
        (r_biryani, rohan, 5, "Authentic dum aroma and great kathi rolls for late nights."),
    ]
    for rest, user, rating, comment in seed_reviews:
        db.session.add(
            RestaurantReview(
                restaurant_id=rest.id,
                user_id=user.id,
                rating=rating,
                comment=comment,
                is_verified_review=True,
            )
        )
        award_points(
            user.id,
            "verified_review",
            rest.id,
            f"Reviewed {rest.name}",
        )

    # 4. Seed a sample Campus Food Poll
    poll = Poll(
        title="Friday Night Hostel 4 Dinner Poll",
        description="Vote where we should start tonight's group order!",
        created_by_id=aarav.id,
        status="open",
    )
    db.session.add(poll)
    db.session.flush()
    for rest, suggester in [(r_dhaba, aarav), (r_biryani, priya), (r_dosa, rohan)]:
        db.session.add(
            PollOption(poll_id=poll.id, restaurant_id=rest.id, suggested_by_id=suggester.id)
        )

    db.session.commit()
