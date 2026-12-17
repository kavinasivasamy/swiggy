# Swiggy CampusCircle

**Tagline:** *Discover Together. Order Together. Pay Separately.*

Swiggy CampusCircle is an AI-powered campus restaurant discovery and smart group food ordering full-stack web application designed for college students in India. It connects students with campus eateries, group ordering with invite codes, proportional bill splitting, simulated individual payment tracking, group order confirmation, campus food polls, prototype rewards, and an admin verification dashboard.

---

## Features Implemented

- **Student Authentication & Profiles:** Registration with college email, duplicate email prevention, `Werkzeug` password hashing, session management, CSRF protection, and student profile editing.
- **Home Dashboard:** Personalized welcome, quick restaurant search, popular campus spots, student-recommended restaurants, trending dishes, quick-create/join group actions, My Orders, and My Rewards.
- **Campus Restaurant Discovery:** Add campus restaurants, search by name/dishes, filter by category and price range, view menus and reviews, submit 1–5 star ratings (one review per student per restaurant), edit own submissions, and clearly separate **Community Submitted** spots from **Sample Swiggy-Style Listings** and **Official Swiggy Food MCP** search results.
- **Smart Group Ordering:** Create groups with restaurant and ordering deadline, generate unique invite codes (`CC-XXXXXX`), join via invite code, manage individual member carts (strictly scoped so members only modify their own carts), and lock carts once payment starts.
- **Smart Proportional Bill Splitting:** Automatically computes each member's food subtotal, GST/tax share, and delivery fee share proportionally to their food subtotal using exact paisa largest-remainder reconciliation so individual shares always equal the exact group total.
- **Simulated Payment Tracking:** Clearly labelled **Simulated Payment Experience** supporting `Pending`, `Paid`, and `Failed` statuses, payment progress tracking, remaining unpaid calculation, duplicate payment prevention, and strict backend rule blocking order confirmation (`"Waiting for all members to complete payment."`) until all paying members have completed payment.
- **Group Order Confirmation:** Leader review and confirmation screen recording full itemized & split snapshots in SQLite (`Simulated Checkout` when Swiggy Food MCP is unconfigured).
- **Campus Food AI:** Interactive assistant powered by Google Gemini API when `GEMINI_API_KEY` is configured, with a grounded rule-based fallback engine querying live SQLite restaurant and menu data when no API key is present.
- **Campus Food Poll:** Create group or campus polls, suggest restaurants, cast 1 vote per student, view live vote counts/percentages, and finalize the winning restaurant.
- **Campus Rewards (Prototype Points):** Earn points for submitting restaurants, admin verification bonuses, reviews, poll votes, and completed group orders, with duplicate claim prevention and a prototype rewards redemption catalog.
- **Admin Dashboard:** Role-protected (`/admin`) metrics, pending restaurant verification controls (`Pending` / `Verified` / `Rejected`), and user management.
- **Swiggy Food MCP Layer:** Clean integration adapter (`services/swiggy_mcp.py`) ready for official `SWIGGY_MCP_ENDPOINT` and `SWIGGY_MCP_API_KEY` credentials without ever fabricating Swiggy availability or orders.

---

## Tech Stack

- **Backend:** Python 3.11+, Flask, Flask-SQLAlchemy, Flask-WTF (CSRF protection)
- **Database:** SQLite (`campuscircle.db`) via SQLAlchemy
- **Frontend:** Responsive HTML5, modern custom CSS (`static/css/style.css`), Vanilla JavaScript (`static/js/app.js`)
- **AI (Optional):** `google-genai` (Gemini API) with local rule-based fallback
- **Testing:** `pytest`

---

## Project Structure

```
swiggy/
├── app.py                      # Flask app factory & single-command startup
├── config.py                   # App configuration & env loading
├── models.py                   # 14 SQLAlchemy tables & constraints
├── seed.py                     # Idempotent DB init & campus seed data
├── requirements.txt            # Python dependencies
├── .env.example                # Environment variable template
├── services/
│   ├── billing.py              # Proportional bill splitting with paisa reconciliation
│   ├── ai_assistant.py         # Campus Food AI (Gemini + rule-based fallback)
│   ├── rewards_service.py      # Prototype points & duplicate claim guard
│   └── swiggy_mcp.py           # Optional Swiggy Food MCP integration adapter
├── routes/
│   ├── auth.py                 # Registration, login, logout, profile
│   ├── main.py                 # Home dashboard
│   ├── restaurants.py          # Discovery, submission, editing, menus, reviews
│   ├── groups.py               # Group orders, carts, payments, confirmation
│   ├── polls.py                # Campus food polls & voting
│   ├── ai.py                   # Campus Food AI chat routes
│   ├── rewards.py              # Prototype rewards dashboard
│   └── admin.py                # Role-based admin verification & stats
├── templates/                  # Responsive Jinja2 HTML templates
├── static/                     # Custom CSS & JavaScript
└── tests/
    └── test_campuscircle.py    # End-to-end & unit test suite
```

---

## Setup & Running Locally

1. **Install dependencies** (in a virtual environment or system Python):
   ```bash
   pip install -r requirements.txt
   ```
   *(Note on Windows with strict Application Control policies: if compiled `.pyd` extensions in SQLAlchemy are blocked, install SQLAlchemy in pure-Python mode: `DISABLE_SQLALCHEMY_CEXT=1 pip install --no-binary sqlalchemy "SQLAlchemy==2.0.36"`)*

2. **Optional environment configuration:**
   Copy `.env.example` to `.env` if you want to set a custom `FLASK_SECRET_KEY`, `GEMINI_API_KEY`, or official `SWIGGY_MCP_ENDPOINT` / `SWIGGY_MCP_API_KEY`:
   ```bash
   copy .env.example .env
   ```

3. **Start the application** (database tables and seed data initialize automatically on first startup):
   ```bash
   python app.py
   ```
   Open **http://127.0.0.1:5000** in your browser.

---

## Demo Accounts (Seeded Automatically)

| Role | Name | Email | Password |
| :--- | :--- | :--- | :--- |
| Student 1 | Aarav Sharma | `aarav@iitcampus.edu` | `Campus@123` |
| Student 2 | Priya Nair | `priya@iitcampus.edu` | `Campus@123` |
| Student 3 | Rohan Kulkarni | `rohan@nitcampus.edu` | `Campus@123` |
| Admin | CampusCircle Admin | `admin@campuscircle.edu` | `Admin@123` |

---

## Running Automated Tests

Run the full end-to-end `pytest` suite (covering student registration, discovery, group creation/joining, cart isolation, proportional bill splitting, payment lock/unlock rules, order confirmation, polls, AI fallback, admin RBAC, and invalid/unauthorized input handling):

```bash
python -m pytest -v
```
