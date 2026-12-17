"""Campus Rewards dashboard and redemption routes (Prototype Points Only)."""

import secrets
from flask import Blueprint, flash, g, redirect, render_template, request, url_for
from models import RewardTransaction, db
from routes import login_required
from services.rewards_service import (
    POINT_VALUES,
    REWARD_CATALOG,
    get_or_create_reward_account,
    redeem_reward,
)

rewards_bp = Blueprint("rewards", __name__, url_prefix="/rewards")


@rewards_bp.route("/")
@login_required
def index():
    account = get_or_create_reward_account(g.user.id)
    db.session.commit()
    transactions = (
        RewardTransaction.query.filter_by(user_id=g.user.id)
        .order_by(RewardTransaction.created_at.desc())
        .all()
    )
    claim_nonce = secrets.token_hex(6)
    return render_template(
        "rewards/index.html",
        account=account,
        transactions=transactions,
        catalog=REWARD_CATALOG,
        point_values=POINT_VALUES,
        claim_nonce=claim_nonce,
    )


@rewards_bp.route("/redeem", methods=["POST"])
@login_required
def redeem():
    reward_code = (request.form.get("reward_code") or "").strip()
    claim_nonce = (request.form.get("claim_nonce") or secrets.token_hex(6)).strip()
    ok, message = redeem_reward(g.user.id, reward_code, claim_nonce)
    db.session.commit()
    flash(message, "success" if ok else "danger")
    return redirect(url_for("rewards.index"))
