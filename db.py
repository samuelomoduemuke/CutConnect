import os
from dotenv import load_dotenv
import psycopg2
from pymongo import MongoClient
from datetime import date, datetime, time, timedelta
import psycopg2.errors

load_dotenv(override=True)


# Connection strings
POSTGRES_URL = os.environ["DATABASE_URL"] # Neon connection string
MONGO_URL = os.environ["MONGODB_URL"] # MongoDB Atlas connection string

mongo_client = MongoClient(MONGO_URL)
mongo_db = mongo_client["CutConnect_NoSQL"]
hair_profiles = mongo_db["hair_profiles"]
matching_rules = mongo_db["matching_rules"] # contains how a user is matched to a shop/barber

def get_profile(user_id):
    """Return the user's hair profile, or None if they haven't filled it in."""
    return hair_profiles.find_one({"_id": user_id})

def save_hair_profile(user_id, profile):
    """Create the profile the first time, update it on later edits."""
    hair_profiles.update_one({"_id": user_id}, {"$set": profile}, upsert=True)

def get_pg_connection():
    return psycopg2.connect(POSTGRES_URL)


def get_or_create_user(google_id, email, name=None):
    """
    Find the user by Firebase uid (stored in google_id).
    If they don't exist, create them. Returns the user's integer ID.
    """
    conn = get_pg_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE google_id = %s", (google_id,))
            row = cur.fetchone()
            if row:
                return row[0]

            cur.execute(
                """
                INSERT INTO users (email, name, role, google_id)
                VALUES (%s, %s, %s, %s)
                RETURNING id
                """,
                (email, name, "customer", google_id),
            )
            user_id = cur.fetchone()[0]
        conn.commit()
        return user_id
    finally:
        conn.close()


def get_user_id(google_id):
    """Look up the integer ID from a Firebase uid. Returns None if not found."""
    conn = get_pg_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE google_id = %s", (google_id,))
            row = cur.fetchone()
            return row[0] if row else None
    finally:
        conn.close()


def has_hair_profile(user_id):
    """True if a hair_profile document exists with _id == user_id."""
    return hair_profiles.find_one({"_id": user_id}, {"_id": 1}) is not None


def get_matching_shops(user_id, use_specialisms=False):
    """Shops with at least one barber who offers a service suited to the user's hair type."""
    profile = get_profile(user_id)
    if not profile:
        return []

    hair_type = profile.get("hair_type")
    rules = matching_rules.find_one({}) or {}      # one document: {straight: [...], wavy: [...], ...}
    service_ids = rules.get(hair_type, [])
    if not service_ids:
        return []

    query = """
        SELECT DISTINCT s.id, s.name, s.address, s.latitude, s.longitude
        FROM shops s
        JOIN barbers b          ON b.shop_id = s.id
        JOIN barber_services bs ON bs.barber_id = b.id
        WHERE bs.service_id = ANY(%s)
    """
    params = [service_ids]

    # only count barbers whose profile lists this hair type as a specialism
    if use_specialisms:
        barber_ids = [d["_id"] for d in
                      mongo_db["barber_profile"].find({"specialisms": hair_type}, {"_id": 1})]
        if not barber_ids:
            return []
        query += " AND b.id = ANY(%s)"
        params.append(barber_ids)

    query += " ORDER BY s.name"

    conn = get_pg_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(query, params)
            rows = cur.fetchall()
    finally:
        conn.close()

    return [
        {"id": r[0], "name": r[1], "address": r[2], "latitude": r[3], "longitude": r[4]}
        for r in rows
    ]

def get_shops_by_ids(shop_ids):
    conn = get_pg_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, latitude, longitude FROM shops "
                "WHERE id = ANY(%s) AND latitude IS NOT NULL AND longitude IS NOT NULL",
                (shop_ids,),
            )
            return [{"id": r[0], "latitude": float(r[1]), "longitude": float(r[2])}
                    for r in cur.fetchall()]
    finally:
        conn.close()

# ---------------- booking ----------------

SLOT_MINUTES = 30 # gap between bookable start times
MAX_DAYS_AHEAD = 28 # how far ahead a user can book
barber_profiles = mongo_db["barber_profile"]


def get_shop(shop_id):
    conn = get_pg_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, name, address FROM shops WHERE id = %s", (shop_id,))
            row = cur.fetchone()
            return {"id": row[0], "name": row[1], "address": row[2]} if row else None
    finally:
        conn.close()


def get_shop_barbers(shop_id, hair_type=None):
    """Barbers at this shop, with bio/specialisms from MongoDB."""
    conn = get_pg_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT b.id, COALESCE(u.name, split_part(u.email, '@', 1))
                FROM barbers b
                JOIN users u ON u.id = b.user_id
                WHERE b.shop_id = %s
                ORDER BY b.id
            """, (shop_id,))
            rows = cur.fetchall()
    finally:
        conn.close()

    profiles = {d["_id"]: d for d in
                barber_profiles.find({"_id": {"$in": [r[0] for r in rows]}})}

    barbers = []
    for barber_id, name in rows:
        p = profiles.get(barber_id, {})
        specialisms = p.get("specialisms", [])
        barbers.append({
            "id": barber_id,
            "name": name,
            "bio": p.get("bio", ""),
            "specialisms": specialisms,
            "matches": bool(hair_type) and hair_type in specialisms,
        })
    return barbers


def get_shop_services(shop_id):
    """Services at this shop, each with the list of barber ids who offer it."""
    conn = get_pg_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT s.id, s.name, s.price, s.duration,
                       COALESCE(array_agg(bs.barber_id ORDER BY bs.barber_id)
                                FILTER (WHERE bs.barber_id IS NOT NULL), '{}')
                FROM services s
                LEFT JOIN barber_services bs ON bs.service_id = s.id
                WHERE s.shop_id = %s
                GROUP BY s.id
                ORDER BY s.name
            """, (shop_id,))
            return [{"id": r[0], "name": r[1], "price": float(r[2]),
                     "duration": r[3], "barber_ids": list(r[4])}
                    for r in cur.fetchall()]
    finally:
        conn.close()


def _service_duration(cur, shop_id, barber_id, service_id):
    """Duration in minutes if this barber works at this shop AND offers this service, else None."""
    cur.execute("""
        SELECT s.duration
        FROM services s
        JOIN barber_services bs ON bs.service_id = s.id
        JOIN barbers b ON b.id = bs.barber_id
        WHERE s.id = %s AND b.id = %s AND s.shop_id = %s AND b.shop_id = %s
    """, (service_id, barber_id, shop_id, shop_id))
    row = cur.fetchone()
    return int(row[0]) if row else None


def get_free_slots(shop_id, barber_id, service_id, day, exclude_booking_id=None):
    """List of free start times like ['09:00', '09:30'], or None if the ids don't match up."""
    today = date.today()
    conn = get_pg_connection()
    try:
        with conn.cursor() as cur:
            duration = _service_duration(cur, shop_id, barber_id, service_id)
            if duration is None:
                return None
            if day < today or day > today + timedelta(days=MAX_DAYS_AHEAD):
                return []

            # weekday: 0 = Monday ... 6 = Sunday (same as the seed data)
            cur.execute('SELECT "start", "end" FROM availability '
                        'WHERE barber_id = %s AND weekday = %s',
                        (barber_id, day.weekday()))
            shift = cur.fetchone()
            if shift is None:
                return []

            day_start = datetime.combine(day, time.min)
            cur.execute("""
                SELECT start_time, end_time FROM bookings
                WHERE barber_id = %s AND status <> 'cancelled'
                  AND start_time < %s AND end_time > %s
                  AND (%s::int IS NULL OR id <> %s::int)
            """, (barber_id, day_start + timedelta(days=1), day_start,
                  exclude_booking_id, exclude_booking_id))
            booked = cur.fetchall()
    finally:
        conn.close()

    shift_start = datetime.combine(day, shift[0])
    shift_end = datetime.combine(day, shift[1])
    length = timedelta(minutes=duration)
    now = datetime.now()

    slots = []
    t = shift_start
    while t + length <= shift_end:
        end = t + length
        overlaps = any(t < b_end and end > b_start for b_start, b_end in booked)
        if t > now and not overlaps:
            slots.append(t.strftime("%H:%M"))
        t += timedelta(minutes=SLOT_MINUTES)
    return slots


def create_booking(customer_id, shop_id, barber_id, service_id, start):
    """Re-checks everything, then saves. Returns (booking_id, None) or (None, error message)."""
    if start <= datetime.now():
        return None, "Please choose a time in the future."
    if start.date() > date.today() + timedelta(days=MAX_DAYS_AHEAD):
        return None, "That date is too far ahead."

    conn = get_pg_connection()
    try:
        with conn.cursor() as cur:
            # locks this barber's row until we commit, so two people can't book at the same moment
            cur.execute("SELECT id FROM barbers WHERE id = %s AND shop_id = %s FOR UPDATE",
                        (barber_id, shop_id))
            if cur.fetchone() is None:
                return None, "That barber doesn't work at this shop."

            duration = _service_duration(cur, shop_id, barber_id, service_id)
            if duration is None:
                return None, "That barber doesn't offer this service."
            end = start + timedelta(minutes=duration)   # the user never sends end_time

            cur.execute('SELECT "start", "end" FROM availability '
                        'WHERE barber_id = %s AND weekday = %s',
                        (barber_id, start.weekday()))
            shift = cur.fetchone()
            if (shift is None or end.date() != start.date()
                    or start.time() < shift[0] or end.time() > shift[1]):
                return None, "The barber isn't working at that time."

            minutes_in = (datetime.combine(start.date(), start.time())
                          - datetime.combine(start.date(), shift[0])).total_seconds() / 60
            if minutes_in % SLOT_MINUTES != 0:
                return None, "Please choose one of the listed times."

            cur.execute("""
                SELECT 1 FROM bookings
                WHERE barber_id = %s AND status <> 'cancelled'
                  AND start_time < %s AND end_time > %s
                LIMIT 1
            """, (barber_id, end, start))
            if cur.fetchone():
                return None, "Sorry, that time has just been taken. Please pick another."

            cur.execute("""
                INSERT INTO bookings (customer_id, barber_id, service_id, start_time, end_time, status)
                VALUES (%s, %s, %s, %s, %s, 'upcoming')
                RETURNING id
            """, (customer_id, barber_id, service_id, start, end))
            booking_id = cur.fetchone()[0]
        conn.commit()
        return booking_id, None
    except psycopg2.errors.UniqueViolation:
        conn.rollback()
        return None, "Sorry, that time has just been taken. Please pick another."
    finally:
        conn.close()


def get_user_bookings(user_id, limit=3):
    """For the My Bookings box. Upcoming first (soonest first), then past ones (newest first)."""
    conn = get_pg_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT b.start_time, b.status, sv.name, sh.name
                FROM bookings b
                JOIN services sv ON sv.id = b.service_id
                JOIN barbers br  ON br.id = b.barber_id
                JOIN shops sh    ON sh.id = br.shop_id
                WHERE b.customer_id = %s AND b.status <> 'cancelled'
            """, (user_id,))
            rows = cur.fetchall()
    finally:
        conn.close()

    now = datetime.now()
    items = [{
        "start": r[0],
        "when": r[0].strftime("%a %d %b, %H:%M"),
        "service": r[2],
        "shop": r[3],
        "status": "upcoming" if r[1] == "upcoming" and r[0] > now else "completed",
    } for r in rows]

    upcoming = sorted((i for i in items if i["status"] == "upcoming"), key=lambda i: i["start"])
    past = sorted((i for i in items if i["status"] != "upcoming"), key=lambda i: i["start"], reverse=True)
    return (upcoming + past)[:limit]


def get_all_user_bookings(user_id):
    """Every booking for this customer: upcoming first (soonest first), then the rest (newest first)."""
    conn = get_pg_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT b.id, b.start_time, b.end_time, b.status,
                       sv.name, sv.price,
                       COALESCE(u.name, split_part(u.email, '@', 1)),
                       sh.name, sh.address
                FROM bookings b
                JOIN services sv ON sv.id = b.service_id
                JOIN barbers br  ON br.id = b.barber_id
                JOIN users u     ON u.id = br.user_id
                JOIN shops sh    ON sh.id = br.shop_id
                WHERE b.customer_id = %s
            """, (user_id,))
            rows = cur.fetchall()
    finally:
        conn.close()

    now = datetime.now()
    items = []
    for (booking_id, start, end, status, service, price, barber, shop, address) in rows:
        if status == "cancelled":
            state, label = "cancelled", "Cancelled"
        elif status == "upcoming" and start > now:
            state, label = "upcoming", "Upcoming"
        else:
            state, label = "completed", "Completed"

        items.append({
            "id": booking_id,
            "start": start,
            "date": start.strftime("%a %d %b %Y"),
            "time": f"{start.strftime('%H:%M')} - {end.strftime('%H:%M')}",
            "service": service,
            "price": float(price),
            "barber": barber,
            "shop": shop,
            "address": address,
            "status": state,
            "status_label": label,
        })

    upcoming = sorted((i for i in items if i["status"] == "upcoming"), key=lambda i: i["start"])
    rest = sorted((i for i in items if i["status"] != "upcoming"), key=lambda i: i["start"], reverse=True)
    return upcoming + rest

# ---------------- edit/cancel a booking ----------------

def get_booking(booking_id, customer_id):
    """One booking, only if it belongs to this customer. Otherwise None."""
    conn = get_pg_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT b.id, b.start_time, b.end_time, b.status,
                       sv.id, sv.name, sv.price,
                       br.id, COALESCE(u.name, split_part(u.email, '@', 1)),
                       sh.id, sh.name, sh.address
                FROM bookings b
                JOIN services sv ON sv.id = b.service_id
                JOIN barbers br  ON br.id = b.barber_id
                JOIN users u     ON u.id = br.user_id
                JOIN shops sh    ON sh.id = br.shop_id
                WHERE b.id = %s AND b.customer_id = %s
            """, (booking_id, customer_id))
            r = cur.fetchone()
    finally:
        conn.close()

    if r is None:
        return None
    return {
        "id": r[0],
        "date": r[1].strftime("%a %d %b %Y"),
        "time": f"{r[1].strftime('%H:%M')} - {r[2].strftime('%H:%M')}",
        "editable": r[3] == "upcoming" and r[1] > datetime.now(),
        "service_id": r[4], "service": r[5], "price": float(r[6]),
        "barber_id": r[7], "barber": r[8],
        "shop_id": r[9], "shop": r[10], "address": r[11],
    }


def cancel_booking(booking_id, customer_id):
    """Marks an upcoming booking as cancelled (the row is kept). True if it worked."""
    conn = get_pg_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE bookings SET status = 'cancelled'
                WHERE id = %s AND customer_id = %s
                  AND status = 'upcoming' AND start_time > %s
                RETURNING id
            """, (booking_id, customer_id, datetime.now()))
            done = cur.fetchone() is not None
        conn.commit()
        return done
    finally:
        conn.close()


def _validate_slot(cur, barber_id, duration, start, exclude_booking_id=None):
    """Returns (end, None) if the slot is valid and free, else (None, error message)."""
    if start <= datetime.now():
        return None, "Please choose a time in the future."
    if start.date() > date.today() + timedelta(days=MAX_DAYS_AHEAD):
        return None, "That date is too far ahead."

    end = start + timedelta(minutes=duration)

    cur.execute('SELECT "start", "end" FROM availability '
                'WHERE barber_id = %s AND weekday = %s', (barber_id, start.weekday()))
    shift = cur.fetchone()
    if (shift is None or end.date() != start.date()
            or start.time() < shift[0] or end.time() > shift[1]):
        return None, "The barber isn't working at that time."

    minutes_in = (start - datetime.combine(start.date(), shift[0])).total_seconds() / 60
    if minutes_in % SLOT_MINUTES != 0:
        return None, "Please choose one of the listed times."

    cur.execute("""
        SELECT 1 FROM bookings
        WHERE barber_id = %s AND status <> 'cancelled'
          AND start_time < %s AND end_time > %s
          AND (%s::int IS NULL OR id <> %s::int)
        LIMIT 1
    """, (barber_id, end, start, exclude_booking_id, exclude_booking_id))
    if cur.fetchone():
        return None, "Sorry, that time has just been taken. Please pick another."
    return end, None


def reschedule_booking(booking_id, customer_id, new_start):
    """Moves an upcoming booking to a new start time. Returns None if OK, else an error message."""
    conn = get_pg_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT barber_id, service_id, status, start_time
                FROM bookings WHERE id = %s AND customer_id = %s
                FOR UPDATE
            """, (booking_id, customer_id))
            row = cur.fetchone()
            if row is None:
                return "Booking not found."
            barber_id, service_id, status, old_start = row
            if status != "upcoming" or old_start <= datetime.now():
                return "Only upcoming bookings can be changed."

            cur.execute("SELECT id FROM barbers WHERE id = %s FOR UPDATE", (barber_id,))
            cur.execute("SELECT duration FROM services WHERE id = %s", (service_id,))
            duration = int(cur.fetchone()[0])

            end, error = _validate_slot(cur, barber_id, duration, new_start, booking_id)
            if error:
                return error

            cur.execute("UPDATE bookings SET start_time = %s, end_time = %s WHERE id = %s",
                        (new_start, end, booking_id))
        conn.commit()
        return None
    except psycopg2.errors.UniqueViolation:
        conn.rollback()
        return "Sorry, that time has just been taken. Please pick another."
    finally:
        conn.close()


