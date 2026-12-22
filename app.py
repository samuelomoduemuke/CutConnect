from datetime import timedelta
from functools import wraps
import hmac
import os
from pathlib import Path
import secrets
import time

from flask import Flask, g, jsonify, render_template, request, redirect
import firebase_admin
from firebase_admin import auth, credentials, exceptions

from db import (get_or_create_user, get_user_id, has_hair_profile,
                save_hair_profile)


app = Flask(__name__)

service_account_path = Path(__file__).resolve().parent / "serviceAccountKey.json.json"
firebase_admin.initialize_app(credentials.Certificate(str(service_account_path)))

SESSION_COOKIE = "firebase_session"
CSRF_COOKIE = "csrf_token"
SESSION_DURATION = timedelta(days=5)

COOKIE_SECURE = os.getenv("COOKIE_SECURE", "true").lower() not in {"false", "0", "no"}

# the only answers the server accepts (must match the <option> values in the html)
OPTIONS = {
    "hair_type": ["straight", "wavy", "curly", "coily"],
    "hair_thickness": ["fine", "medium", "coarse"],
    "hair_density": ["low", "medium", "high"],
    "head_shape": ["oval", "round", "square", "heart", "diamond", "oblong", "triangle"],
}


@app.after_request
def disable_api_caching(response):
    if request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


def valid_csrf_token():
    sent = request.headers.get("X-CSRF-Token", "")
    saved = request.cookies.get(CSRF_COOKIE, "")
    return bool(sent and saved and hmac.compare_digest(sent, saved))


# checks the submitted form against OPTIONS
def validate_profile(data):
    if not isinstance(data, dict):
        return None, "Invalid request"
    clean = {}
    for field, allowed in OPTIONS.items():
        value = data.get(field)
        # isinstance blocks Mongo operator injection such as {"$ne": ""}
        if not isinstance(value, str) or value not in allowed:
            return None, f"Please choose a valid {field.replace('_', ' ')}"
        clean[field] = value
    return clean, None


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        cookie = request.cookies.get(SESSION_COOKIE)
        if not cookie:
            return jsonify({"error": "Authentication required"}), 401
        try:
            decoded = auth.verify_session_cookie(cookie, check_revoked=True)
        except (
            ValueError,
            auth.InvalidSessionCookieError,
            auth.ExpiredSessionCookieError,
            auth.RevokedSessionCookieError,
            auth.UserDisabledError,
        ):
            response = jsonify({"error": "Session invalid or expired"})
            response.status_code = 401
            response.delete_cookie(SESSION_COOKIE, path="/", secure=COOKIE_SECURE,
                                   httponly=True, samesite="Lax")
            return response
        except exceptions.FirebaseError:
            app.logger.exception("Firebase session verification failed")
            return jsonify({"error": "Authentication service unavailable"}), 503

        g.uid = decoded["uid"]
        g.firebase_user = decoded
        return view(*args, **kwargs)
    return wrapped


def page_login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        cookie = request.cookies.get(SESSION_COOKIE)
        if not cookie:
            return redirect("/signin")
        try:
            decoded = auth.verify_session_cookie(cookie, check_revoked=True)
        except Exception:
            response = redirect("/signin")
            response.delete_cookie(SESSION_COOKIE, path="/")
            return response
        g.uid = decoded["uid"]
        g.firebase_user = decoded
        return view(*args, **kwargs)
    return wrapped


# new users must fill in their hair profile before reaching a page
def profile_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user_id = get_user_id(g.uid)
        if user_id is None or not has_hair_profile(user_id):
            return redirect("/hairprofile")
        return view(*args, **kwargs)
    return wrapped


# ---------------- pages ----------------

@app.get("/signin")
def signin():
    return render_template("signin.html")


@app.get("/")
@page_login_required
@profile_required
def home():
    return render_template("home.html")


@app.get("/hairprofile")
@page_login_required
def hairprofile():
    return render_template("hairprofile.html")


@app.get("/bookings")
@page_login_required
@profile_required
def bookings():
    return render_template("bookings.html")


@app.get("/book-barbers")
@page_login_required
@profile_required
def book_barbers():
    return render_template("book_barbers.html")


# ---------------- API ----------------

@app.get("/api/csrf")
def csrf_token():
    token = request.cookies.get(CSRF_COOKIE) or secrets.token_urlsafe(32)
    response = jsonify({"csrfToken": token})
    response.set_cookie(CSRF_COOKIE, token,
                        max_age=int(SESSION_DURATION.total_seconds()),
                        httponly=True, secure=COOKIE_SECURE, samesite="Lax", path="/")
    return response


@app.post("/api/session/login")
def session_login():
    if not valid_csrf_token():
        return jsonify({"error": "Invalid CSRF token"}), 403
    
    payload = request.get_json(silent=True) or {}
    id_token = payload.get("idToken")
    if not isinstance(id_token, str) or not id_token:
        return jsonify({"error": "Missing Firebase ID token"}), 400


     # Confirm this is a valid, current Firebase ID token.
    try:
        decoded = auth.verify_id_token(id_token, check_revoked=True)
        
        # Refuse to turn a long-ago login into a new multi-day session.
        age = time.time() - decoded["auth_time"]
        if not 0 <= age < 5 * 60:
            return jsonify({"error": "Recent Google sign-in required"}), 401


        # The signed session cookie includes the authenticated user's UID.
        cookie = auth.create_session_cookie(id_token, expires_in=SESSION_DURATION)
 
        if isinstance(cookie, bytes):
            cookie = cookie.decode("utf-8")
            
    except (
        ValueError,
        KeyError,
        auth.InvalidIdTokenError,
        auth.ExpiredIdTokenError,
        auth.RevokedIdTokenError,
        auth.UserDisabledError,
    ):
        return jsonify({"error": "Invalid or expired Firebase ID token"}), 401
    except exceptions.FirebaseError:
        app.logger.exception("Could not create Firebase session")
        return jsonify({"error": "Authentication service unavailable"}), 503


    user_id = get_or_create_user(decoded["uid"], decoded.get("email"))
    next_page = "/" if has_hair_profile(user_id) else "/hairprofile"


    response = jsonify({
        "message": "Session created",
        "uid": decoded["uid"],
        "nextPage": next_page,
    })
    response.set_cookie(
        SESSION_COOKIE, cookie,
        max_age=int(SESSION_DURATION.total_seconds()),
        httponly=True, secure=COOKIE_SECURE, samesite="Lax", path="/"
    )
    return response



# NEW: saves the hair profile form
@app.post("/api/hairprofile")
@login_required
def save_hairprofile():
    if not valid_csrf_token():
        return jsonify({"error": "Invalid CSRF token"}), 403

    clean, error = validate_profile(request.get_json(silent=True))
    if error:
        return jsonify({"error": error}), 400

    user_id = get_or_create_user(g.uid, g.firebase_user.get("email"))
    save_hair_profile(user_id, clean)
    return jsonify({"nextPage": "/"})


# ... keep your /api/me and /api/session/logout routes as they are ...

if __name__ == "__main__":
    app.run(debug=True)