import secrets
import sqlite3
from urllib.parse import urlsplit

from flask import jsonify, request


CATEGORIES = ("hvac", "appliance", "plumbing", "electrical", "exterior", "other")
FIELD_LIMITS = {
    "name": 120, "category": 16, "location": 120, "model": 120, "serial": 120,
    "filter_size": 120, "manual_url": 500, "warranty": 240, "service_provider": 160,
    "service_contact": 160, "notes": 1000,
}
EXAMPLES = (
    ("hvac-main", "Central HVAC & Heat Pump", "hvac", "Utility closet", "Example HX-4000", "EX-0000-0001",
     "Example 20x25x4 MERV 11", "https://example.com/manuals/hvac", "Example 10-year parts warranty",
     "Example Heating & Cooling", "+1 (202) 555-0191", "Example placeholder — replace with your actual unit details."),
    ("water-heater", "Water Heater", "plumbing", "Basement", "Example WH-50", "EX-0000-0002",
     "", "https://example.com/manuals/water-heater", "Example 6-year tank warranty",
     "Example Plumbing Co.", "+1 (202) 555-0192", "Example placeholder — flush tank annually and note shutoff valve location."),
    ("kitchen-fridge", "Kitchen Refrigerator", "appliance", "Kitchen", "Example RF-360", "EX-0000-0003",
     "Example Water Filter WF-2", "https://example.com/manuals/fridge", "Example 2-year appliance warranty",
     "Example Appliance Repair", "+1 (202) 555-0193", "Example placeholder — replace water filter every 6 months."),
)


def init_systems_db(db):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'systems'").fetchone():
        return
    db.execute("""CREATE TABLE systems (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL,
        location TEXT NOT NULL DEFAULT '', model TEXT NOT NULL DEFAULT '', serial TEXT NOT NULL DEFAULT '',
        filter_size TEXT NOT NULL DEFAULT '', manual_url TEXT NOT NULL DEFAULT '', warranty TEXT NOT NULL DEFAULT '',
        service_provider TEXT NOT NULL DEFAULT '', service_contact TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT ''
    )""")
    db.executemany(f"INSERT INTO systems (id, {', '.join(FIELD_LIMITS)}) VALUES ({', '.join('?' for _ in range(len(FIELD_LIMITS) + 1))})",
                   EXAMPLES)
    db.execute("""UPDATE tasks SET system_id = 'hvac-main'
                  WHERE id = 'filter' AND system_id = '' AND title = 'Check the HVAC filter'
                  AND detail = 'Example task · Replace as needed'""")


def validate_system(body, creating=False):
    if not isinstance(body, dict) or not body or body.keys() - FIELD_LIMITS.keys():
        raise ValueError("Use only supported system fields.")
    for field, value in body.items():
        if not isinstance(value, str) or len(value) > FIELD_LIMITS[field]:
            raise ValueError(f"{field.replace('_', ' ').capitalize()} must be text up to {FIELD_LIMITS[field]} characters.")
    fields = {field: value.strip() for field, value in body.items()}
    if (creating or "name" in fields) and not fields.get("name"):
        raise ValueError("Enter a name for the system.")
    if fields.get("category", "other") not in CATEGORIES:
        raise ValueError("Choose a valid system category.")
    manual = fields.get("manual_url", "")
    if manual:
        try:
            valid_url = manual.startswith(("http://", "https://")) and bool(urlsplit(manual).hostname)
        except ValueError:
            valid_url = False
        if not valid_url:
            raise ValueError("Enter a manual link that starts with http:// or https://.")
    if creating:
        fields.setdefault("category", "other")
    return fields


def register_systems_routes(app, database, owner_only):
    @app.get("/api/systems")
    @owner_only
    def list_systems():
        with sqlite3.connect(database) as db:
            db.row_factory = sqlite3.Row
            return jsonify(systems=[dict(row) for row in db.execute("SELECT * FROM systems ORDER BY name COLLATE NOCASE, id")])

    @app.post("/api/systems")
    @owner_only
    def add_system():
        try:
            fields = validate_system(request.get_json(), creating=True)
        except ValueError as error:
            return jsonify(error=str(error)), 400
        system_id = secrets.token_urlsafe(12)
        with sqlite3.connect(database) as db:
            db.row_factory = sqlite3.Row
            db.execute(f"INSERT INTO systems (id, {', '.join(fields)}) VALUES (?, {', '.join('?' for _ in fields)})",
                       (system_id, *fields.values()))
            system = db.execute("SELECT * FROM systems WHERE id = ?", (system_id,)).fetchone()
        return jsonify(id=system_id, system=dict(system)), 201

    @app.patch("/api/systems/<system_id>")
    @owner_only
    def update_system(system_id):
        try:
            fields = validate_system(request.get_json())
        except ValueError as error:
            return jsonify(error=str(error)), 400
        with sqlite3.connect(database) as db:
            db.row_factory = sqlite3.Row
            changed = db.execute(f"UPDATE systems SET {', '.join(field + ' = ?' for field in fields)} WHERE id = ?",
                                 (*fields.values(), system_id)).rowcount
            if not changed:
                return jsonify(error="System not found."), 404
            system = db.execute("SELECT * FROM systems WHERE id = ?", (system_id,)).fetchone()
        return jsonify(ok=True, system=dict(system))

    @app.delete("/api/systems/<system_id>")
    @owner_only
    def delete_system(system_id):
        with sqlite3.connect(database) as db:
            if not db.execute("DELETE FROM systems WHERE id = ?", (system_id,)).rowcount:
                return jsonify(error="System not found."), 404
            db.execute("UPDATE tasks SET system_id = '' WHERE system_id = ?", (system_id,))
        return jsonify(ok=True)
