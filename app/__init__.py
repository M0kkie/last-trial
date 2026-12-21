from flask import Flask, request

from app.config import Config
from app.extensions import db, login_manager, socketio


def create_app(config_class=Config):
    app = Flask(
        __name__,
        template_folder="../templates",
        static_folder="../static",
    )
    app.config.from_object(config_class)

    db.init_app(app)
    login_manager.init_app(app)

    redis_url = app.config.get("REDIS_URL") or None
    socketio.init_app(
        app,
        async_mode=app.config.get("SOCKETIO_ASYNC_MODE", "threading"),
        message_queue=redis_url,
        cors_allowed_origins="*",
        manage_session=False,
    )

    from app.models import User  # noqa: F401

    @login_manager.user_loader
    def load_user(user_id: str):
        return db.session.get(User, int(user_id))

    @app.context_processor
    def inject_user():
        from flask_login import current_user

        return {
            "user": current_user,
            "game_version": app.config.get("GAME_VERSION", "0.2.0-island"),
        }

    from app.routes import bp as main_bp

    app.register_blueprint(main_bp)

    from app.realtime import notify_room_state, register_socketio_handlers

    register_socketio_handlers()

    @app.after_request
    def _after(response):
        if request.path.startswith("/static/"):
            response.headers["Cache-Control"] = "public, max-age=86400, immutable"
        if request.method == "POST" and request.path.startswith("/api/rooms/"):
            parts = request.path.split("/")
            if len(parts) >= 4 and parts[3].isdigit() and response.status_code < 400:
                try:
                    notify_room_state(int(parts[3]))
                except Exception:
                    pass
        return response

    with app.app_context():
        db.create_all()
        from sqlalchemy import inspect, text

        try:
            insp = inspect(db.engine)
            if "rooms" in insp.get_table_names():
                cols = {c["name"] for c in insp.get_columns("rooms")}
                if "team_score" not in cols:
                    db.session.execute(text("ALTER TABLE rooms ADD COLUMN team_score FLOAT"))
                    db.session.commit()
        except Exception:
            db.session.rollback()

    return app
