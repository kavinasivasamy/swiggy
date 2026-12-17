"""Authentication and student profile routes."""

import re
from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from models import GroupMember, Order, Restaurant, RestaurantReview, User, db
from routes import login_required
from services.rewards_service import get_or_create_reward_account

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if g.user is not None:
        return redirect(url_for("main.dashboard"))

    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        email = (request.form.get("email") or "").strip().lower()
        college_name = (request.form.get("college_name") or "").strip()
        password = request.form.get("password") or ""
        confirm_password = request.form.get("confirm_password") or ""

        errors = []
        if len(name) < 2 or len(name) > 100:
            errors.append("Please enter your full name (2-100 characters).")
        if not EMAIL_RE.match(email):
            errors.append("Please enter a valid college email address.")
        if len(college_name) < 2 or len(college_name) > 150:
            errors.append("Please enter your college or campus name.")
        if len(password) < 6:
            errors.append("Password must be at least 6 characters long.")
        if password != confirm_password:
            errors.append("Passwords do not match.")

        if not errors and User.query.filter_by(email=email).first() is not None:
            errors.append("An account with this email address already exists.")

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template(
                "auth/register.html",
                form_data={"name": name, "email": email, "college_name": college_name},
            ), 400

        user = User(
            name=name,
            email=email,
            college_name=college_name,
            role="student",
        )
        user.set_password(password)
        db.session.add(user)
        db.session.flush()
        get_or_create_reward_account(user.id)
        db.session.commit()

        session.clear()
        session["user_id"] = user.id
        flash(f"Welcome to CampusCircle, {user.name}! Your student account is ready.", "success")
        return redirect(url_for("main.dashboard"))

    return render_template("auth/register.html", form_data={})


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user is not None:
        return redirect(url_for("main.dashboard"))

    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""

        if not email or not password:
            flash("Please enter both email and password.", "danger")
            return render_template("auth/login.html", email=email), 400

        user = User.query.filter_by(email=email).first()
        if user is None or not user.check_password(password):
            flash("Invalid email or password.", "danger")
            return render_template("auth/login.html", email=email), 401

        if not user.is_active:
            flash("This account has been deactivated by an administrator.", "danger")
            return render_template("auth/login.html", email=email), 403

        session.clear()
        session["user_id"] = user.id
        flash(f"Welcome back, {user.name}!", "success")
        return redirect(url_for("main.dashboard"))

    return render_template("auth/login.html", email="")


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out securely.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        college_name = (request.form.get("college_name") or "").strip()
        if len(name) < 2 or len(college_name) < 2:
            flash("Name and college name must each be at least 2 characters.", "danger")
        else:
            g.user.name = name
            g.user.college_name = college_name
            db.session.commit()
            flash("Profile updated successfully.", "success")
        return redirect(url_for("auth.profile"))

    reward_account = get_or_create_reward_account(g.user.id)
    db.session.commit()

    submitted_count = Restaurant.query.filter_by(submitted_by_id=g.user.id).count()
    review_count = RestaurantReview.query.filter_by(user_id=g.user.id).count()
    groups_joined = GroupMember.query.filter_by(user_id=g.user.id).count()
    my_groups = (
        GroupMember.query.filter_by(user_id=g.user.id)
        .order_by(GroupMember.joined_at.desc())
        .limit(5)
        .all()
    )
    my_orders_count = (
        Order.query.join(GroupMember, Order.group_id == GroupMember.group_id)
        .filter(GroupMember.user_id == g.user.id)
        .count()
    )

    return render_template(
        "auth/profile.html",
        reward_account=reward_account,
        submitted_count=submitted_count,
        review_count=review_count,
        groups_joined=groups_joined,
        my_orders_count=my_orders_count,
        my_groups=my_groups,
    )
