"""CampusCircle prototype rewards service (not real Swiggy DineCash)."""

from sqlalchemy.exc import IntegrityError
from models import Reward, RewardTransaction, db

POINT_VALUES = {
    "restaurant_added": 20,
    "restaurant_verified": 30,
    "verified_review": 15,
    "poll_vote": 10,
    "group_order_completed": 30,
}

REWARD_CATALOG = [
    {
        "code": "chai_samosa_voucher",
        "title": "Campus Chai & Samosa Voucher (Prototype)",
        "description": "Redeemable in prototype demos for an evening snack perk.",
        "cost": 50,
    },
    {
        "code": "zero_delivery_pass",
        "title": "Group Free-Delivery Pass (Prototype)",
        "description": "Simulated prototype perk symbolizing waived delivery on one group order.",
        "cost": 100,
    },
    {
        "code": "campus_foodie_badge",
        "title": "Campus Foodie Champion Pack (Prototype)",
        "description": "Prototype ₹50 simulated group discount badge for campus foodies.",
        "cost": 150,
    },
]


def get_or_create_reward_account(user_id: int) -> Reward:
    account = Reward.query.filter_by(user_id=user_id).first()
    if account is None:
        account = Reward(user_id=user_id, points_balance=0, total_earned=0)
        db.session.add(account)
        db.session.flush()
    return account


def award_points(
    user_id: int, action_type: str, target_id: int | str, description: str
) -> tuple[bool, int]:
    """
    Award prototype reward points idempotently using (user_id, reference_key).
    Returns (awarded_now, points_awarded).
    """
    points = POINT_VALUES.get(action_type, 0)
    if points <= 0:
        return False, 0

    reference_key = f"{action_type}:{target_id}"
    existing = RewardTransaction.query.filter_by(
        user_id=user_id, reference_key=reference_key
    ).first()
    if existing:
        return False, 0

    account = get_or_create_reward_account(user_id)
    tx = RewardTransaction(
        user_id=user_id,
        points=points,
        action_type=action_type,
        reference_key=reference_key,
        description=description,
    )
    try:
        with db.session.begin_nested():
            db.session.add(tx)
            account.points_balance += points
            account.total_earned += points
        return True, points
    except IntegrityError:
        return False, 0


def redeem_reward(user_id: int, reward_code: str, claim_nonce: str) -> tuple[bool, str]:
    """Redeem a prototype reward from the catalog if user has sufficient points."""
    item = next((r for r in REWARD_CATALOG if r["code"] == reward_code), None)
    if item is None:
        return False, "Selected reward was not found."

    account = get_or_create_reward_account(user_id)
    if account.points_balance < item["cost"]:
        return False, f"Insufficient points. You need {item['cost']} pts to claim this reward."

    reference_key = f"redeem:{reward_code}:{claim_nonce}"
    existing = RewardTransaction.query.filter_by(
        user_id=user_id, reference_key=reference_key
    ).first()
    if existing:
        return False, "Duplicate redemption request detected."

    account.points_balance -= item["cost"]
    tx = RewardTransaction(
        user_id=user_id,
        points=-item["cost"],
        action_type="reward_redeemed",
        reference_key=reference_key,
        description=f"Redeemed: {item['title']}",
    )
    db.session.add(tx)
    return True, f"Successfully claimed {item['title']} (Prototype Points)!"
