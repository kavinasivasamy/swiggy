"""Main Flask application entry point for Swiggy CampusCircle."""

import os
from flask import Flask, flash, redirect, render_template, request, url_for
from flask_wtf.csrf import CSRFError, CSRFProtect
from sqlalchemy.exc import SQLAlchemyError
from config import Config
from models import db
from routes import load_logged_in_user
from routes.admin import admin_bp
from routes.ai import ai_bp
from routes.auth import auth_bp
from routes.groups import groups_bp
from routes.main import main_bp
from routes.polls import polls_bp
from routes.restaurants import restaurants_bp
from routes.rewards import rewards_bp
from seed import seed_database

csrf = CSRFProtect()


def create_app(config_class=Config) -> Flask:
    """Create and configure the CampusCircle Flask application."""
    app = Flask(__name__)
    app.config.from_object(config_class)

    db.init_app(app)
    csrf.init_app(app)

    app.before_request(load_logged_in_user)

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(restaurants_bp)
    app.register_blueprint(groups_bp)
    app.register_blueprint(polls_bp)
    app.register_blueprint(ai_bp)
    app.register_blueprint(rewards_bp)
    app.register_blueprint(admin_bp)

    @app.errorhandler(CSRFError)
    def handle_csrf_error(err):
        if request.is_json:
            return {"error": f"CSRF validation failed: {err.description}"}, 400
        flash("Your session form token expired. Please try submitting again.", "warning")
        return redirect(request.referrer or url_for("main.dashboard")), 400

    @app.errorhandler(404)
    def not_found(_err):
        return render_template("errors/error.html", code=404, title="Page Not Found", message="We couldn't find the CampusCircle page you were looking for."), 404

    @app.errorhandler(403)
    def forbidden(_err):
        return render_template("errors/error.html", code=403, title="Access Denied", message="You do not have permission to perform this action."), 403

    @app.errorhandler(SQLAlchemyError)
    def handle_db_error(_err):
        db.session.rollback()
        return render_template("errors/error.html", code=500, title="Database Error", message="A database error occurred while processing your request. Please try again."), 500

    with app.app_context():
        seed_database()

    return app


app = create_app()


if __name__ == "__main__":
    debug_mode = os.environ.get("FLASK_DEBUG", "0") == "1"
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="127.0.0.1", port=port, debug=debug_mode)
