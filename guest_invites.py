import hmac
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode, urlsplit, urlunsplit

from flask import jsonify, request


def init_guest_invites_db(db):
    db.execute("""CREATE TABLE IF NOT EXISTS guest_invites (
        id TEXT PRIMARY KEY NOT NULL, label TEXT NOT NULL, code_hash BLOB UNIQUE NOT NULL,
        code_hint TEXT NOT NULL, created_at TEXT NOT NULL, expires_at TEXT, revoked_at TEXT,
        last_used_at TEXT, use_count INTEGER NOT NULL DEFAULT 0
    )""")


def now_utc():
    return datetime.now(timezone.utc)


def timestamp(value):
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def code_hash(key, code):
    return hmac.digest(key, b"house-invite-code:" + code.encode("utf-8"), "sha256")


def active_invite(database, invite_id):
    with sqlite3.connect(database) as db:
        return db.execute("""
            SELECT 1 FROM guest_invites WHERE id = ? AND revoked_at IS NULL
                AND (expires_at IS NULL OR expires_at > ?)
        """, (invite_id, timestamp(now_utc()))).fetchone() is not None


def redeem_invite(database, digest):
    with sqlite3.connect(database) as db:
        row = db.execute("SELECT id, code_hash FROM guest_invites WHERE code_hash = ?", (digest,)).fetchone()
        matches = hmac.compare_digest(digest, row[1] if row else bytes(32))
        if not matches or row is None:
            return None
        now = timestamp(now_utc())
        used = db.execute("""
            UPDATE guest_invites SET last_used_at = ?, use_count = use_count + 1
            WHERE id = ? AND revoked_at IS NULL AND (expires_at IS NULL OR expires_at > ?)
        """, (now, row[0], now)).rowcount
        return row[0] if used else None


def invite_expiry(body, now):
    hours, value = body.get("expires_in_hours"), body.get("expires_at")
    if hours is not None:
        if value is not None or type(hours) is not int or hours <= 0:
            raise ValueError
        return timestamp(now + timedelta(hours=hours))
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError
    expiry = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    if expiry.utcoffset() is None or expiry <= now:
        raise ValueError
    return timestamp(expiry)


def register_guest_invites_routes(app, database, owner_only, key, guest_url):
    @app.get("/api/guest/invites")
    @owner_only
    def list_guest_invites():
        with sqlite3.connect(database) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("""
                SELECT id, label, code_hint, created_at, expires_at, revoked_at, last_used_at, use_count,
                    CASE WHEN revoked_at IS NOT NULL THEN 'revoked'
                         WHEN expires_at <= ? THEN 'expired' ELSE 'active' END AS status
                FROM guest_invites ORDER BY created_at DESC, id
            """, (timestamp(now_utc()),))
            return jsonify(invites=[dict(row) for row in rows])

    @app.post("/api/guest/invites")
    @owner_only
    def create_guest_invite():
        body = request.get_json()
        label = body.get("label") if isinstance(body, dict) else None
        if not isinstance(label, str) or not 1 <= len(label.strip()) <= 100 or not label.strip().isprintable():
            return jsonify(error="Enter an invite label of 1 to 100 printable characters."), 400
        code = body["code"] if "code" in body else secrets.token_urlsafe(18)
        if (not isinstance(code, str) or not 8 <= len(code) <= 128
                or not code.isprintable() or code != code.strip()):
            return jsonify(error="Use 8 to 128 printable characters for a custom code, without spaces at either end."), 400
        now = now_utc()
        try:
            expires_at = invite_expiry(body, now)
        except (ValueError, OverflowError):
            return jsonify(error="Provide one future expiry: positive whole hours or an ISO timestamp with a time zone."), 400
        invite = dict(id=secrets.token_hex(16), label=label.strip(), code_hint="••••" + code[-2:],
                      created_at=timestamp(now), expires_at=expires_at, revoked_at=None,
                      last_used_at=None, use_count=0, status="active")
        with sqlite3.connect(database) as db:
            inserted = db.execute("""
                INSERT INTO guest_invites (id, label, code_hash, code_hint, created_at, expires_at)
                VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(code_hash) DO NOTHING
            """, (invite["id"], invite["label"], code_hash(key, code), invite["code_hint"],
                  invite["created_at"], expires_at)).rowcount
        if not inserted:
            return jsonify(error="That code already belongs to an invite."), 409
        base = urlsplit(guest_url())
        path = base.path if base.path in {"/", "/guest"} else "/guest"
        invite_url = urlunsplit((base.scheme, base.netloc, path, "", urlencode({"invite": code})))
        return jsonify(**invite, code=code, invite_url=invite_url), 201

    @app.post("/api/guest/invites/<invite_id>/revoke")
    @owner_only
    def revoke_guest_invite(invite_id):
        with sqlite3.connect(database) as db:
            changed = db.execute("UPDATE guest_invites SET revoked_at = COALESCE(revoked_at, ?) WHERE id = ?",
                                 (timestamp(now_utc()), invite_id)).rowcount
        return (jsonify(ok=True), 200) if changed else (jsonify(error="Invite not found."), 404)

    @app.delete("/api/guest/invites/<invite_id>")
    @owner_only
    def delete_guest_invite(invite_id):
        with sqlite3.connect(database) as db:
            changed = db.execute("DELETE FROM guest_invites WHERE id = ?", (invite_id,)).rowcount
        return (jsonify(ok=True), 200) if changed else (jsonify(error="Invite not found."), 404)
