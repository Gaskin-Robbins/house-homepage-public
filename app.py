"""Local-first house homepage. Served by Waitress, not Flask's dev server."""
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import signal
import sqlite3
import stat
import tempfile
import threading
import time
import unicodedata
from datetime import datetime, timedelta, timezone as utc_timezone
from functools import wraps
from pathlib import Path
from urllib.parse import unquote, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import segno
from flask import Flask, Response, g, jsonify, render_template, request, send_from_directory, session
from itsdangerous import BadData, URLSafeTimedSerializer
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.urls import iri_to_uri

from babybuddy import register_babybuddy_routes
from cf_access import CloudflareAccess
from devices import DeviceAdapter, DeviceBackendError, HomeAssistantAdapter, MockDevices, load_device_inventory
from guest_invites import active_invite, code_hash, init_guest_invites_db, redeem_invite, register_guest_invites_routes
from hortusfox import register_hortusfox_routes
from inventory import init_inventory_db, register_inventory_routes
from monitoring import register_monitoring_routes
from reminders import register_reminder_routes
from shortcuts import authorize_shortcuts, create_shortcuts_blueprint, shortcuts_catalog
from systems import init_systems_db, register_systems_routes
from todos import calendar_text, parse_due_date, roll_due_date, valid_recurrence
from vantage import http_url, register_vantage_routes
from weather import WeatherCache, validate_config as validate_weather_config

ROOT = Path(__file__).parent
DEFAULT_PORT = 8765
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
HOST_DOT_TRANSLATION = str.maketrans("\u3002\uff0e\uff61", "...")
GUIDE_SOURCE_LIMIT = 256 * 1024
# Each source byte may take up to six bytes when JSON-escaped, plus the wrapper and base token.
GUIDE_REQUEST_LIMIT = GUIDE_SOURCE_LIMIT * 6 + 256
GUIDE_READ_ONLY = "The house configuration is read-only. Export the guide to edit it on the host."
GUEST_COOKIE = "house_guest"
OWNER_SERVICE_LINKS = (
    ("NUTRITRACE_PUBLIC_URL", "NutriTrace", "Track nutrition and meals."),
    ("WGER_PUBLIC_URL", "wger", "Plan workouts and log training."),
    ("CRONICLE_PUBLIC_URL", "Cronicle", "Manage scheduled jobs."),
    ("MEALIE_PUBLIC_URL", "Mealie", "Recipes, meal planning, and grocery lists."),
)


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


def parse_ipv4_number(part):
    if part[:2].lower() == "0x":
        digits, base, pattern = part[2:], 16, r"[0-9a-fA-F]*"
    elif len(part) > 1 and part.startswith("0"):
        digits, base, pattern = part[1:], 8, r"[0-7]+"
    else:
        digits, base, pattern = part, 10, r"[0-9]+"
    return int(digits or "0", base) if re.fullmatch(pattern, digits) else None


def normalize_url_hostname(hostname):
    return unicodedata.normalize("NFKC", hostname).translate(HOST_DOT_TRANSLATION)


def valid_ipv4_or_domain(hostname):
    parts = normalize_url_hostname(unquote(hostname)).removesuffix(".").split(".")
    if parse_ipv4_number(parts[-1]) is None and not re.fullmatch(r"[0-9]+", parts[-1]):
        return True
    if len(parts) > 4:
        return False
    numbers = [parse_ipv4_number(part) for part in parts]
    return (None not in numbers and all(number <= 255 for number in numbers[:-1])
            and numbers[-1] < 256 ** (5 - len(numbers)))


def valid_guest_url(value):
    if not isinstance(value, str) or any(char.isspace() or ord(char) < 32 or char == "\\" for char in value):
        return False
    try:
        parsed = urlsplit(value)
        hostname = parsed.hostname
        if (len(value.encode("utf-8")) > 500 or parsed.scheme not in {"http", "https"}
                or not hostname or parsed.username is not None
                or (parsed.port is not None and parsed.port <= 0)):
            return False
        if parsed.netloc.startswith("["):
            if "%" in hostname:
                return False
            ipaddress.IPv6Address(hostname)
            return True
        return valid_ipv4_or_domain(hostname)
    except ValueError:
        return False


def guest_url_to_uri(value):
    if value.isascii():
        return value
    parts = urlsplit(value)
    host, separator, port = parts.netloc.partition(":")
    if not host.isascii():
        host = ".".join(
            label if label.isascii() else "xn--" + unicodedata.normalize("NFC", label).lower().encode("punycode").decode("ascii")
            for label in normalize_url_hostname(host).split(".")
        )
        value = parts._replace(netloc=f"{host}{separator}{port}").geturl()
    return iri_to_uri(value)


def parse_house_source(source):
    class GuideObject(dict):
        def __init__(self, pairs):
            super().__init__()
            self.duplicate_field = None
            for field, value in pairs:
                if field in self and self.duplicate_field is None:
                    self.duplicate_field = field
                self[field] = value

    try:
        return json.loads(source, object_pairs_hook=GuideObject)
    except json.JSONDecodeError as error:
        raise ValueError(f"Invalid JSON at line {error.lineno}, column {error.colno}.") from error
    except (ValueError, RecursionError) as error:
        raise ValueError("JSON contains a value that is too large or deeply nested.") from error


def parse_house_guide(source):
    house = parse_house_source(source)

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

    arrival_fields = ("arrival", "parking", "checkout")
    check_object(house, "house", ("name", "tagline", "timezone", "welcome"),
                 ("demo_content", "pickup", "maintenance", "contacts"),
                 optional=("wifi", "house_rules", "address", *arrival_fields, "appliance_tips", "guest_url", "weather",
                           "owner_services"))
    if "weather" in house:
        weather = house["weather"]
        check_object(weather, "weather", (), optional=("latitude", "longitude", "location_name", "units"))
        validate_weather_config(weather)
    for field in arrival_fields:
        if field in house and (not isinstance(house[field], str) or not house[field].strip()):
            raise ValueError(f"{field} must be non-empty text.")
    if "guest_url" in house and not valid_guest_url(house["guest_url"]):
        raise ValueError("guest_url must be an absolute HTTP or HTTPS URL without credentials (up to 500 UTF-8 bytes).")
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
                           ("house_rules", ("title", "text")), ("appliance_tips", ("title", "text"))):
        items = house.get(field, [] if field in ("house_rules", "appliance_tips") else None)
        if not isinstance(items, list):
            raise ValueError(f"{field} must be a list.")
        for index, item in enumerate(items, start=1):
            item_path = f"{field} entry {index}"
            check_object(item, item_path, strings, optional=("phone",) if field == "contacts" else ())
            phone = item.get("phone", "")
            if not isinstance(phone, str) or (phone and not re.fullmatch(r"\+?[0-9 ()-]*[0-9][0-9 ()-]*", phone)):
                raise ValueError(f"{item_path}.phone must be empty or a phone number using digits, spaces, parentheses, hyphens and an optional leading +.")

    try:
        json.dumps(house, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError as error:
        raise ValueError("Use valid UTF-8 text.") from error
    return house, timezone


def read_house_source(path):
    try:
        return Path(path).read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        raise ValueError("Save the file as UTF-8.") from error
    except OSError as error:
        raise ValueError("The file could not be read. Check that it exists and is readable.") from error


def guide_version(source):
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def present_house_guide(house, timezone):
    today = datetime.now(timezone).date()
    pickup = house["pickup"]
    weekday = pickup["weekday"]
    delta = (weekday - today.weekday()) % 7
    guide = {key: value for key, value in house.items() if key not in {"weather", "owner_services"}}
    guide["pickup"] = {**pickup, "date": (today + timedelta(days=delta)).isoformat(), "days_away": delta}
    return guide


def atomic_write_guide(path, source):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                         dir=path.parent, delete=False) as file:
            temporary = Path(file.name)
            file.write(source)
        if path.exists():
            temporary.chmod(stat.S_IMODE(path.stat().st_mode))
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def create_app(config=None):
    app = Flask(__name__, static_folder="static")
    app.config.update(
        DATA_DIR=os.environ.get("DATA_DIR", str(ROOT / "data")),
        HOUSE_CONFIG=config_path("house.json"),
        DEVICE_CONFIG=config_path("devices.json"),
        HA_URL=os.environ.get("HA_URL", ""),
        HA_TOKEN=os.environ.get("HA_TOKEN", ""),
        API_TOKEN=os.environ.get("API_TOKEN", ""),
        VANTAGE_URL=os.environ.get("VANTAGE_URL", ""),
        VANTAGE_PUBLIC_URL=os.environ.get("VANTAGE_PUBLIC_URL", ""),
        BABYBUDDY_URL=os.environ.get("BABYBUDDY_URL", ""),
        BABYBUDDY_API_KEY=os.environ.get("BABYBUDDY_API_KEY", ""),
        BABYBUDDY_PUBLIC_URL=os.environ.get("BABYBUDDY_PUBLIC_URL", ""),
        HEALTHCHECKS_URL=os.environ.get("HEALTHCHECKS_URL", ""),
        HEALTHCHECKS_API_KEY=os.environ.get("HEALTHCHECKS_API_KEY", ""),
        HEALTHCHECKS_PUBLIC_URL=os.environ.get("HEALTHCHECKS_PUBLIC_URL", ""),
        HORTUSFOX_URL=os.environ.get("HORTUSFOX_URL", ""),
        HORTUSFOX_API_KEY=os.environ.get("HORTUSFOX_API_KEY", ""),
        HORTUSFOX_PUBLIC_URL=os.environ.get("HORTUSFOX_PUBLIC_URL", ""),
        HORTUSFOX_GUEST_ENABLED=os.environ.get("HORTUSFOX_GUEST_ENABLED", "false").strip().lower() == "true",
        NTFY_URL=os.environ.get("NTFY_URL", ""),
        NTFY_TOPIC=os.environ.get("NTFY_TOPIC", ""),
        NTFY_TOKEN=os.environ.get("NTFY_TOKEN", ""),
        NTFY_PUBLIC_URL=os.environ.get("NTFY_PUBLIC_URL", ""),
        NTFY_REMINDERS_TOPIC=os.environ.get("NTFY_REMINDERS_TOPIC", ""),
        NTFY_REMINDERS_ENABLED=os.environ.get("NTFY_REMINDERS_ENABLED", "true"),
        NTFY_REMINDERS_INTERVAL_MINUTES=os.environ.get("NTFY_REMINDERS_INTERVAL_MINUTES", "60"),
        **{setting: os.environ.get(setting, "") for setting, _, _ in OWNER_SERVICE_LINKS},
        DEMO_MODE=os.environ.get("DEMO_MODE", "true").lower() == "true",
        OWNER_PASSWORD=os.environ.get("OWNER_PASSWORD", ""),
        CF_ACCESS_TEAM_DOMAIN=os.environ.get("CF_ACCESS_TEAM_DOMAIN", ""),
        CF_ACCESS_AUD=os.environ.get("CF_ACCESS_AUD", ""),
        CF_ACCESS_OWNER_EMAILS=os.environ.get("CF_ACCESS_OWNER_EMAILS", ""),
        GUEST_ACCESS_MODE=os.environ.get("GUEST_ACCESS_MODE", ""),
        GUEST_PASSCODE=os.environ.get("GUEST_PASSCODE", ""),
        GUEST_PUBLIC_URL=os.environ.get("GUEST_PUBLIC_URL", ""),
        SECRET_KEY=os.environ.get("SESSION_SECRET", ""),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "false").lower() == "true",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
        MAX_CONTENT_LENGTH=8192,
    )
    if config:
        app.config.update(config)
    guest_public_url = app.config["GUEST_PUBLIC_URL"]
    if guest_public_url and not valid_guest_url(guest_public_url):
        raise RuntimeError("GUEST_PUBLIC_URL must be an absolute HTTP or HTTPS URL without credentials.")
    private = os.environ.get("CONFIG_DIR")
    checkout = Path(os.environ.get("CHECKOUT_CONFIG_DIR") or ROOT / "config")
    selected_guide = Path(app.config["HOUSE_CONFIG"])
    if config and "HOUSE_CONFIG" in config and selected_guide.name != "house.example.json":
        guide_target = selected_guide
    else:
        guide_target = (Path(private).expanduser() if private else checkout) / "house.json"
    guide_lock = threading.Lock()
    weather_cache = WeatherCache()
    access = CloudflareAccess(app.config["CF_ACCESS_TEAM_DOMAIN"], app.config["CF_ACCESS_AUD"],
                              app.config["CF_ACCESS_OWNER_EMAILS"])
    app.extensions["cf_access"] = access
    owner_password = app.config["OWNER_PASSWORD"]
    if not app.config["DEMO_MODE"]:
        if len(app.config["SECRET_KEY"]) < 32 or (owner_password and len(owner_password) < 12) or (
            not owner_password and not access.enabled
        ):
            raise RuntimeError("Non-demo mode requires SESSION_SECRET (32+ characters) and either "
                               "OWNER_PASSWORD (12+ characters) or complete Cloudflare Access configuration.")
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
    uses_demo_password = app.config["DEMO_MODE"] and not owner_password and not access.enabled
    password = "welcome-home" if uses_demo_password else owner_password
    password_hash = generate_password_hash(password) if password else None
    guest_mode = app.config["GUEST_ACCESS_MODE"].strip().lower()
    if guest_mode not in {"", "invite"}:
        raise RuntimeError("GUEST_ACCESS_MODE must be empty or 'invite'.")
    invite_mode = guest_mode == "invite"
    key = app.config["SECRET_KEY"]
    key_bytes = key.encode("utf-8") if isinstance(key, str) else key
    guest_passcode = app.config["GUEST_PASSCODE"].encode("utf-8")
    invite_signer = URLSafeTimedSerializer(key, salt="house-guest-invite-session") if invite_mode else None
    passcode_signer = None
    if guest_passcode:
        guest_salt = hmac.digest(key_bytes, b"house-guest:" + guest_passcode, "sha256")
        passcode_signer = URLSafeTimedSerializer(key, salt=guest_salt)
    guest_gate = invite_mode or bool(guest_passcode)
    guest_lifetime = int(app.permanent_session_lifetime.total_seconds())
    database = data_dir / "house.sqlite3"
    try:
        device_path = Path(app.config["DEVICE_CONFIG"])
        inventory = load_device_inventory(
            device_path, demo_defaults=device_path == ROOT / "config" / "devices.example.json",
        )
    except ValueError as error:
        raise RuntimeError(f"Check {device_path.name}: {error}") from None
    ha_url, ha_token = app.config["HA_URL"], app.config["HA_TOKEN"]
    adapter: DeviceAdapter
    if ha_url.strip() and ha_token.strip():
        try:
            adapter = HomeAssistantAdapter(ha_url, ha_token, inventory if device_path.name != "devices.example.json" else [])
        except ValueError as error:
            raise RuntimeError(str(error)) from None
    else:
        adapter = MockDevices(database, inventory)
    app.extensions["devices"] = adapter

    def house_today():
        zone = utc_timezone.utc
        try:
            with guide_lock:
                source = read_house_source(app.config["HOUSE_CONFIG"])
            house = parse_house_source(source)
            name = house.get("timezone") if isinstance(house, dict) else None
            if isinstance(name, str):
                zone = ZoneInfo(name)
        except (ValueError, ZoneInfoNotFoundError):
            pass
        return datetime.now(zone).date()

    with sqlite3.connect(database) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, done INTEGER NOT NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS todo_reminder_alerts (
            task_id TEXT NOT NULL, due_date TEXT NOT NULL, sent_at TEXT NOT NULL,
            PRIMARY KEY (task_id, due_date)
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS guide_revisions (
            id INTEGER PRIMARY KEY, saved_at TEXT NOT NULL, name TEXT NOT NULL,
            source TEXT NOT NULL, previous_source TEXT NOT NULL
        )""")
        columns = {column[1] for column in db.execute("PRAGMA table_info(tasks)")}
        if "title" not in columns:
            db.execute("ALTER TABLE tasks ADD COLUMN title TEXT NOT NULL DEFAULT ''")
            db.execute("ALTER TABLE tasks ADD COLUMN detail TEXT NOT NULL DEFAULT ''")
            for task_id, title, detail in (
                ("filter", "Check the HVAC filter", "Example task · Replace as needed"),
                ("detectors", "Test smoke & CO detectors", "Example safety check · Follow manufacturer guidance"),
                ("renovation", "Walk through the renovation list", "Example project task · One room at a time"),
            ):
                db.execute("INSERT OR IGNORE INTO tasks (id, done) VALUES (?, 0)", (task_id,))
                db.execute("UPDATE tasks SET title = ?, detail = ? WHERE id = ?", (title, detail, task_id))
        for field, kind in (("due_date", "TEXT"), ("repeat_mode", "TEXT"), ("repeat_interval", "INTEGER"),
                            ("repeat_unit", "TEXT"), ("last_completed", "TEXT"), ("repeat_anchor", "INTEGER")):
            if field not in columns:
                db.execute(f"ALTER TABLE tasks ADD COLUMN {field} {kind}")
        if "system_id" not in columns:
            db.execute("ALTER TABLE tasks ADD COLUMN system_id TEXT NOT NULL DEFAULT ''")
        init_systems_db(db)
        init_inventory_db(db, house_today)
        init_guest_invites_db(db)
    owner_attempts = []
    guest_attempts = []
    attempts_lock = threading.Lock()
    owner_endpoints = set()

    def allow_attempt(attempts):
        # Global bounded limiter; no trusted proxy/IP assumptions on a homelab.
        with attempts_lock:
            now = time.monotonic()
            attempts[:] = [stamp for stamp in attempts if now - stamp < 60]
            if len(attempts) >= 10:
                return False
            attempts.append(now)
            return True

    def guest_access():
        if not guest_gate or owner_auth_method():
            return True
        cookie = request.cookies.get(GUEST_COOKIE, "")
        if invite_signer is not None:
            try:
                invite_id = invite_signer.loads(cookie, max_age=guest_lifetime)
                return isinstance(invite_id, str) and active_invite(database, invite_id)
            except BadData:
                pass
        if passcode_signer is not None:
            try:
                return passcode_signer.loads(cookie, max_age=guest_lifetime) == "guest"
            except BadData:
                pass
        return False

    def owner_required():
        return jsonify(error="Owner sign-in required."), 401

    def owner_auth_method():
        if g.get("owner_email"):
            return "cloudflare_access"
        if password_hash is not None and session.get("role") == "owner":
            return "password"
        return None

    def csrf_token():
        token = session.get("csrf", "")
        if token and g.get("owner_email"):
            # Bind the browser's CSRF token to the verified identity without storing it in the session.
            return hmac.digest(token.encode("ascii"), g.owner_email.encode("utf-8"), "sha256").hex()
        return token

    def owner_only(func):
        owner_endpoints.add(func.__name__)

        @wraps(func)
        def wrapped(*args, **kwargs):
            if not owner_auth_method():
                return owner_required()
            return func(*args, **kwargs)
        return wrapped

    register_systems_routes(app, database, owner_only)
    register_inventory_routes(app, database, owner_only, house_today)
    register_vantage_routes(app, owner_only)
    register_monitoring_routes(app, owner_only)
    guest_plant_care = register_hortusfox_routes(app, owner_only)
    register_babybuddy_routes(app, owner_only)
    app.register_blueprint(create_shortcuts_blueprint(adapter))

    @app.before_request
    def protect_changes():
        if request.blueprint == "shortcuts":
            return authorize_shortcuts(app.config["API_TOKEN"])
        if request.endpoint in {"unlock_guest", "lock_guest"}:
            # Only non-simple JSON requests are accepted; cross-origin preflights aren't authorized.
            if not request.is_json:
                return jsonify(error="Expected a JSON request."), 415
            return
        if request.endpoint not in {"static", "health", None}:
            assertion = request.headers.get("Cf-Access-Jwt-Assertion")
            if assertion is None:
                assertion = request.cookies.get("CF_Authorization")
            g.owner_email = access.owner_email(assertion)
        requires_owner = request.blueprint == "inventory" or (
            guest_gate and request.endpoint in owner_endpoints | {"logout"}
        ) or (
            request.endpoint in owner_endpoints and request.path.startswith("/api/guest/invites")
        )
        if requires_owner and not owner_auth_method():
            return owner_required()
        if request.method in {"POST", "PATCH", "DELETE", "PUT"}:
            token = request.headers.get("X-CSRF-Token", "")
            if not token or not hmac.compare_digest(token.encode("utf-8"), csrf_token().encode("ascii")):
                return jsonify(error="Session expired. Refresh the page and try again."), 403
            if request.endpoint not in {"inventory.upload_attachment", "revoke_guest_invite",
                                        "delete_guest_invite"} and not request.is_json:
                return jsonify(error="Expected a JSON request."), 415

    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer" if "invite" in request.args else "same-origin"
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
        guest_status = {"guest_gate": True} if guest_gate else {}
        method = owner_auth_method()
        return jsonify(role="owner" if method else "guest", auth_method=method, owner_email=g.get("owner_email"),
                       csrf=csrf_token(), demo=app.config["DEMO_MODE"], demo_password=uses_demo_password,
                       password_login=password_hash is not None, **guest_status)

    @app.post("/api/login")
    def login():
        if password_hash is None:
            return jsonify(error="Owner password sign-in is disabled."), 401
        if g.get("owner_email"):
            return jsonify(role="owner", auth_method="cloudflare_access", owner_email=g.owner_email, csrf=csrf_token())
        body = request.get_json()
        if not isinstance(body, dict) or not isinstance(body.get("password"), str):
            return jsonify(error="Enter your owner password."), 400
        if not allow_attempt(owner_attempts):
            return jsonify(error="Too many sign-in attempts. Try again in a minute."), 429
        if not check_password_hash(password_hash, body["password"]):
            return jsonify(error="That password isn't right. Please try again."), 401
        session.clear()
        session.update(role="owner", csrf=secrets.token_urlsafe(32))
        session.permanent = True
        return jsonify(role="owner", auth_method="password", owner_email=None, csrf=csrf_token())

    @app.post("/api/logout")
    def logout():
        session.clear()
        return jsonify(ok=True)

    @app.post("/api/guest/unlock")
    def unlock_guest():
        if not guest_gate:
            return jsonify(ok=True)
        body = request.get_json()
        code = body.get("code", body.get("passcode")) if isinstance(body, dict) else None
        if not isinstance(code, str):
            return jsonify(error="Enter your invite code."), 400
        if not allow_attempt(guest_attempts):
            return jsonify(error="Too many attempts. Try again in a minute."), 429
        signed = None
        try:
            if invite_mode:
                invite_id = redeem_invite(database, code_hash(key_bytes, code))
                if invite_id is not None:
                    signed = invite_signer.dumps(invite_id)
            if signed is None and passcode_signer is not None and hmac.compare_digest(code.encode("utf-8"), guest_passcode):
                signed = passcode_signer.dumps("guest")
        except UnicodeEncodeError:
            pass
        if signed is None:
            return jsonify(error="That invite code isn't right or is no longer active. Please try again."), 401
        response = jsonify(ok=True)
        response.set_cookie(GUEST_COOKIE, signed, max_age=guest_lifetime,
                            httponly=True, samesite="Strict", secure=app.config["SESSION_COOKIE_SECURE"])
        return response

    @app.post("/api/guest/lock")
    def lock_guest():
        response = jsonify(ok=True)
        response.delete_cookie(GUEST_COOKIE, httponly=True, samesite="Strict",
                               secure=app.config["SESSION_COOKIE_SECURE"])
        return response

    def read_guide_config():
        try:
            with guide_lock:
                return parse_house_guide(read_house_source(app.config["HOUSE_CONFIG"]))
        except ValueError as error:
            message = f"Check {Path(app.config['HOUSE_CONFIG']).name}: {error}"
            app.logger.warning("%s", message)
            raise ValueError(message) from None

    def read_guide():
        return present_house_guide(*read_guide_config())

    @app.get("/api/owner/services")
    @owner_only
    def owner_services():
        services = []
        for setting, name, description in OWNER_SERVICE_LINKS:
            url = http_url(app.config[setting])
            if url:
                services.append(dict(name=name, url=url, description=description))
        try:
            house, _ = read_guide_config()
        except ValueError:
            return jsonify(services=services)
        custom = house.get("owner_services")
        if isinstance(custom, list):
            for item in custom:
                if not isinstance(item, dict):
                    continue
                name, url, description = item.get("name"), item.get("url"), item.get("description", "")
                if isinstance(name, str) and name.strip() and isinstance(url, str) and (url := http_url(url)):
                    services.append(dict(name=name.strip(), url=url,
                                         description=description.strip() if isinstance(description, str) else ""))
        return jsonify(services=services)

    def weather_payload(house, *, wait=False):
        return weather_cache.get(house.get("weather", {}), house["timezone"], wait=wait)

    def guide_with_integrations(house, timezone):
        guide = present_house_guide(house, timezone)
        weather = weather_payload(house)
        if weather["status"] != "unconfigured":
            guide["weather"] = weather
        plants = guest_plant_care()
        if plants is not None:
            guide["plants"] = plants
        return guide

    def invite_guest_url():
        if guest_public_url:
            return guest_public_url
        try:
            configured = read_guide().get("guest_url")
        except ValueError:
            configured = None
        return configured or request.url_root + "guest"

    register_guest_invites_routes(app, database, owner_only, key_bytes, invite_guest_url)

    def guest_unlock_required():
        error = "Guest invite code required." if invite_mode else "Guest passcode required."
        return jsonify(error=error, code="guest_passcode_required"), 401

    @app.get("/api/guide")
    def guide():
        if not guest_access():
            return guest_unlock_required()
        try:
            return jsonify(guide_with_integrations(*read_guide_config()))
        except ValueError as error:
            return jsonify(error=str(error), code="invalid_house_guide"), 503

    @app.get("/api/weather")
    def weather():
        if not guest_access():
            return guest_unlock_required()
        try:
            house, _ = read_guide_config()
        except ValueError:
            return jsonify(status="unavailable")
        return jsonify(weather_payload(house, wait=True))

    @app.get("/guest/card")
    def arrival_card():
        if not guest_access():
            return render_template("guest-unlock.html")
        try:
            house = read_guide()
        except ValueError as error:
            return render_template("arrival-card.html", error=str(error)), 503
        guest_url = house.get("guest_url", request.url_root + "guest")
        try:
            guest_url = guest_url_to_uri(guest_url)
            qr = segno.make_qr(guest_url).svg_data_uri(light="#fff")
        except segno.DataOverflowError:
            return render_template("arrival-card.html", error="The guide URL is too long. Ask your host to set a shorter guest_url."), 503
        except ValueError:
            return render_template("arrival-card.html", error="The guide URL could not be encoded. Ask your host to check guest_url."), 503
        return render_template("arrival-card.html", house=house, guest_url=guest_url, qr=qr)

    def guide_is_writable():
        return (guide_target.parent.is_dir() and os.access(guide_target.parent, os.W_OK | os.X_OK)
                and (not guide_target.exists() or guide_target.is_file() and os.access(guide_target, os.W_OK)))

    def guide_draft():
        request.max_content_length = GUIDE_REQUEST_LIMIT
        body = request.get_json()
        source = body.get("source") if isinstance(body, dict) else None
        if not isinstance(source, str):
            raise ValueError("Expected the guide as JSON text.")
        try:
            if len(source.encode("utf-8")) > GUIDE_SOURCE_LIMIT:
                raise RequestEntityTooLarge()
        except UnicodeEncodeError as error:
            raise ValueError("Use valid UTF-8 text.") from error
        return source, parse_house_guide(source)

    def guide_revisions():
        with sqlite3.connect(database) as db:
            return [dict(id=key, saved_at=saved_at, name=name) for key, saved_at, name in db.execute(
                "SELECT id, saved_at, name FROM guide_revisions ORDER BY id DESC")]

    @app.get("/api/owner/guide")
    @owner_only
    def owner_guide():
        try:
            with guide_lock:
                source = read_house_source(app.config["HOUSE_CONFIG"])
                writable = guide_is_writable()
                revisions = guide_revisions()
        except ValueError as error:
            return jsonify(error=str(error)), 503
        return jsonify(source=source, base=guide_version(source), writable=writable, warning=None if writable else GUIDE_READ_ONLY,
                       revisions=revisions)

    @app.post("/api/owner/guide/preview")
    @owner_only
    def preview_guide():
        try:
            _, parsed = guide_draft()
            return jsonify(guide=present_house_guide(*parsed))
        except ValueError as error:
            return jsonify(error=str(error)), 400

    @app.post("/api/owner/guide/publish")
    @owner_only
    def publish_guide():
        try:
            source, parsed = guide_draft()
        except ValueError as error:
            return jsonify(error=str(error)), 400
        base = request.get_json().get("base")
        if not isinstance(base, str):
            return jsonify(error="Reload the guide editor before publishing."), 400
        source = source.replace("\r\n", "\n").replace("\r", "\n")
        with guide_lock:
            if not guide_is_writable():
                return jsonify(error=GUIDE_READ_ONLY, code="read_only_guide"), 409
            current_path = Path(app.config["HOUSE_CONFIG"])
            if current_path != guide_target and guide_target.exists():
                return jsonify(error="A new house.json was added on the host. Restart the app to load it before publishing."), 409
            try:
                previous = read_house_source(current_path)
            except ValueError as error:
                return jsonify(error=str(error)), 503
            if base != guide_version(previous):
                return jsonify(error="The published guide changed since you opened it. Copy your draft before reloading. You can export the latest JSON to compare."), 409
            if current_path != guide_target or source != previous:
                replaced = False
                try:
                    with sqlite3.connect(database) as db:
                        db.execute(
                            "INSERT INTO guide_revisions (saved_at, name, source, previous_source) VALUES (?, ?, ?, ?)",
                            (datetime.now(utc_timezone.utc).isoformat(), parsed[0]["name"], source, previous),
                        )
                        atomic_write_guide(guide_target, source)
                        replaced = True
                        db.commit()
                except OSError:
                    return jsonify(error=GUIDE_READ_ONLY, code="read_only_guide"), 409
                except sqlite3.Error:
                    if replaced:
                        try:
                            if current_path == guide_target:
                                atomic_write_guide(guide_target, previous)
                            else:
                                guide_target.unlink(missing_ok=True)
                        except OSError:
                            app.logger.error("Could not restore the guide after a failed revision commit.")
                            return jsonify(error="Could not save the revision or restore the guide. Check house.json on the host."), 503
                    app.logger.error("Could not save the guide revision.")
                    return jsonify(error="Could not save the guide revision. The published guide was not changed; try again."), 503
                app.config["HOUSE_CONFIG"] = guide_target
            revisions = guide_revisions()
        return jsonify(source=source, base=guide_version(source), guide=guide_with_integrations(*parsed), revisions=revisions)

    @app.get("/api/owner/guide/revisions/<int:revision_id>")
    @owner_only
    def guide_revision(revision_id):
        with sqlite3.connect(database) as db:
            revision = db.execute("SELECT source, previous_source FROM guide_revisions WHERE id = ?",
                                  (revision_id,)).fetchone()
        if revision is None:
            return jsonify(error="Guide revision not found."), 404
        return jsonify(source=revision[0], previous_source=revision[1])

    @app.get("/api/owner/guide/export")
    @owner_only
    def export_guide():
        try:
            with guide_lock:
                source = read_house_source(app.config["HOUSE_CONFIG"])
                parse_house_guide(source)
        except ValueError as error:
            return jsonify(error=str(error)), 503
        return app.response_class(source, mimetype="application/json",
                                  headers={"Content-Disposition": 'attachment; filename="house.json"'})

    @app.get("/api/devices")
    @owner_only
    def devices():
        return jsonify(**adapter.snapshot(), shortcuts={
            "configured": bool(app.config["API_TOKEN"]), **shortcuts_catalog(adapter),
        })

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
        except DeviceBackendError as error:
            return jsonify(error=str(error), code="device_backend_error"), 503

    @app.post("/api/scenes/<name>")
    @owner_only
    def scene(name):
        try:
            return jsonify(devices=adapter.scene(name))
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except DeviceBackendError as error:
            return jsonify(error=str(error), code="device_backend_error"), 503

    def task_rows(db):
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute(
            "SELECT id, done, title, detail, due_date, repeat_mode, repeat_interval, repeat_unit, last_completed, system_id "
            "FROM tasks ORDER BY rowid")]

    @app.get("/api/maintenance")
    @owner_only
    def maintenance():
        with sqlite3.connect(database) as db:
            items = task_rows(db)
        for item in items:
            item["done"] = bool(item["done"])
        return jsonify(tasks={item["id"]: item["done"] for item in items}, items=items, today=house_today().isoformat())

    @app.get("/api/maintenance.ics")
    @owner_only
    def maintenance_calendar():
        with sqlite3.connect(database) as db:
            content = calendar_text(task_rows(db), datetime.now(utc_timezone.utc))
        if content is None:
            return "", 204
        return Response(content, content_type="text/calendar; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="house-to-dos.ics"'})

    def valid_task(body, creating=False):
        fields = {"title", "detail", "done", "due_date", "repeat_mode", "repeat_interval", "repeat_unit", "system_id"}
        if not isinstance(body, dict) or not body or set(body) - fields:
            return False
        if creating and "title" not in body:
            return False
        if "done" in body and type(body["done"]) is not bool:
            return False
        for field, limit in (("title", 160), ("detail", 500), ("system_id", 120)):
            if field in body and (not isinstance(body[field], str) or len(body[field]) > limit):
                return False
        if "title" in body and not body["title"].strip():
            return False
        try:
            parse_due_date(body.get("due_date"))
        except ValueError:
            return False
        return True

    task_error = "Use a valid title, notes, due date (YYYY-MM-DD), or repeat schedule (1–365 days, weeks, or months). Fixed repeats need a due date."

    def save_task(body, task_id=None):
        if not valid_task(body, creating=task_id is None):
            return jsonify(error=task_error), 400
        today = house_today() if body.get("done") is True else None
        with sqlite3.connect(database) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE")
            if task_id is None:
                current = dict(title="", detail="", done=False, system_id="", due_date=None, repeat_mode=None,
                               repeat_interval=None, repeat_unit=None, last_completed=None, repeat_anchor=None)
            else:
                row = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
                if row is None:
                    return jsonify(error="Task not found."), 404
                current = dict(row)
                del current["id"]
            changes = dict(body)
            for field in ("title", "detail", "system_id"):
                if field in changes:
                    changes[field] = changes[field].strip()
            task = current | changes
            if not valid_task_system(db, task["system_id"]):
                return jsonify(error="Linked system not found."), 400
            if not valid_recurrence(task):
                return jsonify(error=task_error), 400
            if task["repeat_mode"] == "fixed":
                if current["due_date"] != task["due_date"] or current["repeat_mode"] != "fixed":
                    task["repeat_anchor"] = parse_due_date(task["due_date"]).day
            else:
                task["repeat_anchor"] = None
            if task["repeat_mode"] and (changes.get("done") is True or current["done"]):
                if changes.get("done") is True:
                    try:
                        task["due_date"] = roll_due_date(task, today).isoformat()
                    except (OverflowError, ValueError):
                        return jsonify(error="The next due date is outside the supported calendar."), 400
                    task["last_completed"] = today.isoformat()
                task["done"] = False
            if task_id is None:
                task_id = secrets.token_urlsafe(12)
                db.execute(f"INSERT INTO tasks (id, {', '.join(task)}) VALUES ({', '.join('?' for _ in range(len(task) + 1))})",
                           (task_id, *task.values()))
                return jsonify(id=task_id), 201
            db.execute(f"UPDATE tasks SET {', '.join(field + ' = ?' for field in task)} WHERE id = ?",
                       (*task.values(), task_id))
        return jsonify(ok=True), 200

    def valid_task_system(db, system_id):
        return not system_id or db.execute("SELECT 1 FROM systems WHERE id = ?", (system_id,)).fetchone() is not None

    @app.post("/api/maintenance")
    @owner_only
    def add_task():
        return save_task(request.get_json())

    @app.patch("/api/maintenance/<task_id>")
    @owner_only
    def update_task(task_id):
        return save_task(request.get_json(), task_id)

    @app.delete("/api/maintenance/<task_id>")
    @owner_only
    def delete_task(task_id):
        with sqlite3.connect(database) as db:
            changed = db.execute("DELETE FROM tasks WHERE id = ?", (task_id,)).rowcount
            if changed:
                db.execute("DELETE FROM todo_reminder_alerts WHERE task_id = ?", (task_id,))
        return (jsonify(ok=True), 200) if changed else (jsonify(error="Task not found."), 404)

    @app.get("/")
    @app.get("/owner")
    @app.get("/guest")
    def index():
        if request.path != "/owner" and not guest_access():
            return render_template("guest-unlock.html")
        return send_from_directory(app.static_folder, "index.html")

    @app.get("/healthz")
    def health():
        return jsonify(status="ok")

    register_reminder_routes(app, database, owner_only, house_today)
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
        if app.config["OWNER_PASSWORD"]:
            login_hint = "Use your configured owner password."
        elif app.extensions["cf_access"].enabled:
            login_hint = "Owner sign-in uses Cloudflare Access."
        else:
            login_hint = "Owner password is welcome-home."
        print(f"Local demo: {login_hint} Devices are simulated.", flush=True)
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    serve(app, host=host, port=port, threads=4)
