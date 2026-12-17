"""Role-protected Admin Dashboard for restaurant verification and user management."""

from decimal import Decimal
from flask import Blueprint, flash, g, redirect, render_template, request, url_for
from sqlalchemy import func
from models import Group, Order, Restaurant, User, db
from routes import admin_required
from services.rewards_service import award_points

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.route("/")
@admin_required
def dashboard():
    total_students = User.query.filter_by(role="student").count()
    total_restaurants = Restaurant.query.count()
    pending_count = Restaurant.query.filter_by(verification_status="Pending").count()
    total_groups = Group.query.count()
    completed_orders = Order.query.count()
    total_tx_value = db.session.query(
        func.coalesce(func.sum(Order.grand_total), 0)
    ).scalar() or Decimal("0.00")

    pending_restaurants = (
        Restaurant.query.filter_by(verification_status="Pending")
        .order_by(Restaurant.created_at.asc())
        .all()
    )
    all_restaurants = Restaurant.query.order_by(Restaurant.created_at.desc()).all()
    users = User.query.order_by(User.created_at.desc()).all()

    return render_template(
        "admin/dashboard.html",
        stats={
            "total_students": total_students,
            "total_restaurants": total_restaurants,
            "pending_count": pending_count,
            "total_groups": total_groups,
            "completed_orders": completed_orders,
            "total_tx_value": Decimal(total_tx_value).quantize(Decimal("0.01")),
        },
        pending_restaurants=pending_restaurants,
        all_restaurants=all_restaurants,
        users=users,
    )


@admin_bp.route("/restaurants/<int:restaurant_id>/verify", methods=["POST"])
@admin_required
def update_restaurant_status(restaurant_id: int):
    restaurant = Restaurant.query.get_or_404(restaurant_id)
    new_status = (request.form.get("status") or "").strip()
    if new_status not in ("Verified", "Rejected", "Pending"):
        flash("Invalid verification status.", "danger")
        return redirect(url_for("admin.dashboard"))

    restaurant.verification_status = new_status
    if new_status == "Verified":
        awarded, pts = award_points(
            restaurant.submitted_by_id,
            "restaurant_verified",
            restaurant.id,
            f"Restaurant verified by admin: {restaurant.name}",
        )
        msg = f"'{restaurant.name}' marked as Verified."
        if awarded:
            msg += f" Submitter awarded +{pts} prototype points."
        flash(msg, "success")
    elif new_status == "Rejected":
        flash(f"'{restaurant.name}' marked as Rejected.", "warning")
    else:
        flash(f"'{restaurant.name}' moved back to Pending.", "info")

    db.session.commit()
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/users/<int:user_id>/toggle", methods=["POST"])
@admin_required
def toggle_user_status(user_id: int):
    user = User.query.get_or_404(user_id)
    if user.id == g.user.id:
        flash("You cannot deactivate your own admin account.", "danger")
        return redirect(url_for("admin.dashboard"))

    user.is_active = not user.is_active
    db.session.commit()
    state = "activated" if user.is_active else "deactivated"
    flash(f"User {user.name} ({user.email}) has been {state}.", "info")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/users/<int:user_id>/role", methods=["POST"])
@admin_required
def toggle_user_role(user_id: int):
    user = User.query.get_or_404(user_id)
    if user.id == g.user.id:
        flash("You cannot change your own role.", "danger")
        return redirect(url_for("admin.dashboard"))

    user.role = "admin" if user.role == "student" else "student"
    db.session.commit()
    flash(f"Updated role for {user.name} to '{user.role}'.", "success")
    return redirect(url_for("admin.dashboard"))
