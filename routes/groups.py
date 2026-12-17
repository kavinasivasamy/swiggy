"""Smart Group Ordering, proportional bill splitting, simulated payments, and confirmation routes."""

import json
import secrets
import string
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from flask import Blueprint, flash, g, redirect, render_template, request, url_for
from models import (
    CartItem,
    Group,
    GroupMember,
    MenuItem,
    Order,
    Payment,
    Restaurant,
    db,
    utc_now_naive,
)
from routes import login_required
from services.billing import calculate_group_bill
from services.rewards_service import award_points
from services.swiggy_mcp import SwiggyMCPService

groups_bp = Blueprint("groups", __name__, url_prefix="/groups")


def _generate_invite_code() -> str:
    alphabet = string.ascii_uppercase + string.digits
    for _ in range(20):
        code = "CC-" + "".join(secrets.choice(alphabet) for _ in range(6))
        if Group.query.filter_by(invite_code=code).first() is None:
            return code
    return "CC-" + secrets.token_hex(4).upper()


def _is_group_member(group_id: int, user_id: int) -> bool:
    return GroupMember.query.filter_by(group_id=group_id, user_id=user_id).first() is not None


def _sync_pending_payment_amounts(group: Group, bill: dict) -> None:
    """Keep Pending/Failed payment records aligned with current split amounts."""
    for mb in bill["member_bills"]:
        uid = mb["user_id"]
        payment = Payment.query.filter_by(group_id=group.id, user_id=uid).first()
        if mb["food_subtotal"] <= Decimal("0.00"):
            if payment is not None and payment.status != "Paid":
                db.session.delete(payment)
            continue

        if payment is None:
            payment = Payment(
                group_id=group.id,
                user_id=uid,
                food_subtotal=mb["food_subtotal"],
                tax_share=mb["tax_share"],
                delivery_share=mb["delivery_share"],
                amount=mb["final_amount"],
                status="Pending",
            )
            db.session.add(payment)
        elif payment.status != "Paid":
            payment.food_subtotal = mb["food_subtotal"]
            payment.tax_share = mb["tax_share"]
            payment.delivery_share = mb["delivery_share"]
            payment.amount = mb["final_amount"]


def _payment_summary(bill: dict) -> dict:
    paying_members = [m for m in bill["member_bills"] if m["final_amount"] > Decimal("0.00")]
    paid_members = [m for m in paying_members if m["payment_status"] == "Paid"]
    paid_amount = sum((m["final_amount"] for m in paid_members), Decimal("0.00"))
    remaining_amount = (bill["grand_total"] - paid_amount).quantize(Decimal("0.01"))
    if remaining_amount < Decimal("0.00"):
        remaining_amount = Decimal("0.00")

    all_paid = len(paying_members) > 0 and len(paid_members) == len(paying_members)
    any_paid = len(paid_members) > 0
    progress_pct = (
        int(round((len(paid_members) / len(paying_members)) * 100))
        if paying_members
        else 0
    )
    return {
        "paying_count": len(paying_members),
        "paid_count": len(paid_members),
        "paid_amount": paid_amount,
        "remaining_amount": remaining_amount,
        "all_paid": all_paid,
        "any_paid": any_paid,
        "progress_pct": progress_pct,
    }


@groups_bp.route("/")
@login_required
def list_groups():
    memberships = (
        GroupMember.query.filter_by(user_id=g.user.id)
        .order_by(GroupMember.joined_at.desc())
        .all()
    )
    groups = [m.group for m in memberships]
    return render_template("groups/list.html", groups=groups)


@groups_bp.route("/orders")
@login_required
def my_orders():
    orders = (
        Order.query.join(GroupMember, Order.group_id == GroupMember.group_id)
        .filter(GroupMember.user_id == g.user.id)
        .order_by(Order.confirmed_at.desc())
        .all()
    )
    return render_template("groups/orders.html", orders=orders)


@groups_bp.route("/create", methods=["GET", "POST"])
@login_required
def create_group():
    restaurants = (
        Restaurant.query.filter(Restaurant.verification_status != "Rejected")
        .order_by(Restaurant.verification_status.desc(), Restaurant.name.asc())
        .all()
    )
    preselected_restaurant_id = request.args.get("restaurant_id", type=int)

    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        restaurant_id = request.form.get("restaurant_id", type=int)
        deadline_raw = (request.form.get("deadline") or "").strip()
        delivery_fee_raw = (request.form.get("delivery_fee") or "40").strip()
        tax_rate_raw = (request.form.get("tax_rate") or "5").strip()

        errors = []
        if len(name) < 2 or len(name) > 140:
            errors.append("Group name must be between 2 and 140 characters.")

        restaurant = Restaurant.query.get(restaurant_id) if restaurant_id else None
        if restaurant is None or restaurant.verification_status == "Rejected":
            errors.append("Please select a valid campus restaurant.")

        try:
            deadline = datetime.strptime(deadline_raw, "%Y-%m-%dT%H:%M")
            if deadline <= utc_now_naive() - timedelta(minutes=5):
                errors.append("Order deadline must be in the future.")
        except ValueError:
            errors.append("Please choose a valid ordering deadline.")
            deadline = None

        try:
            delivery_fee = Decimal(delivery_fee_raw).quantize(Decimal("0.01"))
            tax_rate = Decimal(tax_rate_raw).quantize(Decimal("0.01"))
            if delivery_fee < 0 or delivery_fee > Decimal("500"):
                errors.append("Delivery fee must be between ₹0 and ₹500.")
            if tax_rate < 0 or tax_rate > Decimal("30"):
                errors.append("Tax rate must be between 0% and 30%.")
        except (InvalidOperation, ValueError):
            errors.append("Tax rate and delivery fee must be valid non-negative numbers.")
            delivery_fee = Decimal("40.00")
            tax_rate = Decimal("5.00")

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template(
                "groups/create.html",
                restaurants=restaurants,
                preselected_restaurant_id=restaurant_id or preselected_restaurant_id,
                default_deadline=(datetime.now() + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M"),
                form_data=request.form,
            ), 400

        group = Group(
            name=name,
            invite_code=_generate_invite_code(),
            restaurant_id=restaurant.id,
            leader_id=g.user.id,
            deadline=deadline,
            status="open",
            tax_rate=tax_rate,
            delivery_fee=delivery_fee,
        )
        db.session.add(group)
        db.session.flush()
        db.session.add(GroupMember(group_id=group.id, user_id=g.user.id))
        db.session.commit()

        flash(
            f"Group order '{group.name}' created! Share invite code {group.invite_code} with friends.",
            "success",
        )
        return redirect(url_for("groups.detail", group_id=group.id))

    default_deadline = (datetime.now() + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M")
    return render_template(
        "groups/create.html",
        restaurants=restaurants,
        preselected_restaurant_id=preselected_restaurant_id,
        default_deadline=default_deadline,
        form_data={},
    )


@groups_bp.route("/join", methods=["POST"])
@login_required
def join_group():
    code = (request.form.get("invite_code") or "").strip().upper()
    if not code:
        flash("Please enter a group invitation code.", "danger")
        return redirect(url_for("groups.list_groups"))

    group = Group.query.filter_by(invite_code=code).first()
    if group is None:
        flash(f"No group order found with invitation code '{code}'.", "danger")
        return redirect(url_for("groups.list_groups"))

    if group.status != "open":
        flash("This group order is no longer accepting new members.", "warning")
        return redirect(url_for("groups.list_groups"))

    existing = GroupMember.query.filter_by(group_id=group.id, user_id=g.user.id).first()
    if existing is None:
        db.session.add(GroupMember(group_id=group.id, user_id=g.user.id))
        db.session.commit()
        flash(f"You joined '{group.name}'! Pick your dishes below.", "success")
    else:
        flash(f"You are already a member of '{group.name}'.", "info")

    return redirect(url_for("groups.detail", group_id=group.id))


@groups_bp.route("/<int:group_id>")
@login_required
def detail(group_id: int):
    group = Group.query.get_or_404(group_id)
    if not _is_group_member(group.id, g.user.id) and not g.user.is_admin:
        flash("You must join this group using its invite code to view it.", "warning")
        return redirect(url_for("groups.list_groups"))

    menu_items = (
        group.restaurant.menu_items.filter_by(is_available=True)
        .order_by(MenuItem.category.asc(), MenuItem.price.asc())
        .all()
    )
    bill = calculate_group_bill(group)
    _sync_pending_payment_amounts(group, bill)
    db.session.commit()

    # Recompute bill after ensuring payment rows exist so objects are attached
    bill = calculate_group_bill(group)
    pay_summary = _payment_summary(bill)
    my_bill = next((m for m in bill["member_bills"] if m["user_id"] == g.user.id), None)
    mcp_status = SwiggyMCPService.get_status()

    return render_template(
        "groups/detail.html",
        group=group,
        menu_items=menu_items,
        bill=bill,
        pay_summary=pay_summary,
        my_bill=my_bill,
        is_leader=(g.user.id == group.leader_id),
        mcp_status=mcp_status,
    )


@groups_bp.route("/<int:group_id>/cart/add", methods=["POST"])
@login_required
def add_to_cart(group_id: int):
    group = Group.query.get_or_404(group_id)
    if not _is_group_member(group.id, g.user.id):
        return render_template("errors/error.html", code=403, title="Access Denied", message="Unauthorized: Join this group first before adding items."), 403

    if group.status != "open":
        flash("This group order is already finalized and cannot be modified.", "danger")
        return redirect(url_for("groups.detail", group_id=group.id))

    # Concurrency/fairness guard: prevent changing carts after someone has paid
    if Payment.query.filter_by(group_id=group.id, status="Paid").first() is not None:
        flash(
            "Carts are locked because at least one member has already completed payment. "
            "The group leader can reset payments to unlock carts.",
            "warning",
        )
        return redirect(url_for("groups.detail", group_id=group.id))

    menu_item_id = request.form.get("menu_item_id", type=int)
    qty_raw = request.form.get("quantity", "1")
    note = (request.form.get("special_note") or "").strip()[:200]

    try:
        quantity = int(qty_raw)
        if quantity < 1 or quantity > 25:
            raise ValueError()
    except ValueError:
        flash("Quantity must be an integer between 1 and 25.", "danger")
        return redirect(url_for("groups.detail", group_id=group.id))

    menu_item = MenuItem.query.filter_by(
        id=menu_item_id, restaurant_id=group.restaurant_id, is_available=True
    ).first()
    if menu_item is None or Decimal(menu_item.price) <= 0:
        flash("Invalid menu item selected for this restaurant.", "danger")
        return redirect(url_for("groups.detail", group_id=group.id))

    cart_item = CartItem.query.filter_by(
        group_id=group.id, user_id=g.user.id, menu_item_id=menu_item.id
    ).first()
    if cart_item is None:
        cart_item = CartItem(
            group_id=group.id,
            user_id=g.user.id,
            menu_item_id=menu_item.id,
            quantity=quantity,
            unit_price=menu_item.price,
            special_note=note,
        )
        db.session.add(cart_item)
    else:
        cart_item.quantity = min(cart_item.quantity + quantity, 50)
        cart_item.unit_price = menu_item.price
        if note:
            cart_item.special_note = note

    db.session.flush()
    bill = calculate_group_bill(group)
    _sync_pending_payment_amounts(group, bill)
    db.session.commit()

    flash(f"Added {quantity}x {menu_item.name} to your cart.", "success")
    return redirect(url_for("groups.detail", group_id=group.id))


@groups_bp.route("/<int:group_id>/cart/<int:item_id>/update", methods=["POST"])
@login_required
def update_cart_item(group_id: int, item_id: int):
    group = Group.query.get_or_404(group_id)
    cart_item = CartItem.query.filter_by(id=item_id, group_id=group.id).first_or_404()

    # Strict ownership check: members may ONLY modify their own cart
    if cart_item.user_id != g.user.id:
        return render_template("errors/error.html", code=403, title="Access Denied", message="Unauthorized: You can only modify your own cart items."), 403

    if group.status != "open":
        flash("This group order is already finalized.", "danger")
        return redirect(url_for("groups.detail", group_id=group.id))

    if Payment.query.filter_by(group_id=group.id, status="Paid").first() is not None:
        flash("Carts are locked once payments have started.", "warning")
        return redirect(url_for("groups.detail", group_id=group.id))

    action = (request.form.get("action") or "").strip()
    if action == "remove":
        db.session.delete(cart_item)
        flash("Item removed from your cart.", "info")
    else:
        try:
            new_qty = int(request.form.get("quantity", "1"))
            if new_qty == 0:
                db.session.delete(cart_item)
                flash("Item removed from your cart.", "info")
            elif 1 <= new_qty <= 50:
                cart_item.quantity = new_qty
                flash("Cart quantity updated.", "success")
            else:
                raise ValueError()
        except ValueError:
            flash("Quantity must be between 0 and 50.", "danger")
            return redirect(url_for("groups.detail", group_id=group.id))

    db.session.flush()
    bill = calculate_group_bill(group)
    _sync_pending_payment_amounts(group, bill)
    db.session.commit()
    return redirect(url_for("groups.detail", group_id=group.id))


@groups_bp.route("/<int:group_id>/pay", methods=["POST"])
@login_required
def simulate_payment(group_id: int):
    group = Group.query.get_or_404(group_id)
    if not _is_group_member(group.id, g.user.id):
        return render_template("errors/error.html", code=403, title="Access Denied", message="Unauthorized: You are not a member of this group."), 403

    if group.status != "open":
        flash("This group order is already closed.", "warning")
        return redirect(url_for("groups.detail", group_id=group.id))

    # Reject any attempt to specify another user_id
    target_user_id = request.form.get("target_user_id", type=int)
    if target_user_id is not None and target_user_id != g.user.id:
        return render_template("errors/error.html", code=403, title="Access Denied", message="Unauthorized: You cannot change another member's payment status."), 403

    outcome = (request.form.get("outcome") or "Paid").strip()
    if outcome not in ("Paid", "Failed"):
        outcome = "Paid"
    method = (request.form.get("payment_method") or "Simulated UPI").strip()[:40]

    bill = calculate_group_bill(group)
    my_bill = next((m for m in bill["member_bills"] if m["user_id"] == g.user.id), None)
    if my_bill is None or my_bill["final_amount"] <= Decimal("0.00"):
        flash("Add at least one food item to your cart before simulating payment.", "warning")
        return redirect(url_for("groups.detail", group_id=group.id))

    payment = Payment.query.filter_by(group_id=group.id, user_id=g.user.id).first()
    if payment is not None and payment.status == "Paid":
        flash("Your simulated payment is already recorded as Paid.", "info")
        return redirect(url_for("groups.detail", group_id=group.id))

    if payment is None:
        payment = Payment(group_id=group.id, user_id=g.user.id)
        db.session.add(payment)

    payment.food_subtotal = my_bill["food_subtotal"]
    payment.tax_share = my_bill["tax_share"]
    payment.delivery_share = my_bill["delivery_share"]
    payment.amount = my_bill["final_amount"]
    payment.payment_method = method
    payment.status = outcome
    if outcome == "Paid":
        payment.transaction_ref = f"SIM-{group.id}-{g.user.id}-{secrets.token_hex(3).upper()}"
        payment.paid_at = utc_now_naive()
        flash(
            f"Simulated payment of ₹{payment.amount} marked as PAID ({payment.transaction_ref}).",
            "success",
        )
    else:
        payment.transaction_ref = f"FAIL-{secrets.token_hex(3).upper()}"
        payment.paid_at = None
        flash("Simulated payment marked as Failed. You can retry payment anytime.", "warning")

    db.session.commit()
    return redirect(url_for("groups.detail", group_id=group.id))


@groups_bp.route("/<int:group_id>/reset-payments", methods=["POST"])
@login_required
def reset_payments(group_id: int):
    group = Group.query.get_or_404(group_id)
    if g.user.id != group.leader_id:
        return render_template("errors/error.html", code=403, title="Access Denied", message="Only the group leader can reset payments to unlock carts."), 403

    if group.status != "open":
        flash("Cannot reset payments on a confirmed order.", "danger")
        return redirect(url_for("groups.detail", group_id=group.id))

    for p in group.payments.all():
        p.status = "Pending"
        p.paid_at = None
        p.transaction_ref = ""
    db.session.commit()
    flash("Payments reset to Pending. Members can now edit their carts again.", "info")
    return redirect(url_for("groups.detail", group_id=group.id))


@groups_bp.route("/<int:group_id>/confirm", methods=["POST"])
@login_required
def confirm_order(group_id: int):
    group = Group.query.get_or_404(group_id)
    if g.user.id != group.leader_id:
        return render_template("errors/error.html", code=403, title="Access Denied", message="Only the group leader can confirm the final group order."), 403

    if group.status == "confirmed" and group.order is not None:
        return redirect(url_for("groups.order_summary", group_id=group.id))

    if group.status != "open":
        flash("This group order cannot be confirmed in its current state.", "danger")
        return redirect(url_for("groups.detail", group_id=group.id))

    bill = calculate_group_bill(group)
    pay_summary = _payment_summary(bill)

    if bill["grand_total"] <= Decimal("0.00"):
        flash("Cannot confirm an empty group order.", "danger")
        return redirect(url_for("groups.detail", group_id=group.id))

    # CRITICAL RULE: Do not proceed until ALL paying members have completed payment simulation
    if not pay_summary["all_paid"]:
        flash("Waiting for all members to complete payment.", "warning")
        return redirect(url_for("groups.detail", group_id=group.id))

    summary_payload = {
        "group_name": group.name,
        "invite_code": group.invite_code,
        "restaurant_name": group.restaurant.name,
        "restaurant_source": group.restaurant.source_badge,
        "members": [
            {
                "user_id": mb["user_id"],
                "name": mb["user"].name,
                "email": mb["user"].email,
                "food_subtotal": str(mb["food_subtotal"]),
                "tax_share": str(mb["tax_share"]),
                "delivery_share": str(mb["delivery_share"]),
                "final_amount": str(mb["final_amount"]),
                "payment_status": mb["payment_status"],
                "transaction_ref": mb["payment"].transaction_ref if mb["payment"] else "",
                "items": [
                    {
                        "name": ci.menu_item.name,
                        "quantity": ci.quantity,
                        "unit_price": str(ci.unit_price),
                        "line_total": str(ci.line_total),
                    }
                    for ci in mb["items"]
                ],
            }
            for mb in bill["member_bills"]
            if mb["final_amount"] > Decimal("0.00")
        ],
    }

    checkout_mode = "Simulated Checkout"
    if SwiggyMCPService.is_configured():
        mcp_res = SwiggyMCPService.place_confirmed_order(
            group.id, summary_payload, user_confirmed=True
        )
        if mcp_res.get("ok"):
            checkout_mode = "Swiggy Food MCP"

    order = Order(
        group_id=group.id,
        restaurant_id=group.restaurant_id,
        leader_id=group.leader_id,
        total_food_subtotal=bill["total_food_subtotal"],
        total_tax=bill["total_tax"],
        total_delivery_fee=bill["total_delivery_fee"],
        grand_total=bill["grand_total"],
        order_summary_json=json.dumps(summary_payload),
        checkout_mode=checkout_mode,
        status="Confirmed",
    )
    group.status = "confirmed"
    db.session.add(order)
    db.session.flush()

    for mb in bill["member_bills"]:
        if mb["final_amount"] > Decimal("0.00"):
            award_points(
                mb["user_id"],
                "group_order_completed",
                order.id,
                f"Completed group order '{group.name}' at {group.restaurant.name}",
            )

    db.session.commit()
    flash(
        f"Group order confirmed via {checkout_mode}! Prototype reward points awarded to participating members.",
        "success",
    )
    return redirect(url_for("groups.order_summary", group_id=group.id))


@groups_bp.route("/<int:group_id>/order")
@login_required
def order_summary(group_id: int):
    group = Group.query.get_or_404(group_id)
    if not _is_group_member(group.id, g.user.id) and not g.user.is_admin:
        flash("Unauthorized: You are not a member of this group order.", "danger")
        return redirect(url_for("groups.list_groups")), 403

    if group.order is None:
        flash("This group order has not been confirmed yet.", "warning")
        return redirect(url_for("groups.detail", group_id=group.id))

    summary = json.loads(group.order.order_summary_json)
    return render_template(
        "groups/confirm.html",
        group=group,
        order=group.order,
        summary=summary,
    )
