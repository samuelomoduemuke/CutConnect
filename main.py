from flask import Flask
from db import get_connection
from flask import request
from flask import jsonify
from flask_sqlalchemy import SQLAlchemy
import os

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get("DATABASE_URL")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = {"pool_pre_ping": True}

db = SQLAlchemy(app)

# Describing the existing table

class User(db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=True)
    role = db.Column(db.String(20), nullable=False, default="customer")
    google_id = db.Column(db.String(128), unique=True, nullable=True)
    name = db.Column(db.String(255), nullable=False)

# CREATE: store a new user
user = User(email="samuel@gmail.com", google_id="firebase-uid-123", role="customer")
db.session.add(user)    # stage it
db.session.commit()     # write it to Neon (nothing is saved until this line)
print(user.id)          # the database has now given it an id

# READ: find a user
user = User.query.filter_by(google_id="firebase-uid-123").first()  # None if not found

# UPDATE: change a value, then commit
user.role = "barber"
db.session.commit()

# DELETE
db.session.delete(user)
db.session.commit()



@app.route("/sys-status/db", methods=["GET"])
def check_db_connection():
    """Returns information about the current database connection status."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            # retrieve the database name and user name for the active connection
            cur.execute("SELECT current_database(), current_user;")
            database_name, user_name = cur.fetchone()
            
        return jsonify({
            "database_name": database_name,
            "user_name": user_name
        })

if __name__ == "__main__":
    app.run(debug=True)


