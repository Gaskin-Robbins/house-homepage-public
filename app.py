"""Local-first house homepage. Served by Waitress, not Flask's dev server."""
import hmac
import json
import os
import re
import secrets
import signal
import sqlite3
import threading
import time
from datetime import datetime, timedelta
from functools import wraps
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import Flask, jsonify, request, send_from_directory, session
from werkzeug.security import check_password_hash, generate_password_hash

from devices import MockDevices, load_device_inventory

ROOT = Path(__file__).parent
DEFAULT_PORT = 8765
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def config_path(filename):
    bundled = ROOT / "config"
    checkout = Path(os.environ.get("CHECKOUT_CONFIG_DIR") or bundled)
    private = os.environ.get("CONFIG_DIR")
    for directory in (Path(private).expanduser(), checkout) if private else (checkout,):
        candidate = directory / filename
        if candidate.exists():
            return candidate
    return bundled / filename.replace(".json", ".example.json")


def resolve_port(value=None):
    raw = os.environ.get("PORT") if value is None else value
    if raw is None:
        return DEFAULT_PORT
    if isinstance(raw, bool):
        raise ValueError("PORT must be a whole number from 1 to 65535.")
    text = str(raw).strip()
    if not text:
        return DEFAULT_PORT
    if not re.fullmatch(r"[0-9]+", text):
        raise ValueError("PORT must be a whole number from 1 to 65535.")
    port = int(text)
    if not 1 <= port <= 65535:
        raise ValueError("PORT must be a whole number from 1 to 65535.")
    return port


def load_house_guide(path):
    class GuideObject(dict):
        def __init__(self, pairs):
            super().__init__()
            self.duplicate_field = None
            for field, value in pairs:
                if field in self and self.duplicate_field is None:
                    self.duplicate_field = field
                self[field] = value

    try:
        house = json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=GuideObject)
    except json.JSONDecodeError as error:
        raise ValueError(f"Invalid JSON at line {error.lineno}, column {error.colno}.") from error
    except UnicodeDecodeError as error:
        raise ValueError("Save the file as UTF-8.") from error
    except OSError as error:
        raise ValueError("The file could not be read. Check that it exists and is readable.") from error

    def check_object(obj, path, strings, other=(), optional=()):
        if not isinstance(obj, dict):
            raise ValueError(f"{path} must be an object.")
        if obj.keys() - {*strings, *other, *optional}:
            raise ValueError(f"{path} contains an unsupported field.")
        if obj.duplicate_field is not None:
            raise ValueError(f"{path}.{obj.duplicate_field} appears more than once.")
        for field in strings:
            value = obj.get(field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{path}.{field} must be non-empty text.")

    check_object(house, "house", ("name", "tagline", "timezone", "welcome"),
                 ("demo_content", "pickup", "maintenance", "contacts"),
                 optional=("wifi", "house_rules", "address"))
    if "wifi" in house:
        check_object(house["wifi"], "wifi", ("instructions",), optional=("network",))
        if not isinstance(house["wifi"].get("network", ""), str):
            raise ValueError("wifi.network must be text.")
    if "address" in house and not isinstance(house["address"], str):
        raise ValueError("address must be text.")
    if type(house.get("demo_content")) is not bool:
        raise ValueError("demo_content must be true or false.")
    try:
        timezone = ZoneInfo(house["timezone"])
    except (ValueError, ZoneInfoNotFoundError) as error:
        raise ValueError("timezone must be an IANA timezone, such as America/Los_Angeles.") from error
    pickup = house.get("pickup")
    check_object(pickup, "pickup", ("time", "bins", "instructions"), ("weekday",))
    weekday = pickup.get("weekday")
    if type(weekday) is not int or not 0 <= weekday <= 6:
        raise ValueError("pickup.weekday must be a whole number from 0 (Monday) to 6 (Sunday).")

    for field, strings in (("maintenance", ("title", "text")), ("contacts", ("name", "role", "detail")),
                           ("house_rules", ("title", "text"))):
        items = house.get(field, [] if field == "house_rules" else None)
        if not isinstance(items, list):
            raise ValueError(f"{field} must be a list.")
        for index, item in enumerate(items, start=1):
            item_path = f"{field} entry {index}"
            check_object(item, item_path, strings, optional=("phone",) if field == "contacts" else ())
            phone = item.get("phone", "")
            if not isinstance(phone, str) or (phone and not re.fullmatch(r"\+?[0-9 ()-]*[0-9][0-9 ()-]*", phone)):
                raise ValueError(f"{item_path}.phone must be empty or a phone number using digits, spaces, parentheses, hyphens and an optional leading +.")

    today = datetime.now(timezone).date()
    delta = (weekday - today.weekday()) % 7
    pickup.update(date=(today + timedelta(days=delta)).isoformat(), days_away=delta)
    return house


def create_app(config=None):
    app = Flask(__name__, static_folder="static")
    app.config.update(
        DATA_DIR=os.environ.get("DATA_DIR", str(ROOT / "data")),
        HOUSE_CONFIG=config_path("house.json"),
        DEVICE_CONFIG=config_path("devices.json"),
        DEMO_MODE=os.environ.get("DEMO_MODE", "true").lower() == "true",
        OWNER_PASSWORD=os.environ.get("OWNER_PASSWORD", ""),
        SECRET_KEY=os.environ.get("SESSION_SECRET", ""),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "false").lower() == "true",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
        MAX_CONTENT_LENGTH=8192,
    )
    if config:
        app.config.update(config)
    if not app.config["DEMO_MODE"]:
        if len(app.config["OWNER_PASSWORD"]) < 12 or len(app.config["SECRET_KEY"]) < 32:
            raise RuntimeError("Non-demo mode requires OWNER_PASSWORD (12+ characters) and SESSION_SECRET (32+ characters).")
    data_dir = Path(app.config["DATA_DIR"])
    data_dir.mkdir(parents=True, exist_ok=True)
    if not app.config["SECRET_KEY"]:
        keyfile = data_dir / "session.key"
        if not keyfile.exists():
            try:
                with open(keyfile, "x", opener=lambda path, flags: os.open(path, flags, 0o600)) as file:
                    file.write(secrets.token_hex(32))
            except FileExistsError:
                pass
        app.config["SECRET_KEY"] = keyfile.read_text().strip()
    uses_demo_password = not app.config["OWNER_PASSWORD"]
    password_hash = generate_password_hash(app.config["OWNER_PASSWORD"] or "welcome-home")
    database = data_dir / "house.sqlite3"
    try:
        device_path = Path(app.config["DEVICE_CONFIG"])
        inventory = load_device_inventory(
            device_path, demo_defaults=device_path == ROOT / "config" / "devices.example.json",
        )
    except ValueError as error:
        raise RuntimeError(f"Check {device_path.name}: {error}") from None
    adapter = MockDevices(database, inventory)
    app.extensions["devices"] = adapter
    with sqlite3.connect(database) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, done INTEGER NOT NULL)")
        if "title" not in {column[1] for column in db.execute("PRAGMA table_info(tasks)")}:
            db.execute("ALTER TABLE tasks ADD COLUMN title TEXT NOT NULL DEFAULT ''")
            db.execute("ALTER TABLE tasks ADD COLUMN detail TEXT NOT NULL DEFAULT ''")
            for task_id, title, detail in (
                ("filter", "Check the HVAC filter", "Example task · Replace as needed"),
                ("detectors", "Test smoke & CO detectors", "Example safety check · Follow manufacturer guidance"),
                ("renovation", "Walk through the renovation list", "Example project task · One room at a time"),
            ):
                db.execute("INSERT OR IGNORE INTO tasks (id, done) VALUES (?, 0)", (task_id,))
                db.execute("UPDATE tasks SET title = ?, detail = ? WHERE id = ?", (title, detail, task_id))
    attempts = []
    attempts_lock = threading.Lock()

    def owner_only(func):
        @wraps(func)
        def wrapped(*args, **kwargs):
            if session.get("role") != "owner":
                return jsonify(error="Owner sign-in required."), 401
            return func(*args, **kwargs)
        return wrapped

    @app.before_request
    def protect_changes():
        if request.method in {"POST", "PATCH", "DELETE", "PUT"}:
            token = request.headers.get("X-CSRF-Token", "")
            if not token or not hmac.compare_digest(token, session.get("csrf", "")):
                return jsonify(error="Session expired. Refresh the page and try again."), 403
            if not request.is_json:
                return jsonify(error="Expected a JSON request."), 415

    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(400)
    def bad_request(_error):
        return jsonify(error="Invalid JSON request."), 400

    @app.errorhandler(413)
    def too_large(_error):
        return jsonify(error="Request too large."), 413

    @app.get("/api/session")
    def current_session():
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        return jsonify(role=session.get("role", "guest"), csrf=session["csrf"], demo=app.config["DEMO_MODE"],
                       demo_password=uses_demo_password)

    @app.post("/api/login")
    def login():
        body = request.get_json()
        if not isinstance(body, dict) or not isinstance(body.get("password"), str):
            return jsonify(error="Enter your owner password."), 400
        # Global bounded limiter; no trusted proxy/IP assumptions on a homelab.
        with attempts_lock:
            now = time.monotonic()
            attempts[:] = [stamp for stamp in attempts if now - stamp < 60]
            if len(attempts) >= 10:
                return jsonify(error="Too many sign-in attempts. Try again in a minute."), 429
            attempts.append(now)
        if not check_password_hash(password_hash, body["password"]):
            return jsonify(error="That password isn't right. Please try again."), 401
        session.clear()
        session.update(role="owner", csrf=secrets.token_urlsafe(32))
        session.permanent = True
        return jsonify(role="owner", csrf=session["csrf"])

    @app.post("/api/logout")
    def logout():
        session.clear()
        return jsonify(ok=True)

    @app.get("/api/guide")
    def guide():
        try:
            return jsonify(load_house_guide(app.config["HOUSE_CONFIG"]))
        except ValueError as error:
            message = f"Check {Path(app.config['HOUSE_CONFIG']).name}: {error}"
            app.logger.warning("%s", message)
            return jsonify(error=message, code="invalid_house_guide"), 503

    @app.get("/api/devices")
    @owner_only
    def devices():
        return jsonify(devices=adapter.list_devices(), provider="mock")

    @app.patch("/api/devices/<device_id>")
    @owner_only
    def update_device(device_id):
        changes = request.get_json()
        if not isinstance(changes, dict):
            return jsonify(error="Expected device settings."), 400
        try:
            return jsonify(device=adapter.update(device_id, changes))
        except KeyError:
            return jsonify(error="Device not found."), 404
        except ValueError as error:
            return jsonify(error=str(error)), 400

    @app.post("/api/scenes/<name>")
    @owner_only
    def scene(name):
        try:
            return jsonify(devices=adapter.scene(name))
        except ValueError as error:
            return jsonify(error=str(error)), 400

    @app.get("/api/maintenance")
    @owner_only
    def maintenance():
        with sqlite3.connect(database) as db:
            items = [dict(id=key, done=bool(done), title=title, detail=detail)
                     for key, done, title, detail in db.execute("SELECT id, done, title, detail FROM tasks ORDER BY rowid")]
            return jsonify(tasks={item["id"]: item["done"] for item in items}, items=items)

    def valid_task(body, creating=False):
        if not isinstance(body, dict) or not body or set(body) - {"title", "detail", "done"}:
            return False
        if creating and "title" not in body:
            return False
        if "done" in body and type(body["done"]) is not bool:
            return False
        for field, limit in (("title", 160), ("detail", 500)):
            if field in body and (not isinstance(body[field], str) or len(body[field]) > limit):
                return False
        return "title" not in body or bool(body["title"].strip())

    @app.post("/api/maintenance")
    @owner_only
    def add_task():
        body = request.get_json()
        if not valid_task(body, creating=True):
            return jsonify(error="Use a title of 1–160 characters and notes of at most 500 characters."), 400
        task_id = secrets.token_urlsafe(12)
        with sqlite3.connect(database) as db:
            db.execute("INSERT INTO tasks (id, done, title, detail) VALUES (?, ?, ?, ?)",
                       (task_id, body.get("done", False), body["title"].strip(), body.get("detail", "").strip()))
        return jsonify(id=task_id), 201

    @app.patch("/api/maintenance/<task_id>")
    @owner_only
    def update_task(task_id):
        body = request.get_json()
        if not valid_task(body):
            return jsonify(error="Use a valid completion status, title (1–160 characters) or notes (up to 500 characters)."), 400
        with sqlite3.connect(database) as db:
            fields = list(body)
            values = [value.strip() if isinstance(value, str) else value for value in body.values()]
            changed = db.execute(f"UPDATE tasks SET {', '.join(field + ' = ?' for field in fields)} WHERE id = ?",
                                 (*values, task_id)).rowcount
        return (jsonify(ok=True), 200) if changed else (jsonify(error="Task not found."), 404)

    @app.delete("/api/maintenance/<task_id>")
    @owner_only
    def delete_task(task_id):
        with sqlite3.connect(database) as db:
            changed = db.execute("DELETE FROM tasks WHERE id = ?", (task_id,)).rowcount
        return (jsonify(ok=True), 200) if changed else (jsonify(error="Task not found."), 404)

    @app.get("/")
    @app.get("/owner")
    @app.get("/guest")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    @app.get("/healthz")
    def health():
        return jsonify(status="ok")

    return app


if __name__ == "__main__":
    from waitress import serve

    host = os.environ.get("HOST", "127.0.0.1")
    app = create_app()
    published_host = os.environ.get("DEMO_PUBLISH_IP")
    docker_loopback = host == "0.0.0.0" and published_host in {"127.0.0.1", "::1"}
    if app.config["DEMO_MODE"] and host not in LOOPBACK_HOSTS and not docker_loopback:
        raise RuntimeError("Demo mode is local-only. Set DEMO_MODE=false and configure credentials before binding to the network.")
    port = resolve_port()
    print(f"House homepage -> http://{host}:{port}", flush=True)
    if app.config["DEMO_MODE"]:
        login_hint = "Use your configured owner password." if app.config["OWNER_PASSWORD"] else "Owner password is welcome-home."
        print(f"Local demo: {login_hint} Devices are simulated.", flush=True)
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    serve(app, host=host, port=port, threads=4)
