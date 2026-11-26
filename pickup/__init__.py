"""Safia Pre-order & Pickup – Flask application factory."""
import os

from flask import Flask

from .models import db


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    os.makedirs(app.instance_path, exist_ok=True)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev-only-change-me"),
        SQLALCHEMY_DATABASE_URI="sqlite:///" + os.path.join(app.instance_path, "pickup.sqlite"),
    )
    if test_config:
        app.config.update(test_config)
    db.init_app(app)

    from .routes import customer, display, staff
    app.register_blueprint(customer.bp)
    app.register_blueprint(staff.bp)
    app.register_blueprint(display.bp)

    @app.template_filter("uzs")
    def uzs(value: int) -> str:
        return f"{value:,}".replace(",", " ") + " UZS"

    return app
