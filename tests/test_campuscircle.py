"""End-to-end test suite covering all CampusCircle workflows, billing math, and security rules."""

import re
from datetime import datetime, timedelta
from decimal import Decimal
import pytest

from app import create_app
from config import TestConfig
from models import (
    CartItem,
    Group,
    MenuItem,
    Order,
    Payment,
    Poll,
    PollOption,
    Restaurant,
    User,
    db,
)
from services.billing import calculate_group_bill


@pytest.fixture
def app():
    app = create_app(TestConfig)
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def _extract_csrf(html: bytes) -> str:
    text = html.decode("utf-8")
    match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', text)
    if not match:
        match = re.search(r'<meta name="csrf-token" content="([^"]+)"', text)
    assert match, "CSRF token not found in HTML response"
    return match.group(1)


def _register_and_login(client, name: str, email: str, college: str, password: str = "Pass@123"):
    page = client.get("/auth/register")
    csrf = _extract_csrf(page.data)
    resp = client.post(
        "/auth/register",
        data={
            "csrf_token": csrf,
            "name": name,
            "email": email,
            "college_name": college,
            "password": password,
            "confirm_password": password,
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert name.encode() in resp.data
    return resp


def _login(client, email: str, password: str = "Pass@123"):
    page = client.get("/auth/login")
    csrf = _extract_csrf(page.data)
    return client.post(
        "/auth/login",
        data={"csrf_token": csrf, "email": email, "password": password},
        follow_redirects=True,
    )


def _logout(client):
    page = client.get("/")
    csrf = _extract_csrf(page.data)
    return client.post("/auth/logout", data={"csrf_token": csrf}, follow_redirects=True)


def test_complete_student_journey_end_to_end(app):
    """
    Covers Scenarios 1 through 15:
    1-2: Register & login two students
    3-4: Add restaurant, search & discover it
    5-6: Create group (student 1) & join via invite code (student 2)
    7-8: Add different food items & verify proportional individual bills
    9-10: Mark member 1 paid -> verify checkout remains locked ("Waiting for all members to complete payment.")
    11-12: Mark member 2 paid -> verify checkout unlocked
    13-14: Confirm simulated group order -> verify saved in database
    15: Invalid inputs & unauthorized actions
    """
    c1 = app.test_client()
    c2 = app.test_client()

    # 1. Register two different students
    _register_and_login(c1, "Kabir Mehta", "kabir@campus.edu", "IIT Delhi")
    _register_and_login(c2, "Sneha Iyer", "sneha@campus.edu", "IIT Delhi")

    # Duplicate email prevention
    reg_page = c2.get("/auth/register")
    # First logout c2 to test duplicate registration
    _logout(c2)
    reg_page = c2.get("/auth/register")
    csrf = _extract_csrf(reg_page.data)
    dup_resp = c2.post(
        "/auth/register",
        data={
            "csrf_token": csrf,
            "name": "Fake Kabir",
            "email": "kabir@campus.edu",
            "college_name": "IIT Delhi",
            "password": "Password123",
            "confirm_password": "Password123",
        },
        follow_redirects=True,
    )
    assert dup_resp.status_code == 400
    assert b"already exists" in dup_resp.data

    # 2. Log in with second account
    login_resp = _login(c2, "sneha@campus.edu")
    assert login_resp.status_code == 200
    assert b"Sneha Iyer" in login_resp.data

    # 3. Add a restaurant using first student
    new_rest_page = c1.get("/restaurants/new")
    csrf = _extract_csrf(new_rest_page.data)
    create_rest_resp = c1.post(
        "/restaurants/new",
        data={
            "csrf_token": csrf,
            "name": "Hostel 7 Night Canteen",
            "location": "Hostel 7 Courtyard",
            "category": "Cafe",
            "price_range": "Budget (₹50-₹150)",
            "favourite_dishes": "Cheese Maggi, Cold Coffee",
            "description": "Popular late night hostel spot serving fresh maggi and coffee.",
            "student_recommendation": "Must try Cheese Maggi after midnight coding!",
            "starter_dish_name": "Cheese Maggi Bowl",
            "starter_dish_price": "150",
            "starter_dish_veg": "on",
        },
        follow_redirects=True,
    )
    assert create_rest_resp.status_code == 200
    assert b"Hostel 7 Night Canteen" in create_rest_resp.data

    with app.app_context():
        rest = Restaurant.query.filter_by(name="Hostel 7 Night Canteen").first()
        assert rest is not None
        assert rest.verification_status == "Pending"
        assert rest.source_type == "community"
        # Add a second menu item for student 2 (price 100)
        item2 = MenuItem(
            restaurant_id=rest.id,
            name="Cold Coffee Tall",
            description="Iced coffee",
            category="Beverages",
            price=Decimal("100.00"),
            is_veg=True,
        )
        db.session.add(item2)
        db.session.commit()
        rest_id = rest.id
        item1_id = rest.menu_items.filter_by(name="Cheese Maggi Bowl").first().id
        item2_id = item2.id

    # Invalid/duplicate restaurant submission check
    new_rest_page = c1.get("/restaurants/new")
    csrf = _extract_csrf(new_rest_page.data)
    dup_rest = c1.post(
        "/restaurants/new",
        data={
            "csrf_token": csrf,
            "name": "Hostel 7 Night Canteen",
            "location": "Hostel 7 Courtyard",
            "category": "Cafe",
            "price_range": "Budget (₹50-₹150)",
            "favourite_dishes": "Maggi",
            "description": "Duplicate entry test description.",
            "student_recommendation": "Testing duplicate block.",
        },
        follow_redirects=True,
    )
    assert dup_rest.status_code == 400

    # 4. Search & discover the restaurant
    search_resp = c2.get("/restaurants/?q=Hostel+7+Night+Canteen&category=Cafe")
    assert search_resp.status_code == 200
    assert b"Hostel 7 Night Canteen" in search_resp.data

    # Unauthorized edit attempt by student 2 on student 1's restaurant
    unauth_edit = c2.get(f"/restaurants/{rest_id}/edit", follow_redirects=True)
    assert b"only edit restaurants that you submitted" in unauth_edit.data

    # 5. Create a group using the first account
    grp_create_page = c1.get("/groups/create")
    csrf = _extract_csrf(grp_create_page.data)
    deadline_str = (datetime.now() + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M")
    grp_resp = c1.post(
        "/groups/create",
        data={
            "csrf_token": csrf,
            "name": "IITD Night Study Feast",
            "restaurant_id": str(rest_id),
            "deadline": deadline_str,
            "tax_rate": "5",
            "delivery_fee": "40",
        },
        follow_redirects=True,
    )
    assert grp_resp.status_code == 200
    assert b"IITD Night Study Feast" in grp_resp.data

    with app.app_context():
        group = Group.query.filter_by(name="IITD Night Study Feast").first()
        assert group is not None
        group_id = group.id
        invite_code = group.invite_code

    # 6. Join using the second account
    groups_page = c2.get("/groups/")
    csrf = _extract_csrf(groups_page.data)
    join_resp = c2.post(
        "/groups/join",
        data={"csrf_token": csrf, "invite_code": invite_code},
        follow_redirects=True,
    )
    assert join_resp.status_code == 200
    assert b"IITD Night Study Feast" in join_resp.data

    # 7. Add different food items
    # Student 1 adds ₹150 item
    g1_page = c1.get(f"/groups/{group_id}")
    csrf1 = _extract_csrf(g1_page.data)
    add1 = c1.post(
        f"/groups/{group_id}/cart/add",
        data={"csrf_token": csrf1, "menu_item_id": str(item1_id), "quantity": "1"},
        follow_redirects=True,
    )
    assert add1.status_code == 200

    # Invalid negative quantity guard
    bad_qty = c1.post(
        f"/groups/{group_id}/cart/add",
        data={"csrf_token": csrf1, "menu_item_id": str(item1_id), "quantity": "-3"},
        follow_redirects=True,
    )
    assert bad_qty.status_code == 200
    assert b"Quantity must be an integer between 1 and 25" in bad_qty.data

    # Student 2 adds ₹100 item
    g2_page = c2.get(f"/groups/{group_id}")
    csrf2 = _extract_csrf(g2_page.data)
    add2 = c2.post(
        f"/groups/{group_id}/cart/add",
        data={"csrf_token": csrf2, "menu_item_id": str(item2_id), "quantity": "1"},
        follow_redirects=True,
    )
    assert add2.status_code == 200

    # Unauthorized cart modification: Student 2 tries to update Student 1's cart item
    with app.app_context():
        u1 = User.query.filter_by(email="kabir@campus.edu").first()
        u2 = User.query.filter_by(email="sneha@campus.edu").first()
        u1_cart = CartItem.query.filter_by(group_id=group_id, user_id=u1.id).first()
        u1_cart_id = u1_cart.id

    unauth_cart = c2.post(
        f"/groups/{group_id}/cart/{u1_cart_id}/update",
        data={"csrf_token": csrf2, "action": "remove"},
        follow_redirects=True,
    )
    assert unauth_cart.status_code == 403

    # 8. Calculate both individual bills and verify exact sum
    with app.app_context():
        grp = Group.query.get(group_id)
        bill = calculate_group_bill(grp)
        # Food: 150 + 100 = 250; Tax (5%): 12.50; Delivery: 40.00; Grand: 302.50
        assert bill["total_food_subtotal"] == Decimal("250.00")
        assert bill["total_tax"] == Decimal("12.50")
        assert bill["total_delivery_fee"] == Decimal("40.00")
        assert bill["grand_total"] == Decimal("302.50")
        sum_shares = sum(m["final_amount"] for m in bill["member_bills"])
        assert sum_shares == bill["grand_total"]

    # 9. Mark first member as paid
    g1_page = c1.get(f"/groups/{group_id}")
    csrf1 = _extract_csrf(g1_page.data)

    # Unauthorized payment tampering check: c2 tries to pass target_user_id of u1
    tamper_pay = c2.post(
        f"/groups/{group_id}/pay",
        data={"csrf_token": csrf2, "target_user_id": str(u1.id), "outcome": "Paid"},
        follow_redirects=True,
    )
    assert tamper_pay.status_code == 403

    pay1 = c1.post(
        f"/groups/{group_id}/pay",
        data={"csrf_token": csrf1, "outcome": "Paid", "payment_method": "Simulated UPI"},
        follow_redirects=True,
    )
    assert pay1.status_code == 200
    assert b"Waiting for all members to complete payment." in pay1.data

    # 10. Verify checkout remains locked when only 1 of 2 paid
    confirm_locked = c1.post(
        f"/groups/{group_id}/confirm",
        data={"csrf_token": csrf1},
        follow_redirects=True,
    )
    assert confirm_locked.status_code == 200
    assert b"Waiting for all members to complete payment." in confirm_locked.data
    with app.app_context():
        assert Order.query.filter_by(group_id=group_id).first() is None

    # 11. Mark second member as paid
    g2_page = c2.get(f"/groups/{group_id}")
    csrf2 = _extract_csrf(g2_page.data)
    pay2 = c2.post(
        f"/groups/{group_id}/pay",
        data={"csrf_token": csrf2, "outcome": "Paid", "payment_method": "Simulated Card"},
        follow_redirects=True,
    )
    assert pay2.status_code == 200

    # 12. Verify checkout becomes available & non-leader cannot confirm
    unauth_confirm = c2.post(
        f"/groups/{group_id}/confirm",
        data={"csrf_token": csrf2},
        follow_redirects=True,
    )
    assert unauth_confirm.status_code == 403

    g1_ready = c1.get(f"/groups/{group_id}")
    assert b"Confirm Group Order" in g1_ready.data
    assert b"Waiting for all members to complete payment." not in g1_ready.data

    # 13. Confirm the simulated group order
    confirm_ok = c1.post(
        f"/groups/{group_id}/confirm",
        data={"csrf_token": csrf1},
        follow_redirects=True,
    )
    assert confirm_ok.status_code == 200
    assert b"Simulated Checkout" in confirm_ok.data
    assert b"Confirmed!" in confirm_ok.data

    # 14. Verify order is saved in the database
    with app.app_context():
        saved_order = Order.query.filter_by(group_id=group_id).first()
        assert saved_order is not None
        assert saved_order.grand_total == Decimal("302.50")
        assert saved_order.checkout_mode == "Simulated Checkout"
        assert saved_order.status == "Confirmed"
        assert Payment.query.filter_by(group_id=group_id, status="Paid").count() == 2


def test_proportional_bill_splitting_five_students_with_rounding(app):
    """Verify proportional split for ₹150, ₹120, ₹100, ₹80, ₹50 (₹500) + odd tax/delivery."""
    with app.app_context():
        rest = Restaurant.query.first()
        leader = User.query.filter_by(role="student").first()
        # Create 5 students with exact subtotals 150, 120, 100, 80, 50
        amounts = [150, 120, 100, 80, 50]
        users = []
        items = []
        for idx, amt in enumerate(amounts):
            u = User(
                name=f"Student {idx}",
                email=f"split{idx}@campus.edu",
                college_name="Campus",
                role="student",
            )
            u.set_password("Campus@123")
            db.session.add(u)
            m = MenuItem(
                restaurant_id=rest.id,
                name=f"Meal {idx}",
                price=Decimal(str(amt)),
                is_veg=True,
            )
            db.session.add(m)
            users.append(u)
            items.append(m)
        db.session.flush()

        grp = Group(
            name="5 Friend Split",
            invite_code="CC-FIVE55",
            restaurant_id=rest.id,
            leader_id=users[0].id,
            deadline=datetime.now() + timedelta(hours=2),
            tax_rate=Decimal("5.00"),      # ₹25.00 tax on ₹500
            delivery_fee=Decimal("37.00"), # Prime number ₹37.00 to test rounding reconciliation
        )
        db.session.add(grp)
        db.session.flush()

        from models import GroupMember
        for u, m in zip(users, items):
            db.session.add(GroupMember(group_id=grp.id, user_id=u.id))
            db.session.add(
                CartItem(
                    group_id=grp.id,
                    user_id=u.id,
                    menu_item_id=m.id,
                    quantity=1,
                    unit_price=m.price,
                )
            )
        db.session.commit()

        bill = calculate_group_bill(grp)
        assert bill["total_food_subtotal"] == Decimal("500.00")
        assert bill["total_tax"] == Decimal("25.00")
        assert bill["total_delivery_fee"] == Decimal("37.00")
        assert bill["grand_total"] == Decimal("562.00")
        assert sum(mb["tax_share"] for mb in bill["member_bills"]) == Decimal("25.00")
        assert sum(mb["delivery_share"] for mb in bill["member_bills"]) == Decimal("37.00")
        assert sum(mb["final_amount"] for mb in bill["member_bills"]) == Decimal("562.00")


def test_polls_ai_fallback_and_admin_rbac(app):
    """Test 1-vote poll enforcement, AI fallback without API key, and Admin role protection."""
    student_client = app.test_client()
    admin_client = app.test_client()

    _login(student_client, "aarav@iitcampus.edu", "Campus@123")
    _login(admin_client, "admin@campuscircle.edu", "Admin@123")

    # Student blocked from admin dashboard
    student_admin = student_client.get("/admin/", follow_redirects=True)
    assert b"Administrator privileges required" in student_admin.data

    # Admin accesses dashboard and verifies pending restaurant
    admin_dash = admin_client.get("/admin/")
    assert admin_dash.status_code == 200
    assert b"CampusCircle Admin Dashboard" in admin_dash.data

    with app.app_context():
        pending = Restaurant.query.filter_by(verification_status="Pending").first()
        poll = Poll.query.first()
        opt = PollOption.query.filter_by(poll_id=poll.id).first()
        pending_id = pending.id
        poll_id = poll.id
        opt_id = opt.id

    csrf_admin = _extract_csrf(admin_dash.data)
    ver_resp = admin_client.post(
        f"/admin/restaurants/{pending_id}/verify",
        data={"csrf_token": csrf_admin, "status": "Verified"},
        follow_redirects=True,
    )
    assert ver_resp.status_code == 200
    assert b"marked as Verified" in ver_resp.data

    # Campus Food AI fallback endpoint
    ai_page = student_client.get("/ai/")
    csrf_ai = _extract_csrf(ai_page.data)
    ai_resp = student_client.post(
        "/ai/ask",
        json={"question": "Suggest a vegetarian meal under ₹150"},
        headers={"X-CSRFToken": csrf_ai},
    )
    assert ai_resp.status_code == 200
    payload = ai_resp.get_json()
    assert "reply" in payload and len(payload["reply"]) > 10
    assert "Local Smart Matcher" in payload["engine"]

    # Campus Poll: vote once, block second vote
    poll_page = student_client.get(f"/polls/{poll_id}")
    csrf_poll = _extract_csrf(poll_page.data)
    v1 = student_client.post(
        f"/polls/{poll_id}/vote",
        data={"csrf_token": csrf_poll, "option_id": str(opt_id)},
        follow_redirects=True,
    )
    assert v1.status_code == 200
    assert b"Vote recorded" in v1.data

    v2 = student_client.post(
        f"/polls/{poll_id}/vote",
        data={"csrf_token": csrf_poll, "option_id": str(opt_id)},
        follow_redirects=True,
    )
    assert v2.status_code == 200
    assert b"already voted" in v2.data


def test_reviews_rewards_poll_finalize_and_csrf(app):
    """Verify restaurant reviews, owner edits, poll finalization, reward redemption, and CSRF protection."""
    c = app.test_client()

    # CSRF check: POST without token must fail with 400
    no_csrf = c.post("/auth/login", data={"email": "aarav@iitcampus.edu", "password": "Campus@123"})
    assert no_csrf.status_code == 400

    _login(c, "aarav@iitcampus.edu", "Campus@123")

    with app.app_context():
        # Aarav submitted restaurant #1 (Sharma Ji Ki Tapri) and seeded review on #2; pick #3 (Punjabi Rasoi Dhaba) to review
        rest_to_review = Restaurant.query.filter_by(name="Punjabi Rasoi Dhaba").first()
        own_rest = Restaurant.query.filter_by(name="Sharma Ji Ki Tapri & Maggi Point").first()
        poll = Poll.query.first()
        rest_id = rest_to_review.id
        own_id = own_rest.id
        poll_id = poll.id

    # Owner edits own restaurant
    edit_page = c.get(f"/restaurants/{own_id}/edit")
    csrf = _extract_csrf(edit_page.data)
    edit_resp = c.post(
        f"/restaurants/{own_id}/edit",
        data={
            "csrf_token": csrf,
            "name": "Sharma Ji Ki Tapri & Maggi Point",
            "location": "Main Gate Road, Opposite Hostel 4",
            "category": "Cafe",
            "price_range": "Budget (₹50-₹150)",
            "favourite_dishes": "Masala Cheese Maggi, Adrak Chai, Bun Maska, Poha",
            "description": "Updated late-night campus hangout loved by hostelers.",
            "student_recommendation": "Try the extra butter bun maska!",
        },
        follow_redirects=True,
    )
    assert edit_resp.status_code == 200
    assert b"updated successfully" in edit_resp.data

    # Submit review & block duplicate review
    detail_page = c.get(f"/restaurants/{rest_id}")
    csrf = _extract_csrf(detail_page.data)
    rev1 = c.post(
        f"/restaurants/{rest_id}/review",
        data={"csrf_token": csrf, "rating": "5", "comment": "Awesome thali portions for hostel dinner!"},
        follow_redirects=True,
    )
    assert rev1.status_code == 200
    assert b"Your review has been posted" in rev1.data

    rev2 = c.post(
        f"/restaurants/{rest_id}/review",
        data={"csrf_token": csrf, "rating": "4", "comment": "Trying duplicate review."},
        follow_redirects=True,
    )
    assert rev2.status_code == 200
    assert b"already reviewed" in rev2.data

    # Finalize poll
    poll_page = c.get(f"/polls/{poll_id}")
    csrf = _extract_csrf(poll_page.data)
    fin = c.post(f"/polls/{poll_id}/finalize", data={"csrf_token": csrf}, follow_redirects=True)
    assert fin.status_code == 200
    assert b"Poll finalized" in fin.data

    # Redeem prototype reward
    rewards_page = c.get("/rewards/")
    assert rewards_page.status_code == 200
    csrf = _extract_csrf(rewards_page.data)
    redeem = c.post(
        "/rewards/redeem",
        data={
            "csrf_token": csrf,
            "reward_code": "chai_samosa_voucher",
            "claim_nonce": "test-nonce-1",
        },
        follow_redirects=True,
    )
    assert redeem.status_code == 200
    assert b"Successfully claimed" in redeem.data

