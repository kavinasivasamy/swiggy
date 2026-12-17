"""SQLAlchemy database models for Swiggy CampusCircle."""

from datetime import datetime, timezone
from decimal import Decimal
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()


def utc_now_naive() -> datetime:
    """Return current UTC timestamp without tzinfo for consistent SQLite DateTime comparisons."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(db.Model):
    """Registered student or admin user."""

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False, index=True)
    college_name = db.Column(db.String(150), nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="student")  # student | admin
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now_naive)

    # Relationships
    submitted_restaurants = db.relationship(
        "Restaurant", back_populates="submitted_by", lazy="dynamic"
    )
    reviews = db.relationship(
        "RestaurantReview", back_populates="user", lazy="dynamic", cascade="all, delete-orphan"
    )
    reward_account = db.relationship(
        "Reward", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    reward_transactions = db.relationship(
        "RewardTransaction", back_populates="user", lazy="dynamic", cascade="all, delete-orphan"
    )

    def set_password(self, raw_password: str) -> None:
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password: str) -> bool:
        return check_password_hash(self.password_hash, raw_password)

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


class Restaurant(db.Model):
    """Campus restaurant (community-submitted or clearly labelled local sample)."""

    __tablename__ = "restaurants"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(140), nullable=False)
    normalized_key = db.Column(db.String(300), unique=True, nullable=False, index=True)
    location = db.Column(db.String(180), nullable=False)
    category = db.Column(db.String(60), nullable=False, index=True)
    price_range = db.Column(db.String(40), nullable=False, index=True)
    favourite_dishes = db.Column(db.String(300), nullable=False)
    description = db.Column(db.Text, nullable=False)
    student_recommendation = db.Column(db.Text, nullable=False)
    verification_status = db.Column(
        db.String(20), nullable=False, default="Pending", index=True
    )  # Pending | Verified | Rejected
    source_type = db.Column(
        db.String(30), nullable=False, default="community", index=True
    )  # community | swiggy_sample
    is_popular = db.Column(db.Boolean, nullable=False, default=False)
    submitted_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now_naive)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utc_now_naive, onupdate=utc_now_naive
    )

    submitted_by = db.relationship("User", back_populates="submitted_restaurants")
    menu_items = db.relationship(
        "MenuItem", back_populates="restaurant", lazy="dynamic", cascade="all, delete-orphan"
    )
    reviews = db.relationship(
        "RestaurantReview", back_populates="restaurant", lazy="dynamic", cascade="all, delete-orphan"
    )

    @staticmethod
    def make_normalized_key(name: str, location: str) -> str:
        clean_name = " ".join((name or "").strip().lower().split())
        clean_loc = " ".join((location or "").strip().lower().split())
        return f"{clean_name}::{clean_loc}"

    @property
    def average_rating(self) -> float:
        all_reviews = self.reviews.all()
        if not all_reviews:
            return 0.0
        return round(sum(r.rating for r in all_reviews) / len(all_reviews), 1)

    @property
    def review_count(self) -> int:
        return self.reviews.count()

    @property
    def source_badge(self) -> str:
        if self.source_type == "swiggy_sample":
            return "Sample Swiggy-Style Listing (Local Demo)"
        return "Community Submitted"


class RestaurantReview(db.Model):
    """Student ratings and reviews for a restaurant."""

    __tablename__ = "restaurant_reviews"
    __table_args__ = (
        db.UniqueConstraint("restaurant_id", "user_id", name="uq_review_restaurant_user"),
        db.CheckConstraint("rating >= 1 AND rating <= 5", name="ck_review_rating_range"),
    )

    id = db.Column(db.Integer, primary_key=True)
    restaurant_id = db.Column(db.Integer, db.ForeignKey("restaurants.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    rating = db.Column(db.Integer, nullable=False)
    comment = db.Column(db.Text, nullable=False)
    is_verified_review = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now_naive)

    restaurant = db.relationship("Restaurant", back_populates="reviews")
    user = db.relationship("User", back_populates="reviews")


class MenuItem(db.Model):
    """Menu items available for a restaurant."""

    __tablename__ = "menu_items"
    __table_args__ = (
        db.CheckConstraint("price > 0", name="ck_menu_item_positive_price"),
    )

    id = db.Column(db.Integer, primary_key=True)
    restaurant_id = db.Column(db.Integer, db.ForeignKey("restaurants.id"), nullable=False, index=True)
    name = db.Column(db.String(140), nullable=False)
    description = db.Column(db.String(300), nullable=False, default="")
    category = db.Column(db.String(60), nullable=False, default="Main")
    price = db.Column(db.Numeric(10, 2), nullable=False)
    is_veg = db.Column(db.Boolean, nullable=False, default=True)
    is_trending = db.Column(db.Boolean, nullable=False, default=False)
    is_available = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now_naive)

    restaurant = db.relationship("Restaurant", back_populates="menu_items")

    @property
    def price_float(self) -> float:
        return float(Decimal(self.price))


class Group(db.Model):
    """Smart Group Ordering session."""

    __tablename__ = "groups"
    __table_args__ = (
        db.CheckConstraint("tax_rate >= 0", name="ck_group_non_negative_tax"),
        db.CheckConstraint("delivery_fee >= 0", name="ck_group_non_negative_delivery"),
    )

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(140), nullable=False)
    invite_code = db.Column(db.String(16), unique=True, nullable=False, index=True)
    restaurant_id = db.Column(db.Integer, db.ForeignKey("restaurants.id"), nullable=False)
    leader_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    deadline = db.Column(db.DateTime, nullable=False)
    status = db.Column(
        db.String(20), nullable=False, default="open", index=True
    )  # open | locked | confirmed | cancelled
    tax_rate = db.Column(db.Numeric(5, 2), nullable=False, default=Decimal("5.00"))
    delivery_fee = db.Column(db.Numeric(10, 2), nullable=False, default=Decimal("40.00"))
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now_naive)

    restaurant = db.relationship("Restaurant")
    leader = db.relationship("User", foreign_keys=[leader_id])
    members = db.relationship(
        "GroupMember", back_populates="group", lazy="dynamic", cascade="all, delete-orphan"
    )
    cart_items = db.relationship(
        "CartItem", back_populates="group", lazy="dynamic", cascade="all, delete-orphan"
    )
    payments = db.relationship(
        "Payment", back_populates="group", lazy="dynamic", cascade="all, delete-orphan"
    )
    order = db.relationship("Order", back_populates="group", uselist=False)


class GroupMember(db.Model):
    """Membership linking students to a group order."""

    __tablename__ = "group_members"
    __table_args__ = (
        db.UniqueConstraint("group_id", "user_id", name="uq_group_member"),
    )

    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey("groups.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    joined_at = db.Column(db.DateTime, nullable=False, default=utc_now_naive)

    group = db.relationship("Group", back_populates="members")
    user = db.relationship("User")


class CartItem(db.Model):
    """Individual member's cart item inside a group order."""

    __tablename__ = "cart_items"
    __table_args__ = (
        db.UniqueConstraint("group_id", "user_id", "menu_item_id", name="uq_cart_group_user_item"),
        db.CheckConstraint("quantity >= 1", name="ck_cart_item_min_qty"),
        db.CheckConstraint("unit_price > 0", name="ck_cart_item_positive_price"),
    )

    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey("groups.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    menu_item_id = db.Column(db.Integer, db.ForeignKey("menu_items.id"), nullable=False)
    quantity = db.Column(db.Integer, nullable=False, default=1)
    unit_price = db.Column(db.Numeric(10, 2), nullable=False)
    special_note = db.Column(db.String(200), nullable=False, default="")
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now_naive)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utc_now_naive, onupdate=utc_now_naive
    )

    group = db.relationship("Group", back_populates="cart_items")
    user = db.relationship("User")
    menu_item = db.relationship("MenuItem")

    @property
    def line_total(self) -> Decimal:
        return (Decimal(self.unit_price) * self.quantity).quantize(Decimal("0.01"))


class Payment(db.Model):
    """Simulated individual payment tracking for a group order."""

    __tablename__ = "payments"
    __table_args__ = (
        db.UniqueConstraint("group_id", "user_id", name="uq_payment_group_user"),
        db.CheckConstraint("amount >= 0", name="ck_payment_non_negative"),
    )

    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey("groups.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    food_subtotal = db.Column(db.Numeric(10, 2), nullable=False, default=Decimal("0.00"))
    tax_share = db.Column(db.Numeric(10, 2), nullable=False, default=Decimal("0.00"))
    delivery_share = db.Column(db.Numeric(10, 2), nullable=False, default=Decimal("0.00"))
    amount = db.Column(db.Numeric(10, 2), nullable=False, default=Decimal("0.00"))
    status = db.Column(
        db.String(20), nullable=False, default="Pending", index=True
    )  # Pending | Paid | Failed
    payment_method = db.Column(db.String(40), nullable=False, default="Simulated UPI")
    transaction_ref = db.Column(db.String(64), nullable=False, default="")
    paid_at = db.Column(db.DateTime, nullable=True)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utc_now_naive, onupdate=utc_now_naive
    )

    group = db.relationship("Group", back_populates="payments")
    user = db.relationship("User")


class Order(db.Model):
    """Final confirmed simulated group order."""

    __tablename__ = "orders"
    __table_args__ = (
        db.CheckConstraint("grand_total >= 0", name="ck_order_non_negative_total"),
    )

    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey("groups.id"), unique=True, nullable=False)
    restaurant_id = db.Column(db.Integer, db.ForeignKey("restaurants.id"), nullable=False)
    leader_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    total_food_subtotal = db.Column(db.Numeric(10, 2), nullable=False)
    total_tax = db.Column(db.Numeric(10, 2), nullable=False)
    total_delivery_fee = db.Column(db.Numeric(10, 2), nullable=False)
    grand_total = db.Column(db.Numeric(10, 2), nullable=False)
    order_summary_json = db.Column(db.Text, nullable=False)
    checkout_mode = db.Column(db.String(40), nullable=False, default="Simulated Checkout")
    status = db.Column(db.String(30), nullable=False, default="Confirmed")
    confirmed_at = db.Column(db.DateTime, nullable=False, default=utc_now_naive)

    group = db.relationship("Group", back_populates="order")
    restaurant = db.relationship("Restaurant")
    leader = db.relationship("User")


class Poll(db.Model):
    """Campus Food Poll for group or campus restaurant voting."""

    __tablename__ = "polls"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(160), nullable=False)
    description = db.Column(db.Text, nullable=False, default="")
    group_id = db.Column(db.Integer, db.ForeignKey("groups.id"), nullable=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="open")  # open | finalized
    winning_restaurant_id = db.Column(db.Integer, db.ForeignKey("restaurants.id"), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now_naive)
    finalized_at = db.Column(db.DateTime, nullable=True)

    created_by = db.relationship("User", foreign_keys=[created_by_id])
    group = db.relationship("Group")
    winning_restaurant = db.relationship("Restaurant", foreign_keys=[winning_restaurant_id])
    options = db.relationship(
        "PollOption", back_populates="poll", lazy="dynamic", cascade="all, delete-orphan"
    )
    votes = db.relationship(
        "PollVote", back_populates="poll", lazy="dynamic", cascade="all, delete-orphan"
    )


class PollOption(db.Model):
    """A restaurant option suggested inside a Campus Food Poll."""

    __tablename__ = "poll_options"
    __table_args__ = (
        db.UniqueConstraint("poll_id", "restaurant_id", name="uq_poll_restaurant_option"),
    )

    id = db.Column(db.Integer, primary_key=True)
    poll_id = db.Column(db.Integer, db.ForeignKey("polls.id"), nullable=False, index=True)
    restaurant_id = db.Column(db.Integer, db.ForeignKey("restaurants.id"), nullable=False)
    suggested_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now_naive)

    poll = db.relationship("Poll", back_populates="options")
    restaurant = db.relationship("Restaurant")
    suggested_by = db.relationship("User")


class PollVote(db.Model):
    """Single vote per student per poll."""

    __tablename__ = "poll_votes"
    __table_args__ = (
        db.UniqueConstraint("poll_id", "user_id", name="uq_poll_vote_user"),
    )

    id = db.Column(db.Integer, primary_key=True)
    poll_id = db.Column(db.Integer, db.ForeignKey("polls.id"), nullable=False, index=True)
    option_id = db.Column(db.Integer, db.ForeignKey("poll_options.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now_naive)

    poll = db.relationship("Poll", back_populates="votes")
    option = db.relationship("PollOption")
    user = db.relationship("User")


class Reward(db.Model):
    """Prototype CampusCircle points wallet for each student."""

    __tablename__ = "rewards"
    __table_args__ = (
        db.CheckConstraint("points_balance >= 0", name="ck_reward_non_negative_balance"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), unique=True, nullable=False)
    points_balance = db.Column(db.Integer, nullable=False, default=0)
    total_earned = db.Column(db.Integer, nullable=False, default=0)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utc_now_naive, onupdate=utc_now_naive
    )

    user = db.relationship("User", back_populates="reward_account")


class RewardTransaction(db.Model):
    """Ledger of prototype reward point earnings and redemptions with duplicate protection."""

    __tablename__ = "reward_transactions"
    __table_args__ = (
        db.UniqueConstraint("user_id", "reference_key", name="uq_reward_user_ref"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    points = db.Column(db.Integer, nullable=False)
    action_type = db.Column(db.String(40), nullable=False)
    reference_key = db.Column(db.String(100), nullable=False)
    description = db.Column(db.String(220), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now_naive)

    user = db.relationship("User", back_populates="reward_transactions")
