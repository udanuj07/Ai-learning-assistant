from __future__ import annotations

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import login_required, login_user, logout_user

from ..extensions import db, login_manager
from ..models import User


auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


@login_manager.user_loader
def load_user(user_id: str):
    return User.query.get(int(user_id))


def _safe_email(value: str) -> str:
    return value.strip().lower()


@auth_bp.get("/login")
def login():
    return render_template("auth/login.html")


@auth_bp.post("/login")
def login_post():
    email = _safe_email(request.form.get("email", ""))
    password = request.form.get("password", "")

    if not email or not password:
        flash("Email and password are required.")
        return redirect(url_for("auth.login"))

    user = User.query.filter_by(email=email).first()
    if not user or not user.check_password(password):
        flash("Invalid credentials.")
        return redirect(url_for("auth.login"))

    login_user(user)
    return redirect(url_for("main.index"))


@auth_bp.get("/signup")
def signup():
    return render_template("auth/signup.html")


@auth_bp.post("/signup")
def signup_post():
    email = _safe_email(request.form.get("email", ""))
    password = request.form.get("password", "")

    if not email or "@" not in email:
        flash("Enter a valid email address.")
        return redirect(url_for("auth.signup"))

    if len(password) < 8:
        flash("Password must be at least 8 characters.")
        return redirect(url_for("auth.signup"))

    existing = User.query.filter_by(email=email).first()
    if existing:
        flash("Account already exists. Please log in.")
        return redirect(url_for("auth.login"))

    user = User(email=email)
    user.set_password(password)

    try:
        db.session.add(user)
        db.session.commit()
    except Exception:
        db.session.rollback()
        flash("Signup failed. Please try again.")
        return redirect(url_for("auth.signup"))

    login_user(user)
    return redirect(url_for("main.index"))


@auth_bp.get("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("main.index"))
