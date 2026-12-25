from db import get_pg_connection, matching_rules

RULES_BY_NAME = {
    "straight": ["Classic Scissor Cut", "French Crop", "Pompadour", "Low Taper", "Buzz Cut", "Textured Crop"],
    "wavy":     ["Textured Crop", "Classic Scissor Cut", "Low Taper", "Skin Fade", "Pompadour"],
    "curly":    ["Layered Curls Cut", "Textured Crop", "Skin Fade", "Low Taper"],
    "coily":    ["Afro Shape-Up", "Cornrows", "Skin Fade", "Buzz Cut", "Low Taper"],
}

conn = get_pg_connection()
cur = conn.cursor()
rules = {}
for hair_type, names in RULES_BY_NAME.items():
    cur.execute("SELECT id FROM services WHERE name = ANY(%s)", (names,))
    rules[hair_type] = [r[0] for r in cur.fetchall()]
conn.close()

matching_rules.delete_many({})
matching_rules.insert_one(dict(rules))
print({k: len(v) for k, v in rules.items()})
