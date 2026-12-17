"""Home dashboard and overview routes."""

from flask import Blueprint, g, render_template
from models import GroupMember, MenuItem, Order, Restaurant
from services.rewards_service import get_or_create_reward_account
from services.swiggy_mcp import SwiggyMCPService

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def dashboard():
    popular_restaurants = (
        Restaurant.query.filter(
            Restaurant.verification_status == "Verified",
            Restaurant.is_popular.is_(True),
        )
        .order_by(Restaurant.created_at.desc())
        .limit(4)
        .all()
    )

    recommended_restaurants = (
        Restaurant.query.filter(
            Restaurant.verification_status == "Verified",
            Restaurant.source_type == "community",
        )
        .order_by(Restaurant.created_at.desc())
        .limit(4)
        .all()
    )

    trending_items = (
        MenuItem.query.join(Restaurant)
        .filter(
            MenuItem.is_trending.is_(True),
            MenuItem.is_available.is_(True),
            Restaurant.verification_status != "Rejected",
        )
        .limit(6)
        .all()
    )

    reward_points = 0
    recent_orders = []
    active_groups_count = 0

    if g.user is not None:
        reward_acc = get_or_create_reward_account(g.user.id)
        reward_points = reward_acc.points_balance
        active_groups_count = (
            GroupMember.query.filter_by(user_id=g.user.id).count()
        )
        recent_orders = (
            Order.query.join(GroupMember, Order.group_id == GroupMember.group_id)
            .filter(GroupMember.user_id == g.user.id)
            .order_by(Order.confirmed_at.desc())
            .limit(3)
            .all()
        )

    mcp_status = SwiggyMCPService.get_status()

    return render_template(
        "dashboard.html",
        popular_restaurants=popular_restaurants,
        recommended_restaurants=recommended_restaurants,
        trending_items=trending_items,
        reward_points=reward_points,
        recent_orders=recent_orders,
        active_groups_count=active_groups_count,
        mcp_status=mcp_status,
    )
