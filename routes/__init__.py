"""Blueprint registration and authentication helpers."""

from functools import wraps
from flask import flash, g, redirect, session, url_for
from models import User


def load_logged_in_user() -> None:
    """Populate g.user from session on every request."""
    user_id = session.get("user_id")
    if user_id is None:
        g.user = None
    else:
        user = User.query.get(user_id)
        if user is None or not user.is_active:
            session.clear()
            g.user = None
        else:
            g.user = user


def login_required(view):
    @wraps(view)
    def wrapped_view(**kwargs):
        if g.user is None:
            flash("Please log in with your student account to continue.", "warning")
            return redirect(url_for("auth.login"))
        return view(**kwargs)

    return wrapped_view


def admin_required(view):
    @wraps(view)
    def wrapped_view(**kwargs):
        if g.user is None:
            flash("Please log in to access this page.", "warning")
            return redirect(url_for("auth.login"))
        if not g.user.is_admin:
            flash("Access denied: Administrator privileges required.", "danger")
            return redirect(url_for("main.dashboard"))
        return view(**kwargs)

    return wrapped_view
