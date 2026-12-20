import csv
import io
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import PurePath
from uuid import uuid4

from flask import Blueprint, Response, jsonify, request, send_file
from PIL import Image
from werkzeug.utils import secure_filename


TEXT_LIMITS = {
    "name": 120, "location": 120, "category": 80, "manufacturer": 120,
    "model": 120, "serial": 120, "vendor": 160, "warranty_notes": 2000, "notes": 2000,
}
DATE_FIELDS = ("purchase_date", "warranty_expiration")
ITEM_FIELDS = (*TEXT_LIMITS, "tags", "quantity", "purchase_price", *DATE_FIELDS)
ATTACHMENT_KINDS = ("receipt", "manual", "warranty")
ATTACHMENT_TYPES = {
    ".pdf": ("application/pdf", None),
    ".png": ("image/png", "PNG"),
    ".jpg": ("image/jpeg", "JPEG"),
    ".jpeg": ("image/jpeg", "JPEG"),
    ".webp": ("image/webp", "WEBP"),
}
MAX_ITEM_BODY = 64 * 1024
MAX_FILE_BYTES = 10 * 1024 * 1024
EXPIRING_DAYS = 30


def init_inventory_db(db, house_today):
    first_run = not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'inventory_items' AND type = 'table'").fetchone()
    db.execute("""CREATE TABLE IF NOT EXISTS inventory_items (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, location TEXT NOT NULL DEFAULT '',
        category TEXT NOT NULL DEFAULT '', manufacturer TEXT NOT NULL DEFAULT '',
        model TEXT NOT NULL DEFAULT '', serial TEXT NOT NULL DEFAULT '', vendor TEXT NOT NULL DEFAULT '',
        warranty_notes TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '', tags TEXT NOT NULL DEFAULT '[]',
        quantity INTEGER NOT NULL DEFAULT 1, purchase_price INTEGER, purchase_date TEXT, warranty_expiration TEXT
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS inventory_attachments (
        id TEXT PRIMARY KEY, item_id TEXT NOT NULL REFERENCES inventory_items(id) ON DELETE CASCADE,
        kind TEXT NOT NULL, filename TEXT NOT NULL, mime_type TEXT NOT NULL, size INTEGER NOT NULL,
        content BLOB NOT NULL
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS inventory_attachments_by_item ON inventory_attachments (item_id)")
    if first_run:
        today = house_today()
        db.executemany("""INSERT INTO inventory_items
            (id, name, location, category, manufacturer, model, serial, vendor, warranty_notes,
             notes, tags, quantity, purchase_price, purchase_date, warranty_expiration)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (
            ("example-air-purifier", "Example Air Purifier", "Bedroom", "Appliances", "Example Works",
             "EX-AIR-01", "EX-0001", "example.com", "Example parts warranty.",
             "Fictional example — replace with your own item.", '["air quality"]', 1, 12999,
             (today - timedelta(days=350)).isoformat(), (today + timedelta(days=15)).isoformat()),
            ("example-floor-lamp", "Example Floor Lamp", "Living room", "Lighting", "Example Works",
             "EX-LAMP-02", "", "example.com", "", "Fictional example — two matching lamps.", '["lighting"]',
             2, 4500, (today - timedelta(days=45)).isoformat(), None),
        ))


@contextmanager
def inventory_db(database):
    db = sqlite3.connect(database)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        with db:
            yield db
    finally:
        db.close()


def money(cents):
    return f"{cents // 100}.{cents % 100:02d}"


def validate_item(body, creating=False):
    if not isinstance(body, dict) or not body or body.keys() - set(ITEM_FIELDS):
        raise ValueError("Use only supported inventory fields.")
    fields = {}
    for field, value in body.items():
        label = field.replace("_", " ").capitalize()
        if field in TEXT_LIMITS:
            if not isinstance(value, str) or len(value) > TEXT_LIMITS[field] or "\x00" in value:
                raise ValueError(f"{label} must be text up to {TEXT_LIMITS[field]} characters.")
            value = value.strip()
        elif field in DATE_FIELDS:
            if value is not None:
                if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                    raise ValueError(f"{label} must be a date in YYYY-MM-DD format or null.")
                try:
                    date.fromisoformat(value)
                except ValueError:
                    raise ValueError(f"{label} must be a valid date.") from None
        elif field == "quantity":
            if type(value) is not int or not 1 <= value <= 999999:
                raise ValueError("Quantity must be a whole number from 1 to 999999.")
        elif field == "purchase_price" and value is not None:
            amount = str(value)
            if not re.fullmatch(r"[0-9]{1,7}(?:\.[0-9]{1,2})?", amount):
                raise ValueError("Unit purchase price must be between 0 and 9999999.99, with up to two decimals.")
            dollars, _, cents = amount.partition(".")
            value = int(dollars) * 100 + int(cents.ljust(2, "0"))
        elif field == "tags":
            if (not isinstance(value, list) or len(value) > 20 or
                    any(not isinstance(tag, str) or not tag.strip() or len(tag) > 40 or "\x00" in tag for tag in value)):
                raise ValueError("Use up to 20 tags of 1 to 40 characters each.")
            value = json.dumps(list(dict.fromkeys(tag.strip() for tag in value)))
        fields[field] = value
    if (creating or "name" in fields) and not fields.get("name"):
        raise ValueError("Enter a name for this item.")
    return fields


def item_json(row):
    result = dict(row)
    result["tags"] = json.loads(result["tags"])
    if result["purchase_price"] is not None:
        result["purchase_price"] = money(result["purchase_price"])
    return result


def warranty_window(today):
    return {"start": today.isoformat(), "end": (today + timedelta(days=EXPIRING_DAYS)).isoformat()}


def inventory_rows(db, query, window):
    term = query.get("q", "").strip().casefold()
    location = query.get("location", "").casefold()
    category = query.get("category", "").casefold()
    expiring = query.get("expiring") == "1"
    for row in db.execute("SELECT * FROM inventory_items ORDER BY name COLLATE NOCASE, id"):
        if location and row["location"].casefold() != location or category and row["category"].casefold() != category:
            continue
        expiration = row["warranty_expiration"]
        if expiring and not (expiration and window["start"] <= expiration <= window["end"]):
            continue
        item = item_json(row)
        if term and not any(term in text.casefold() for text in (
                *(item[field] for field in TEXT_LIMITS), *item["tags"])):
            continue
        yield item, (row["purchase_price"] or 0) * row["quantity"]


def spreadsheet_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    if isinstance(value, str) and value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


def attachment_metadata(db, item_id):
    return [dict(row) for row in db.execute(
        "SELECT id, kind, filename, mime_type, size FROM inventory_attachments WHERE item_id = ? ORDER BY rowid",
        (item_id,))]


def matches_contents(content, image_format):
    if image_format is None:
        return bool(re.match(rb"%PDF-(?:1\.[0-7]|2\.0)(?:\r|\n)", content) and content.rstrip().endswith(b"%%EOF"))
    try:
        with Image.open(io.BytesIO(content), formats=[image_format]) as image:
            if image.width * image.height > 40_000_000:
                return False
            image.verify()
        with Image.open(io.BytesIO(content), formats=[image_format]) as image:
            image.load()
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        return False
    return True


def register_inventory_routes(app, database, owner_only, house_today):
    routes = Blueprint("inventory", __name__, url_prefix="/api/inventory")

    @routes.get("")
    @owner_only
    def list_items():
        window = warranty_window(house_today())
        with inventory_db(database) as db:
            db.execute("BEGIN")
            rows = list(inventory_rows(db, request.args, window))
            options = {"locations": set(), "categories": set()}
            for row in db.execute("SELECT location, category FROM inventory_items"):
                if row["location"]:
                    options["locations"].add(row["location"])
                if row["category"]:
                    options["categories"].add(row["category"])
        return jsonify(items=[item for item, _ in rows], item_count=len(rows),
                       total_value=money(sum(value for _, value in rows)), warranty_window=window,
                       **{field: sorted(values, key=str.casefold) for field, values in options.items()})

    @routes.post("")
    @owner_only
    def create_item():
        request.max_content_length = MAX_ITEM_BODY
        try:
            fields = validate_item(request.get_json(), creating=True)
        except ValueError as error:
            return jsonify(error=str(error)), 400
        item_id = uuid4().hex
        with inventory_db(database) as db:
            db.execute(f"INSERT INTO inventory_items (id, {', '.join(fields)}) VALUES ({', '.join('?' for _ in range(len(fields) + 1))})",
                       (item_id, *fields.values()))
            item = item_json(db.execute("SELECT * FROM inventory_items WHERE id = ?", (item_id,)).fetchone())
        return jsonify(item=item), 201

    @routes.get("/<item_id>")
    @owner_only
    def get_item(item_id):
        with inventory_db(database) as db:
            db.execute("BEGIN")
            row = db.execute("SELECT * FROM inventory_items WHERE id = ?", (item_id,)).fetchone()
            if row is None:
                return jsonify(error="Inventory item not found."), 404
            return jsonify(item=item_json(row), attachments=attachment_metadata(db, item_id))

    @routes.patch("/<item_id>")
    @owner_only
    def update_item(item_id):
        request.max_content_length = MAX_ITEM_BODY
        try:
            fields = validate_item(request.get_json())
        except ValueError as error:
            return jsonify(error=str(error)), 400
        with inventory_db(database) as db:
            result = db.execute(f"UPDATE inventory_items SET {', '.join(f'{field} = ?' for field in fields)} WHERE id = ?",
                                (*fields.values(), item_id))
            if not result.rowcount:
                return jsonify(error="Inventory item not found."), 404
            item = item_json(db.execute("SELECT * FROM inventory_items WHERE id = ?", (item_id,)).fetchone())
        return jsonify(item=item)

    @routes.delete("/<item_id>")
    @owner_only
    def delete_item(item_id):
        with inventory_db(database) as db:
            result = db.execute("DELETE FROM inventory_items WHERE id = ?", (item_id,))
            if not result.rowcount:
                return jsonify(error="Inventory item not found."), 404
        return jsonify(ok=True)

    @routes.get("/export/<file_format>")
    @owner_only
    def export_items(file_format):
        if file_format not in ("csv", "json"):
            return jsonify(error="Choose CSV or JSON."), 404
        window = warranty_window(house_today())
        with inventory_db(database) as db:
            db.execute("BEGIN")
            items = [{**item, "attachments": attachment_metadata(db, item["id"])}
                     for item, _ in inventory_rows(db, request.args, window)]
        if file_format == "json":
            response = jsonify(items=items)
        else:
            output = io.StringIO(newline="")
            writer = csv.DictWriter(output, fieldnames=("id", *ITEM_FIELDS, "attachments"))
            writer.writeheader()
            for item in items:
                writer.writerow({field: spreadsheet_cell(json.dumps(value, ensure_ascii=False) if isinstance(value, list) else value)
                                 for field, value in item.items()})
            response = Response(output.getvalue(), mimetype="text/csv")
        response.headers.set("Content-Disposition", "attachment", filename=f"home-inventory.{file_format}")
        return response

    @routes.post("/<item_id>/attachments")
    @owner_only
    def upload_attachment(item_id):
        if request.mimetype != "multipart/form-data":
            return jsonify(error="Expected a multipart file upload."), 415
        request.max_content_length = MAX_FILE_BYTES + 64 * 1024
        request.max_form_parts = 2
        upload = request.files.get("file")
        kind = request.form.get("kind")
        if upload is None or not upload.filename or kind not in ATTACHMENT_KINDS:
            return jsonify(error="Choose a receipt, manual, or warranty file."), 400
        basename = PurePath(upload.filename.replace("\\", "/")).name
        suffix = PurePath(basename).suffix
        file_type = ATTACHMENT_TYPES.get(suffix.lower())
        if not file_type or upload.mimetype != file_type[0]:
            return jsonify(error="Choose a PDF, PNG, JPEG, or WebP file with a matching file extension."), 415
        filename = (secure_filename(basename[:-len(suffix)]) or "document") + suffix
        if len(filename) > 200:
            return jsonify(error="Choose a PDF, PNG, JPEG, or WebP file with a matching file extension."), 415
        content = upload.stream.read(MAX_FILE_BYTES + 1)
        if len(content) > MAX_FILE_BYTES:
            return jsonify(error="Files must be 10 MiB or smaller."), 413
        if not matches_contents(content, file_type[1]):
            return jsonify(error="File contents do not match the selected file type."), 415
        attachment = dict(id=uuid4().hex, kind=kind, filename=filename, mime_type=file_type[0], size=len(content))
        with inventory_db(database) as db:
            try:
                db.execute("""INSERT INTO inventory_attachments (id, kind, filename, mime_type, size, item_id, content)
                              VALUES (:id, :kind, :filename, :mime_type, :size, :item_id, :content)""",
                           {**attachment, "item_id": item_id, "content": content})
            except sqlite3.IntegrityError:
                return jsonify(error="Inventory item not found."), 404
        return jsonify(attachment=attachment), 201

    @routes.get("/<item_id>/attachments/<attachment_id>")
    @owner_only
    def get_attachment(item_id, attachment_id):
        with inventory_db(database) as db:
            row = db.execute("""SELECT filename, mime_type, content FROM inventory_attachments
                                WHERE item_id = ? AND id = ?""", (item_id, attachment_id)).fetchone()
        if row is None:
            return jsonify(error="Attachment not found."), 404
        return send_file(io.BytesIO(row["content"]), mimetype=row["mime_type"], download_name=row["filename"],
                         as_attachment=request.args.get("download") == "1", etag=False)

    @routes.delete("/<item_id>/attachments/<attachment_id>")
    @owner_only
    def delete_attachment(item_id, attachment_id):
        with inventory_db(database) as db:
            result = db.execute("DELETE FROM inventory_attachments WHERE item_id = ? AND id = ?", (item_id, attachment_id))
            if not result.rowcount:
                return jsonify(error="Attachment not found."), 404
        return jsonify(ok=True)

    app.register_blueprint(routes)
