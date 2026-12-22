import os
from dotenv import load_dotenv
import psycopg2
from pymongo import MongoClient

load_dotenv()

# Connection strings
POSTGRES_URL = os.environ["DATABASE_URL"] # Neon connection string
MONGO_URL = os.environ["MONGODB_URL"] # MongoDB Atlas connection string

mongo_client = MongoClient(MONGO_URL)
mongo_db = mongo_client["CutConnect_NoSQL"]
hair_profiles = mongo_db["hair_profiles"]

def get_profile(user_id):
    """Return the user's hair profile, or None if they haven't filled it in."""
    return hair_profiles.find_one({"_id": user_id})

def save_hair_profile(user_id, profile):
    """Create the profile the first time, update it on later edits."""
    hair_profiles.update_one({"_id": user_id}, {"$set": profile}, upsert=True)

def get_pg_connection():
    return psycopg2.connect(POSTGRES_URL)


def get_or_create_user(google_id, email):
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
                INSERT INTO users (email, role, google_id)
                VALUES (%s, %s, %s)
                RETURNING id
                """,
                (email, "customer", google_id),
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