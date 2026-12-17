"""Campus restaurant discovery, submission, editing, menus, and reviews."""

from decimal import Decimal, InvalidOperation
from flask import Blueprint, flash, g, redirect, render_template, request, url_for
from sqlalchemy import or_
from models import MenuItem, Restaurant, RestaurantReview, db
from routes import login_required
from services.rewards_service import award_points
from services.swiggy_mcp import SwiggyMCPService

restaurants_bp = Blueprint("restaurants", __name__, url_prefix="/restaurants")

CATEGORIES = [
    "North Indian",
    "South Indian",
    "Chinese",
    "Biryani",
    "Fast Food",
    "Cafe",
    "Street Food",
    "Desserts",
]

PRICE_RANGES = [
    "Budget (₹50-₹150)",
    "Moderate (₹150-₹350)",
    "Premium (₹350+)",
]


@restaurants_bp.route("/")
def list_restaurants():
    q = (request.args.get("q") or "").strip()
    category = (request.args.get("category") or "").strip()
    price_range = (request.args.get("price_range") or "").strip()
    source_filter = (request.args.get("source") or "").strip()

    query = Restaurant.query

    # Non-admins see non-rejected restaurants plus their own submissions
    if g.user is None:
        query = query.filter(Restaurant.verification_status != "Rejected")
    elif not g.user.is_admin:
        query = query.filter(
            or_(
                Restaurant.verification_status != "Rejected",
                Restaurant.submitted_by_id == g.user.id,
            )
        )

    if q:
        like_pat = f"%{q}%"
        query = query.filter(
            or_(
                Restaurant.name.ilike(like_pat),
                Restaurant.favourite_dishes.ilike(like_pat),
                Restaurant.location.ilike(like_pat),
                Restaurant.category.ilike(like_pat),
            )
        )
    if category:
        query = query.filter(Restaurant.category == category)
    if price_range:
        query = query.filter(Restaurant.price_range == price_range)
    if source_filter in ("community", "swiggy_sample"):
        query = query.filter(Restaurant.source_type == source_filter)

    all_matching = query.order_by(
        Restaurant.verification_status.asc(),  # Pending/Verified sorted neatly below
        Restaurant.is_popular.desc(),
        Restaurant.created_at.desc(),
    ).all()

    community_restaurants = [r for r in all_matching if r.source_type == "community"]
    sample_restaurants = [r for r in all_matching if r.source_type == "swiggy_sample"]

    mcp_status = SwiggyMCPService.get_status()
    mcp_results = []
    mcp_message = mcp_status["message"]
    if q and mcp_status["configured"]:
        mcp_resp = SwiggyMCPService.search_restaurants(q)
        mcp_results = mcp_resp.get("results", [])
        mcp_message = mcp_resp.get("message", mcp_message)

    return render_template(
        "restaurants/list.html",
        restaurants=all_matching,
        community_restaurants=community_restaurants,
        sample_restaurants=sample_restaurants,
        categories=CATEGORIES,
        price_ranges=PRICE_RANGES,
        q=q,
        selected_category=category,
        selected_price_range=price_range,
        selected_source=source_filter,
        mcp_status=mcp_status,
        mcp_results=mcp_results,
        mcp_message=mcp_message,
    )


@restaurants_bp.route("/new", methods=["GET", "POST"])
@login_required
def create_restaurant():
    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        location = (request.form.get("location") or "").strip()
        category = (request.form.get("category") or "").strip()
        price_range = (request.form.get("price_range") or "").strip()
        favourite_dishes = (request.form.get("favourite_dishes") or "").strip()
        description = (request.form.get("description") or "").strip()
        student_recommendation = (request.form.get("student_recommendation") or "").strip()

        # Optional starter dish so newly created restaurants are immediately orderable in groups
        starter_dish_name = (request.form.get("starter_dish_name") or "").strip()
        starter_dish_price_raw = (request.form.get("starter_dish_price") or "").strip()
        starter_dish_veg = request.form.get("starter_dish_veg") == "on"

        errors = []
        if len(name) < 2 or len(name) > 140:
            errors.append("Restaurant name must be between 2 and 140 characters.")
        if len(location) < 2 or len(location) > 180:
            errors.append("Location must be between 2 and 180 characters.")
        if category not in CATEGORIES:
            errors.append("Please select a valid food category.")
        if price_range not in PRICE_RANGES:
            errors.append("Please select a valid price range.")
        if len(favourite_dishes) < 2:
            errors.append("Please list at least one favourite dish.")
        if len(description) < 10:
            errors.append("Description should be at least 10 characters.")
        if len(student_recommendation) < 5:
            errors.append("Please add your student recommendation.")

        norm_key = Restaurant.make_normalized_key(name, location)
        if not errors and Restaurant.query.filter_by(normalized_key=norm_key).first() is not None:
            errors.append("This restaurant at the same location has already been submitted.")

        # Spam guard: prevent same user submitting identical restaurant name rapidly
        if not errors and Restaurant.query.filter(
            Restaurant.submitted_by_id == g.user.id,
            Restaurant.name.ilike(name),
        ).first() is not None:
            errors.append("You have already submitted a restaurant with this name.")

        starter_price = None
        if starter_dish_name:
            try:
                starter_price = Decimal(starter_dish_price_raw)
                if starter_price <= 0 or starter_price > Decimal("10000"):
                    errors.append("Starter dish price must be between ₹1 and ₹10,000.")
            except (InvalidOperation, ValueError):
                errors.append("Please enter a valid numeric price for the starter dish.")

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template(
                "restaurants/form.html",
                mode="create",
                categories=CATEGORIES,
                price_ranges=PRICE_RANGES,
                form_data=request.form,
                restaurant=None,
            ), 400

        restaurant = Restaurant(
            name=name,
            normalized_key=norm_key,
            location=location,
            category=category,
            price_range=price_range,
            favourite_dishes=favourite_dishes,
            description=description,
            student_recommendation=student_recommendation,
            verification_status="Pending",
            source_type="community",
            submitted_by_id=g.user.id,
        )
        db.session.add(restaurant)
        db.session.flush()

        if starter_dish_name and starter_price is not None:
            db.session.add(
                MenuItem(
                    restaurant_id=restaurant.id,
                    name=starter_dish_name,
                    description="Recommended student signature dish",
                    category=category,
                    price=starter_price.quantize(Decimal("0.01")),
                    is_veg=starter_dish_veg,
                    is_trending=True,
                )
            )
        else:
            # Create a menu item from the first favourite dish at a sensible default price so group orders work out-of-the-box
            first_dish = favourite_dishes.split(",")[0].strip()[:120]
            default_price = (
                Decimal("99.00")
                if "Budget" in price_range
                else Decimal("180.00")
                if "Moderate" in price_range
                else Decimal("360.00")
            )
            db.session.add(
                MenuItem(
                    restaurant_id=restaurant.id,
                    name=first_dish,
                    description="Community-recommended favourite dish",
                    category=category,
                    price=default_price,
                    is_veg=True,
                    is_trending=False,
                )
            )

        awarded, pts = award_points(
            g.user.id,
            "restaurant_added",
            restaurant.id,
            f"Submitted campus restaurant: {restaurant.name}",
        )
        db.session.commit()

        msg = f"'{restaurant.name}' submitted! Status is Pending admin verification."
        if awarded:
            msg += f" You earned +{pts} CampusCircle prototype points!"
        flash(msg, "success")
        return redirect(url_for("restaurants.detail", restaurant_id=restaurant.id))

    return render_template(
        "restaurants/form.html",
        mode="create",
        categories=CATEGORIES,
        price_ranges=PRICE_RANGES,
        form_data={},
        restaurant=None,
    )


@restaurants_bp.route("/<int:restaurant_id>")
def detail(restaurant_id: int):
    restaurant = Restaurant.query.get_or_404(restaurant_id)
    if restaurant.verification_status == "Rejected":
        if g.user is None or (not g.user.is_admin and g.user.id != restaurant.submitted_by_id):
            flash("This restaurant listing is not publicly available.", "warning")
            return redirect(url_for("restaurants.list_restaurants"))

    menu_items = restaurant.menu_items.filter_by(is_available=True).order_by(MenuItem.price.asc()).all()
    reviews = restaurant.reviews.order_by(RestaurantReview.created_at.desc()).all()
    user_review = None
    if g.user is not None:
        user_review = RestaurantReview.query.filter_by(
            restaurant_id=restaurant.id, user_id=g.user.id
        ).first()

    can_edit = g.user is not None and (
        g.user.is_admin or g.user.id == restaurant.submitted_by_id
    )

    return render_template(
        "restaurants/detail.html",
        restaurant=restaurant,
        menu_items=menu_items,
        reviews=reviews,
        user_review=user_review,
        can_edit=can_edit,
    )


@restaurants_bp.route("/<int:restaurant_id>/edit", methods=["GET", "POST"])
@login_required
def edit_restaurant(restaurant_id: int):
    restaurant = Restaurant.query.get_or_404(restaurant_id)
    if not g.user.is_admin and restaurant.submitted_by_id != g.user.id:
        flash("You can only edit restaurants that you submitted.", "danger")
        return redirect(url_for("restaurants.detail", restaurant_id=restaurant.id))

    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        location = (request.form.get("location") or "").strip()
        category = (request.form.get("category") or "").strip()
        price_range = (request.form.get("price_range") or "").strip()
        favourite_dishes = (request.form.get("favourite_dishes") or "").strip()
        description = (request.form.get("description") or "").strip()
        student_recommendation = (request.form.get("student_recommendation") or "").strip()

        errors = []
        if len(name) < 2 or len(name) > 140:
            errors.append("Restaurant name must be between 2 and 140 characters.")
        if len(location) < 2 or len(location) > 180:
            errors.append("Location must be between 2 and 180 characters.")
        if category not in CATEGORIES:
            errors.append("Please select a valid food category.")
        if price_range not in PRICE_RANGES:
            errors.append("Please select a valid price range.")
        if len(favourite_dishes) < 2:
            errors.append("Please list at least one favourite dish.")
        if len(description) < 10:
            errors.append("Description should be at least 10 characters.")
        if len(student_recommendation) < 5:
            errors.append("Please add your student recommendation.")

        norm_key = Restaurant.make_normalized_key(name, location)
        conflict = Restaurant.query.filter(
            Restaurant.normalized_key == norm_key,
            Restaurant.id != restaurant.id,
        ).first()
        if not errors and conflict is not None:
            errors.append("Another restaurant with this name and location already exists.")

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template(
                "restaurants/form.html",
                mode="edit",
                categories=CATEGORIES,
                price_ranges=PRICE_RANGES,
                form_data=request.form,
                restaurant=restaurant,
            ), 400

        restaurant.name = name
        restaurant.normalized_key = norm_key
        restaurant.location = location
        restaurant.category = category
        restaurant.price_range = price_range
        restaurant.favourite_dishes = favourite_dishes
        restaurant.description = description
        restaurant.student_recommendation = student_recommendation
        db.session.commit()

        flash("Restaurant details updated successfully.", "success")
        return redirect(url_for("restaurants.detail", restaurant_id=restaurant.id))

    return render_template(
        "restaurants/form.html",
        mode="edit",
        categories=CATEGORIES,
        price_ranges=PRICE_RANGES,
        form_data={
            "name": restaurant.name,
            "location": restaurant.location,
            "category": restaurant.category,
            "price_range": restaurant.price_range,
            "favourite_dishes": restaurant.favourite_dishes,
            "description": restaurant.description,
            "student_recommendation": restaurant.student_recommendation,
        },
        restaurant=restaurant,
    )


@restaurants_bp.route("/<int:restaurant_id>/menu/add", methods=["POST"])
@login_required
def add_menu_item(restaurant_id: int):
    restaurant = Restaurant.query.get_or_404(restaurant_id)
    if not g.user.is_admin and restaurant.submitted_by_id != g.user.id:
        flash("Only the restaurant submitter or an admin can add menu items.", "danger")
        return redirect(url_for("restaurants.detail", restaurant_id=restaurant.id))

    name = (request.form.get("name") or "").strip()
    description = (request.form.get("description") or "").strip()
    category = (request.form.get("category") or "Main").strip()
    price_raw = (request.form.get("price") or "").strip()
    is_veg = request.form.get("is_veg") == "on"

    if len(name) < 2 or len(name) > 140:
        flash("Dish name must be between 2 and 140 characters.", "danger")
        return redirect(url_for("restaurants.detail", restaurant_id=restaurant.id))

    try:
        price = Decimal(price_raw).quantize(Decimal("0.01"))
        if price <= 0 or price > Decimal("10000"):
            raise ValueError()
    except (InvalidOperation, ValueError):
        flash("Dish price must be greater than ₹0 and at most ₹10,000.", "danger")
        return redirect(url_for("restaurants.detail", restaurant_id=restaurant.id))

    db.session.add(
        MenuItem(
            restaurant_id=restaurant.id,
            name=name,
            description=description,
            category=category,
            price=price,
            is_veg=is_veg,
        )
    )
    db.session.commit()
    flash(f"Added '{name}' (₹{price}) to {restaurant.name}'s menu.", "success")
    return redirect(url_for("restaurants.detail", restaurant_id=restaurant.id))


@restaurants_bp.route("/<int:restaurant_id>/review", methods=["POST"])
@login_required
def submit_review(restaurant_id: int):
    restaurant = Restaurant.query.get_or_404(restaurant_id)
    if restaurant.verification_status == "Rejected":
        flash("Cannot review a rejected restaurant listing.", "danger")
        return redirect(url_for("restaurants.list_restaurants"))

    rating_raw = request.form.get("rating") or ""
    comment = (request.form.get("comment") or "").strip()

    try:
        rating = int(rating_raw)
        if rating < 1 or rating > 5:
            raise ValueError()
    except ValueError:
        flash("Please select a valid star rating between 1 and 5.", "danger")
        return redirect(url_for("restaurants.detail", restaurant_id=restaurant.id))

    if len(comment) < 5 or len(comment) > 1000:
        flash("Review comment must be between 5 and 1000 characters.", "danger")
        return redirect(url_for("restaurants.detail", restaurant_id=restaurant.id))

    existing = RestaurantReview.query.filter_by(
        restaurant_id=restaurant.id, user_id=g.user.id
    ).first()
    if existing is not None:
        flash("You have already reviewed this restaurant.", "warning")
        return redirect(url_for("restaurants.detail", restaurant_id=restaurant.id))

    review = RestaurantReview(
        restaurant_id=restaurant.id,
        user_id=g.user.id,
        rating=rating,
        comment=comment,
        is_verified_review=(restaurant.verification_status == "Verified"),
    )
    db.session.add(review)
    awarded, pts = award_points(
        g.user.id,
        "verified_review",
        restaurant.id,
        f"Reviewed {restaurant.name}",
    )
    db.session.commit()

    msg = "Thank you! Your review has been posted."
    if awarded:
        msg += f" Earned +{pts} prototype points!"
    flash(msg, "success")
    return redirect(url_for("restaurants.detail", restaurant_id=restaurant.id))
