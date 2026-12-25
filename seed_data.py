"""
seed_data.py - fills CutConnect with fake data for development.

Creates: 10 shops, 10 services, 20 barber users, 20 barbers,
barber_services links, availability rows, and 20 barber profiles in MongoDB.
"""
import random
import sys
from datetime import time

from db import get_pg_connection, mongo_db

# ---------------- settings ----------------
# Your schema ties each service to ONE shop (services.shop_id).
# False -> the 10 services are spread one per shop (exactly 10 rows).
# True  -> every shop offers all 10 styles (100 rows), which makes the app more useful.
OFFER_ALL_STYLES_AT_EVERY_SHOP = True

BARBER_PROFILES = mongo_db["barber_profile"]   # rename if your Atlas collection differs

random.seed(42)  # same data every run

# ---------------- fake data ----------------
# (name, address, latitude, longitude) - approximate Bournemouth-area coordinates
SHOPS = [
    ("The Fade Room",        "14 Old Christchurch Road, Bournemouth BH1 1LG", 50.7200, -1.8790),
    ("Sharp & Co.",          "62 Seamoor Road, Westbourne, Bournemouth BH4 9AZ", 50.7240, -1.9060),
    ("Seaside Cuts",         "9 Christchurch Road, Boscombe, Bournemouth BH1 4AP", 50.7230, -1.8403),
    ("Kings Barbers",        "27 Wimborne Road, Winton, Bournemouth BH9 2AA", 50.7405, -1.8782),
    ("Crown & Clippers",     "5 Commercial Road, Poole BH14 0JW", 50.7150, -1.9872),
    ("Southbourne Shears",   "103 Southbourne Grove, Bournemouth BH6 3QT", 50.7240, -1.7900),
    ("Charminster Cuts",     "31 Charminster Road, Bournemouth BH8 8UE", 50.7378, -1.8650),
    ("The Gentlemen's Chair","18 High Street, Christchurch BH23 1AB", 50.7360, -1.7810),
    ("Kinson Kutz",          "44 Wimborne Road, Kinson, Bournemouth BH10 7BH", 50.7600, -1.9100),
    ("Ferndown Fades",       "7 Victoria Road, Ferndown BH22 9HZ", 50.8060, -1.9000),
]

# (name, price in GBP, duration in minutes)
SERVICES = [
    ("Skin Fade",          22.00, 45),
    ("Low Taper",          20.00, 40),
    ("Buzz Cut",           12.00, 20),
    ("Classic Scissor Cut",18.00, 35),
    ("Textured Crop",      20.00, 40),
    ("French Crop",        20.00, 35),
    ("Pompadour",          25.00, 50),
    ("Afro Shape-Up",      18.00, 30),
    ("Cornrows",           45.00, 120),
    ("Layered Curls Cut",  28.00, 55),
]

# (first name, last name) - two barbers per shop, in shop order
BARBER_NAMES = [
    ("Marcus", "Reid"), ("Daniel", "Okafor"),
    ("Liam", "Turner"), ("Aisha", "Khan"),
    ("Tyrone", "Banks"), ("Sophie", "Walsh"),
    ("Jamal", "Clarke"), ("Elena", "Costa"),
    ("Callum", "Murray"), ("Priya", "Patel"),
    ("Joshua", "Adeyemi"), ("Harriet", "Cole"),
    ("Omar", "Haddad"), ("Ben", "Fraser"),
    ("Kwame", "Mensah"), ("Lucy", "Barnes"),
    ("Mateo", "Silva"), ("Zara", "Ahmed"),
    ("Ryan", "Doyle"), ("Chloe", "Bennett"),
]

HAIR_TYPES = ["straight", "wavy", "curly", "coily"]
SHIFTS = [(time(9, 0), time(17, 0)), (time(10, 0), time(18, 0)), (time(8, 30), time(16, 30))]


def reset(conn):
    if input("This deletes shops, services, barbers, bookings and seeded users. Type yes: ") != "yes":
        sys.exit("Cancelled.")
    with conn.cursor() as cur:
        cur.execute("""TRUNCATE bookings, availability, barber_services, barbers, services, shops
                       RESTART IDENTITY CASCADE""")
        cur.execute("DELETE FROM users WHERE google_id LIKE 'seed-%'")
    conn.commit()
    BARBER_PROFILES.delete_many({})
    print("Reset done.")


def seed_sql(conn):
    """Returns [(barber_id, first, shop_name), ...] for the Mongo step."""
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM shops")
        if cur.fetchone()[0]:
            sys.exit("shops already has rows. Run: python seed_data.py --reset")

        # 1. shops
        shop_ids = []
        for name, address, lat, lng in SHOPS:
            cur.execute(
                "INSERT INTO shops (name, address, latitude, longitude) "
                "VALUES (%s, %s, %s, %s) RETURNING id",
                (name, address, lat, lng),
            )
            shop_ids.append(cur.fetchone()[0])

        # 2. services
        services_by_shop = {sid: [] for sid in shop_ids}
        if OFFER_ALL_STYLES_AT_EVERY_SHOP:
            pairs = [(sid, s) for sid in shop_ids for s in SERVICES]
        else:
            pairs = list(zip(shop_ids, SERVICES))
        for sid, (name, price, duration) in pairs:
            cur.execute(
                "INSERT INTO services (shop_id, name, price, duration) "
                "VALUES (%s, %s, %s, %s) RETURNING id",
                (sid, name, price, duration),
            )
            services_by_shop[sid].append(cur.fetchone()[0])

        # 3. barbers (user + barber row + services + availability)
        barbers = []
        for i, (first, last) in enumerate(BARBER_NAMES):
            shop_index = i // 2
            shop_id = shop_ids[shop_index]

            cur.execute(
                "INSERT INTO users (email, name, role, google_id) VALUES (%s, %s, 'barber', %s) RETURNING id",
                (f"{first}.{last}@example.com".lower(), f"{first} {last}", f"seed-barber-{i + 1:02d}"),
            )
            user_id = cur.fetchone()[0]

            cur.execute(
                "INSERT INTO barbers (user_id, shop_id) VALUES (%s, %s) RETURNING id",
                (user_id, shop_id),
            )
            barber_id = cur.fetchone()[0]

            for service_id in services_by_shop[shop_id]:
                cur.execute(
                    "INSERT INTO barber_services (barber_id, service_id) VALUES (%s, %s)",
                    (barber_id, service_id),
                )

            # weekday: 0 = Monday ... 6 = Sunday
            days = sorted(random.sample(range(7), random.choice([4, 5, 5, 6])))
            start, end = random.choice(SHIFTS)
            for day in days:
                cur.execute(
                    'INSERT INTO availability (barber_id, weekday, "start", "end") '
                    "VALUES (%s, %s, %s, %s)",
                    (barber_id, day, start, end),
                )

            barbers.append((barber_id, first, SHOPS[shop_index][0]))
    conn.commit()
    return barbers


def seed_mongo(barbers):
    docs = []
    for barber_id, first, shop_name in barbers:
        specialisms = random.sample(HAIR_TYPES, random.randint(1, 3))
        years = random.randint(2, 15)
        docs.append({
            "_id": barber_id,                       # = barbers.id
            "specialisms": specialisms,             # hair types, to match hair_profiles.hair_type
            "gallery": [f"https://picsum.photos/seed/barber{barber_id}-{n}/600/600" for n in (1, 2, 3)],
            "bio": (f"{first} has {years} years of experience and works at {shop_name}. "
                    f"Specialises in {', '.join(specialisms)} hair."),
        })
    BARBER_PROFILES.insert_many(docs)


if __name__ == "__main__":
    connection = get_pg_connection()
    try:
        if "--reset" in sys.argv:
            reset(connection)
        created = seed_sql(connection)
        seed_mongo(created)
        print(f"Done: {len(SHOPS)} shops, {len(created)} barbers, "
              f"{len(created)} barber profiles seeded.")
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()