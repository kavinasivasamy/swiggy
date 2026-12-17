"""Smart proportional bill-splitting service with exact paisa reconciliation."""

from decimal import Decimal, ROUND_HALF_UP
from typing import Any


def _to_paise(amount: Decimal) -> int:
    return int((amount * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _from_paise(paise: int) -> Decimal:
    return (Decimal(paise) / Decimal("100")).quantize(Decimal("0.01"))


def _apportion_proportional(total_paise: int, weights: dict[int, int]) -> dict[int, int]:
    """
    Distribute total_paise proportionally by integer weights using Hamilton's
    largest-remainder method so sum(shares.values()) == total_paise exactly.
    """
    shares = {uid: 0 for uid in weights}
    active = {uid: w for uid, w in weights.items() if w > 0}
    total_weight = sum(active.values())

    if total_paise <= 0 or total_weight <= 0:
        return shares

    remainders: list[tuple[int, int, int]] = []
    allocated = 0
    for uid, w in active.items():
        numerator = total_paise * w
        base = numerator // total_weight
        rem = numerator % total_weight
        shares[uid] = base
        allocated += base
        remainders.append((rem, w, -uid))

    leftover = total_paise - allocated
    # Deterministic tie-breaking: highest remainder, then highest food weight, then lowest user_id
    remainders.sort(reverse=True)
    for idx in range(leftover):
        _, _, neg_uid = remainders[idx]
        shares[-neg_uid] += 1

    return shares


def calculate_group_bill(group) -> dict[str, Any]:
    """
    Compute transparent individual and group bill breakdown for a Group model.

    Returns a dictionary containing:
    - member_bills: list of dicts per member (sorted by leader first, then name)
    - total_food_subtotal: Decimal
    - total_tax: Decimal
    - total_delivery_fee: Decimal
    - grand_total: Decimal
    - tax_rate: Decimal
    """
    members = list(group.members.all())
    cart_items = list(group.cart_items.all())

    items_by_user: dict[int, list] = {m.user_id: [] for m in members}
    subtotals_paise: dict[int, int] = {m.user_id: 0 for m in members}

    for item in cart_items:
        if item.user_id not in items_by_user:
            items_by_user[item.user_id] = []
            subtotals_paise[item.user_id] = 0
        items_by_user[item.user_id].append(item)
        subtotals_paise[item.user_id] += _to_paise(item.line_total)

    total_food_paise = sum(subtotals_paise.values())
    tax_rate = Decimal(group.tax_rate).quantize(Decimal("0.01"))
    configured_delivery = Decimal(group.delivery_fee).quantize(Decimal("0.01"))

    if total_food_paise > 0:
        total_food_dec = _from_paise(total_food_paise)
        total_tax_dec = (
            total_food_dec * (tax_rate / Decimal("100"))
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        total_tax_paise = _to_paise(total_tax_dec)
        total_delivery_paise = _to_paise(configured_delivery)
    else:
        total_tax_paise = 0
        total_delivery_paise = 0

    tax_shares_paise = _apportion_proportional(total_tax_paise, subtotals_paise)
    delivery_shares_paise = _apportion_proportional(total_delivery_paise, subtotals_paise)

    # Sort members: leader first, then alphabetical
    sorted_members = sorted(
        members,
        key=lambda m: (0 if m.user_id == group.leader_id else 1, m.user.name.lower()),
    )

    payments_by_user = {p.user_id: p for p in group.payments.all()}
    member_bills = []

    for member in sorted_members:
        uid = member.user_id
        food_p = subtotals_paise.get(uid, 0)
        tax_p = tax_shares_paise.get(uid, 0)
        del_p = delivery_shares_paise.get(uid, 0)
        total_p = food_p + tax_p + del_p

        food_dec = _from_paise(food_p)
        tax_dec = _from_paise(tax_p)
        del_dec = _from_paise(del_p)
        total_dec = _from_paise(total_p)

        payment = payments_by_user.get(uid)
        if food_p == 0:
            # Member hasn't ordered any food items yet
            pay_status = payment.status if payment else "No Items"
        else:
            pay_status = payment.status if payment else "Pending"

        member_bills.append(
            {
                "user_id": uid,
                "user": member.user,
                "is_leader": uid == group.leader_id,
                "items": items_by_user.get(uid, []),
                "food_subtotal": food_dec,
                "tax_share": tax_dec,
                "delivery_share": del_dec,
                "final_amount": total_dec,
                "share_percent": round((food_p / total_food_paise) * 100, 1)
                if total_food_paise > 0
                else 0.0,
                "payment": payment,
                "payment_status": pay_status,
            }
        )

    total_food = _from_paise(total_food_paise)
    total_tax = _from_paise(total_tax_paise)
    total_delivery = _from_paise(total_delivery_paise)
    grand_total = _from_paise(total_food_paise + total_tax_paise + total_delivery_paise)

    return {
        "member_bills": member_bills,
        "total_food_subtotal": total_food,
        "total_tax": total_tax,
        "total_delivery_fee": total_delivery,
        "grand_total": grand_total,
        "tax_rate": tax_rate,
        "configured_delivery_fee": configured_delivery,
    }
