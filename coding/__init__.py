from flask import Blueprint, current_app, session, redirect, url_for, flash

coding_bp = Blueprint(
    "coding",
    __name__,
    url_prefix="/coding",
    template_folder="../templates",
    static_folder="../static"
)

LOGIN_SESSION_KEY = "user_id"

def db_connection():
    factory = current_app.config.get("CODING_DB_CONNECTOR")
    if not callable(factory):
        raise RuntimeError("Set app.config['CODING_DB_CONNECTOR'] = get_db_connection")
    return factory()

def login_required_view(fn):
    from functools import wraps
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if LOGIN_SESSION_KEY not in session:
            flash("Please login first.", "warning")
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper

from . import routes
