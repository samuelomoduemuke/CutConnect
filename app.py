from datetime import timedelta
from functools import wraps
import hmac
import os
from pathlib import Path
import secrets
import time
import math
import requests

from datetime import date, datetime, timedelta
from flask import Flask, abort, g, jsonify, render_template, request, redirect
import firebase_admin
from firebase_admin import auth, credentials, exceptions

from db import (get_or_create_user, get_user_id, has_hair_profile,
                save_hair_profile, get_profile, get_matching_shops,
                get_shops_by_ids, get_shop, get_shop_barbers, get_shop_services,
                get_free_slots, create_booking, get_user_bookings, get_all_user_bookings, 
                get_booking, cancel_booking, reschedule_booking, MAX_DAYS_AHEAD)


app = Flask(__name__)

service_account_path = Path(__file__).resolve().parent / "serviceAccountKey.json"
firebase_admin.initialize_app(credentials.Certificate(str(service_account_path)))

SESSION_COOKIE = "firebase_session"
CSRF_COOKIE = "csrf_token"
SESSION_DURATION = timedelta(days=5)

COOKIE_SECURE = os.getenv("COOKIE_SECURE", "true").lower() not in {"false", "0", "no"}

# the only answers the server accepts (must match the <option> values in makeabooking.html)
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

def clear_session_cookie(response):
    response.delete_cookie(SESSION_COOKIE, path="/", secure=COOKIE_SECURE,
                           httponly=True, samesite="Lax")
    return response


def current_session():
    """Return the decoded session cookie, or None if there isn't a valid one."""
    cookie = request.cookies.get(SESSION_COOKIE)
    if not cookie:
        return None
    try:
        return auth.verify_session_cookie(cookie, check_revoked=True)
    except Exception:
        return None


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
            response = jsonify({"error": "Session invalid or expired"})
            response.status_code = 401
            return clear_session_cookie(response)
        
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
            return clear_session_cookie(redirect("/signin"))
        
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

# -------------------Google Maps API (Demo key)--------------------------- 
MAPS_API_KEY = os.getenv("GOOGLE_MAPS_API_KEY", "")
ROUTES_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
distance_cache = {}   # remembers results so it doesn't go over 100 daily usage


def haversine_miles(lat1, lng1, lat2, lng2):
    """Straight-line fallback if the Routes API can't be used."""
    r = 3958.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlat, dlng = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dlat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlng / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def distance_for(lat, lng, shop):
    key = (shop["id"], round(lat, 3), round(lng, 3))   # about 100 m precision
    if key in distance_cache:
        return distance_cache[key]

    try:
        resp = requests.post(
            ROUTES_URL,
            headers={
                "Content-Type": "application/json",
                "X-Goog-Api-Key": MAPS_API_KEY,
                "X-Goog-FieldMask": "routes.distanceMeters",
            },
            json={
                "origin": {"location": {"latLng": {"latitude": lat, "longitude": lng}}},
                "destination": {"location": {"latLng": {
                    "latitude": shop["latitude"], "longitude": shop["longitude"]}}},
                "travelMode": "DRIVE",
            },
            timeout=8,
        )
        resp.raise_for_status()
        route = resp.json()["routes"][0]
        result = {
            "miles": round(route["distanceMeters"] / 1609.344, 1),
            "approx": False,
        }
        distance_cache[key] = result           # only cache real road results
        return result
    except Exception:
        app.logger.exception("Routes API failed for shop %s", shop["id"])
        return {
            "miles": round(haversine_miles(lat, lng, shop["latitude"], shop["longitude"]), 1),
            "approx": True,
        }

#------------------------- confirmation email ---------------
EMAIL_FUNCTION_KEY = os.getenv("EMAIL_FUNCTION_KEY", "")
EMAIL_FUNCTION_URL = os.getenv("EMAIL_FUNCTION_URL", "")


def send_confirmation_email(to, name, booking):
    try:
        requests.post(
            EMAIL_FUNCTION_URL,
            json={
                "to": to,
                "name": name or "there",
                "shop": booking["shop"],
                "address": booking["address"],
                "barber": booking["barber"],
                "service": booking["service"],
                "price": f"{booking['price']:.2f}",
                "date": booking["date"],
                "time": booking["time"],
                "booking_id": booking["id"],
            },
            headers={"X-Api-Key": EMAIL_FUNCTION_KEY},
            timeout=15,
        )
    except Exception:
        pass


# ---------------- pages -------------------------

@app.get("/signin")
def signin():
    if current_session():          # already signed in
        return redirect("/")
    return render_template("signin.html")


@app.get("/")
@page_login_required
@profile_required
def home():
    user_id = get_user_id(g.uid)
    shops = get_matching_shops(user_id)[:2]
    bookings = get_user_bookings(user_id, limit=3)
    return render_template("home.html", shops=shops, bookings=bookings)


@app.get("/hairprofile")
@page_login_required
def hairprofile():
    return render_template("hairprofile.html")


@app.get("/bookings")
@page_login_required
@profile_required
def bookings():
    user_bookings = get_all_user_bookings(get_user_id(g.uid))
    return render_template("bookings.html", bookings=user_bookings)


@app.get("/book-barbers")
@page_login_required
@profile_required
def book_barbers():
    user_id = get_user_id(g.uid)
    shops = get_matching_shops(user_id)
    return render_template("book_barbers.html", shops=shops)


@app.get("/edit-profile")
@page_login_required
@profile_required
def edit_profile():
    user_id = get_user_id(g.uid)
    profile = get_profile(user_id) or {}   # the saved document from MongoDB
    return render_template("editProfile.html", profile=profile, options=OPTIONS)

@app.get("/make-a-booking/<int:shop_id>")
@page_login_required
@profile_required
def makeabooking(shop_id):
    shop = get_shop(shop_id)
    if shop is None:
        abort(404)

    profile = get_profile(get_user_id(g.uid)) or {}
    today = date.today()
    return render_template(
        "makeabooking.html",
        shop=shop,
        barbers=get_shop_barbers(shop_id, profile.get("hair_type")),
        services=get_shop_services(shop_id),
        min_date=today.isoformat(),
        max_date=(today + timedelta(days=MAX_DAYS_AHEAD)).isoformat(),
    )


@app.get("/bookings/<int:booking_id>/edit")
@page_login_required
@profile_required
def edit_booking(booking_id):
    booking = get_booking(booking_id, get_user_id(g.uid))
    if booking is None:
        abort(404)
    if not booking["editable"]:
        return redirect("/bookings")

    today = date.today()
    return render_template(
        "edit_booking.html",
        booking=booking,
        min_date=today.isoformat(),
        max_date=(today + timedelta(days=MAX_DAYS_AHEAD)).isoformat(),
    )


# ------------ API ----------------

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

    # Database step wrapped so a failure is logged and returns JSON, not HTML
    try:
        user_id = get_or_create_user(decoded["uid"], decoded.get("email"), decoded.get("name"))
        next_page = "/" if has_hair_profile(user_id) else "/hairprofile"
    except Exception:
        app.logger.exception("Database error during login")
        return jsonify({"error": "Database error"}), 500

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



# saves the hair profile form
@app.post("/api/hairprofile")
@login_required
def save_hairprofile():
    if not valid_csrf_token():
        return jsonify({"error": "Invalid CSRF token"}), 403

    clean, error = validate_profile(request.get_json(silent=True))
    if error:
        return jsonify({"error": error}), 400

    user_id = get_or_create_user(g.uid, g.firebase_user.get("email"), g.firebase_user.get("name"))
    save_hair_profile(user_id, clean)
    return jsonify({"nextPage": "/"})

@app.get("/api/me")
@login_required
def get_current_user():
    return jsonify({
        "message": "Authentication successful",
        "user": {
            "uid": g.uid,
            "name": g.firebase_user.get("name"),
            "email": g.firebase_user.get("email"),
            "picture": g.firebase_user.get("picture"),
        },
    })


@app.post("/api/session/logout")
def session_logout():
    if not valid_csrf_token():
        return jsonify({"error": "Invalid CSRF token"}), 403
    # logs out this browser only; it does not revoke other devices' sessions
    return clear_session_cookie(jsonify({"message": "Logged out"}))

@app.post("/api/distances")
@login_required
def api_distances():
    if not valid_csrf_token():
        return jsonify({"error": "Invalid CSRF token"}), 403

    data = request.get_json(silent=True) or {}
    try:
        lat = float(data["lat"])
        lng = float(data["lng"])
        shop_ids = [int(i) for i in data["shopIds"]]
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "Invalid request"}), 400

    if not (-90 <= lat <= 90 and -180 <= lng <= 180) or not 1 <= len(shop_ids) <= 10:
        return jsonify({"error": "Invalid request"}), 400

    shops = get_shops_by_ids(shop_ids)
    return jsonify({str(s["id"]): distance_for(lat, lng, s) for s in shops})

@app.get("/api/slots")
@login_required
def api_slots():
    try:
        shop_id = int(request.args["shop_id"])
        barber_id = int(request.args["barber_id"])
        service_id = int(request.args["service_id"])
        day = date.fromisoformat(request.args["date"])
        booking_id = request.args.get("booking_id")
        booking_id = int(booking_id) if booking_id else None
    except (KeyError, ValueError):
        return jsonify({"error": "Invalid request"}), 400

    # only ignore a booking that belongs to this user
    if booking_id is not None and get_booking(booking_id, get_user_id(g.uid)) is None:
        return jsonify({"error": "Booking not found"}), 404

    slots = get_free_slots(shop_id, barber_id, service_id, day, booking_id)
    if slots is None:
        return jsonify({"error": "Invalid barber or service"}), 400
    return jsonify({"slots": slots})


@app.post("/api/bookings")
@login_required
def api_create_booking():
    if not valid_csrf_token():
        return jsonify({"error": "Invalid CSRF token"}), 403

    data = request.get_json(silent=True) or {}
    try:
        shop_id = int(data["shop_id"])
        barber_id = int(data["barber_id"])
        service_id = int(data["service_id"])
        start = datetime.strptime(f'{data["date"]} {data["time"]}', "%Y-%m-%d %H:%M")
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "Please complete every step."}), 400

    # customer_id always comes from the signed-in session, never from the form
    customer_id = get_or_create_user(g.uid, g.firebase_user.get("email"),
                                     g.firebase_user.get("name"))

    booking_id, error = create_booking(customer_id, shop_id, barber_id, service_id, start)
    if error:
        return jsonify({"error": error}), 409

    send_confirmation_email(
        g.firebase_user.get("email"),
        g.firebase_user.get("name"),
        get_booking(booking_id, customer_id),
    )
    return jsonify({"bookingId": booking_id, "nextPage": "/"}), 201

@app.post("/api/bookings/<int:booking_id>/cancel")
@login_required
def api_cancel_booking(booking_id):
    if not valid_csrf_token():
        return jsonify({"error": "Invalid CSRF token"}), 403

    if not cancel_booking(booking_id, get_user_id(g.uid)):
        return jsonify({"error": "This booking can't be cancelled."}), 409
    return jsonify({"message": "Booking cancelled"})


@app.post("/api/bookings/<int:booking_id>/reschedule")
@login_required
def api_reschedule_booking(booking_id):
    if not valid_csrf_token():
        return jsonify({"error": "Invalid CSRF token"}), 403

    data = request.get_json(silent=True) or {}
    try:
        new_start = datetime.strptime(f'{data["date"]} {data["time"]}', "%Y-%m-%d %H:%M")
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "Please choose a date and time."}), 400

    error = reschedule_booking(booking_id, get_user_id(g.uid), new_start)
    if error:
        return jsonify({"error": error}), 409
    return jsonify({"nextPage": "/bookings"})




if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG") == "1")