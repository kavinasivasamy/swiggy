"""Campus Food Poll routes for group and campus restaurant voting."""

from flask import Blueprint, flash, g, redirect, render_template, request, url_for
from models import Group, GroupMember, Poll, PollOption, PollVote, Restaurant, db, utc_now_naive
from routes import login_required
from services.rewards_service import award_points

polls_bp = Blueprint("polls", __name__, url_prefix="/polls")


@polls_bp.route("/")
@login_required
def list_polls():
    polls = Poll.query.order_by(Poll.status.desc(), Poll.created_at.desc()).all()
    restaurants = (
        Restaurant.query.filter(Restaurant.verification_status != "Rejected")
        .order_by(Restaurant.name.asc())
        .all()
    )
    my_groups = [
        m.group
        for m in GroupMember.query.filter_by(user_id=g.user.id).all()
        if m.group.status == "open"
    ]
    return render_template(
        "polls/list.html",
        polls=polls,
        restaurants=restaurants,
        my_groups=my_groups,
    )


@polls_bp.route("/create", methods=["POST"])
@login_required
def create_poll():
    title = (request.form.get("title") or "").strip()
    description = (request.form.get("description") or "").strip()
    group_id = request.form.get("group_id", type=int)
    restaurant_ids = request.form.getlist("restaurant_ids", type=int)

    if len(title) < 3 or len(title) > 160:
        flash("Poll title must be between 3 and 160 characters.", "danger")
        return redirect(url_for("polls.list_polls"))

    unique_rest_ids = list(dict.fromkeys(restaurant_ids))
    if len(unique_rest_ids) < 2:
        flash("Select at least 2 restaurants to start a poll.", "danger")
        return redirect(url_for("polls.list_polls"))

    linked_group = None
    if group_id:
        linked_group = Group.query.get(group_id)
        if linked_group is None or GroupMember.query.filter_by(
            group_id=group_id, user_id=g.user.id
        ).first() is None:
            flash("Invalid group selected for poll.", "danger")
            return redirect(url_for("polls.list_polls"))

    poll = Poll(
        title=title,
        description=description,
        group_id=linked_group.id if linked_group else None,
        created_by_id=g.user.id,
        status="open",
    )
    db.session.add(poll)
    db.session.flush()

    for rid in unique_rest_ids:
        rest = Restaurant.query.get(rid)
        if rest and rest.verification_status != "Rejected":
            db.session.add(
                PollOption(poll_id=poll.id, restaurant_id=rest.id, suggested_by_id=g.user.id)
            )

    db.session.commit()
    flash(f"Campus Food Poll '{poll.title}' created!", "success")
    return redirect(url_for("polls.detail", poll_id=poll.id))


@polls_bp.route("/<int:poll_id>")
@login_required
def detail(poll_id: int):
    poll = Poll.query.get_or_404(poll_id)
    options = poll.options.all()
    votes = poll.votes.all()
    total_votes = len(votes)

    vote_counts = {opt.id: 0 for opt in options}
    for v in votes:
        vote_counts[v.option_id] = vote_counts.get(v.option_id, 0) + 1

    option_stats = []
    for opt in options:
        cnt = vote_counts.get(opt.id, 0)
        pct = round((cnt / total_votes) * 100, 1) if total_votes > 0 else 0.0
        option_stats.append({"option": opt, "votes": cnt, "percent": pct})

    option_stats.sort(key=lambda x: (-x["votes"], x["option"].restaurant.name.lower()))
    leading_option = option_stats[0] if option_stats and option_stats[0]["votes"] > 0 else None

    user_vote = PollVote.query.filter_by(poll_id=poll.id, user_id=g.user.id).first()
    existing_rest_ids = {opt.restaurant_id for opt in options}
    available_restaurants = (
        Restaurant.query.filter(
            Restaurant.verification_status != "Rejected",
            ~Restaurant.id.in_(existing_rest_ids) if existing_rest_ids else True,
        )
        .order_by(Restaurant.name.asc())
        .all()
    )

    can_finalize = g.user.id == poll.created_by_id or (
        poll.group is not None and g.user.id == poll.group.leader_id
    ) or g.user.is_admin

    return render_template(
        "polls/detail.html",
        poll=poll,
        option_stats=option_stats,
        total_votes=total_votes,
        leading_option=leading_option,
        user_vote=user_vote,
        available_restaurants=available_restaurants,
        can_finalize=can_finalize,
    )


@polls_bp.route("/<int:poll_id>/suggest", methods=["POST"])
@login_required
def suggest_option(poll_id: int):
    poll = Poll.query.get_or_404(poll_id)
    if poll.status != "open":
        flash("This poll is already finalized.", "warning")
        return redirect(url_for("polls.detail", poll_id=poll.id))

    restaurant_id = request.form.get("restaurant_id", type=int)
    restaurant = Restaurant.query.get(restaurant_id) if restaurant_id else None
    if restaurant is None or restaurant.verification_status == "Rejected":
        flash("Please choose a valid restaurant to suggest.", "danger")
        return redirect(url_for("polls.detail", poll_id=poll.id))

    existing = PollOption.query.filter_by(poll_id=poll.id, restaurant_id=restaurant.id).first()
    if existing is not None:
        flash("That restaurant is already in this poll.", "info")
        return redirect(url_for("polls.detail", poll_id=poll.id))

    db.session.add(
        PollOption(poll_id=poll.id, restaurant_id=restaurant.id, suggested_by_id=g.user.id)
    )
    db.session.commit()
    flash(f"Suggested '{restaurant.name}' for voting!", "success")
    return redirect(url_for("polls.detail", poll_id=poll.id))


@polls_bp.route("/<int:poll_id>/vote", methods=["POST"])
@login_required
def vote(poll_id: int):
    poll = Poll.query.get_or_404(poll_id)
    if poll.status != "open":
        flash("Voting is closed because this poll has been finalized.", "warning")
        return redirect(url_for("polls.detail", poll_id=poll.id))

    if PollVote.query.filter_by(poll_id=poll.id, user_id=g.user.id).first() is not None:
        flash("You have already voted in this poll. Only one vote per member is allowed.", "warning")
        return redirect(url_for("polls.detail", poll_id=poll.id))

    option_id = request.form.get("option_id", type=int)
    option = PollOption.query.filter_by(id=option_id, poll_id=poll.id).first()
    if option is None:
        flash("Invalid poll option selected.", "danger")
        return redirect(url_for("polls.detail", poll_id=poll.id))

    db.session.add(PollVote(poll_id=poll.id, option_id=option.id, user_id=g.user.id))
    awarded, pts = award_points(
        g.user.id,
        "poll_vote",
        poll.id,
        f"Voted in campus poll: {poll.title}",
    )
    db.session.commit()

    msg = f"Vote recorded for {option.restaurant.name}!"
    if awarded:
        msg += f" Earned +{pts} prototype points!"
    flash(msg, "success")
    return redirect(url_for("polls.detail", poll_id=poll.id))


@polls_bp.route("/<int:poll_id>/finalize", methods=["POST"])
@login_required
def finalize(poll_id: int):
    poll = Poll.query.get_or_404(poll_id)
    can_finalize = g.user.id == poll.created_by_id or (
        poll.group is not None and g.user.id == poll.group.leader_id
    ) or g.user.is_admin
    if not can_finalize:
        flash("Only the poll creator or group leader can finalize the winning restaurant.", "danger")
        return redirect(url_for("polls.detail", poll_id=poll.id)), 403

    if poll.status == "finalized":
        flash("Poll is already finalized.", "info")
        return redirect(url_for("polls.detail", poll_id=poll.id))

    options = poll.options.all()
    if not options:
        flash("Cannot finalize a poll with no restaurant options.", "danger")
        return redirect(url_for("polls.detail", poll_id=poll.id))

    votes = poll.votes.all()
    vote_counts = {opt.id: 0 for opt in options}
    for v in votes:
        vote_counts[v.option_id] = vote_counts.get(v.option_id, 0) + 1

    winner = max(options, key=lambda o: (vote_counts.get(o.id, 0), -o.id))
    poll.winning_restaurant_id = winner.restaurant_id
    poll.status = "finalized"
    poll.finalized_at = utc_now_naive()
    db.session.commit()

    flash(f"Poll finalized! Winning restaurant: {winner.restaurant.name}.", "success")
    return redirect(url_for("polls.detail", poll_id=poll.id))
