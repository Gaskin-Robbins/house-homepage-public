"""Read-only HortusFox care tasks for the owner dashboard and guest guide."""
import json
from datetime import date
from urllib.parse import urlencode
from urllib.request import build_opener

from flask import jsonify, request

from monitoring import StatusCache, base_url
from vantage import MAX_RESPONSE_BYTES, TIMEOUT, NoRedirects

TASK_LIMIT = 10


def task_text(value, private, limit):
    if not isinstance(value, str) or any(part and part in value for part in private):
        return ""
    return value.strip()[:limit]


def fetch_care(base, key):
    # HortusFox accepts the API token in the query string for read requests.
    query = urlencode({"token": key, "limit": TASK_LIMIT})
    with build_opener(NoRedirects()).open(f"{base}/api/tasks/fetch?{query}", timeout=TIMEOUT) as response:
        body = response.read(MAX_RESPONSE_BYTES + 1)
    if len(body) > MAX_RESPONSE_BYTES:
        raise ValueError("HortusFox response is too large")
    payload = json.loads(body)
    if not isinstance(payload, dict) or payload.get("code") != 200 or "data" not in payload:
        raise ValueError("Expected a HortusFox task response")
    items = payload["data"]
    if items is None:
        items = []
    if not isinstance(items, list):
        raise ValueError("Expected a HortusFox task list")

    tasks = []
    private = (base, key)
    for item in items[:TASK_LIMIT]:
        if not isinstance(item, dict) or item.get("done") not in (None, 0, "0"):
            continue
        title = task_text(item.get("title"), private, 160)
        if not title:
            continue
        due = task_text(item.get("due_date"), private, 10)
        try:
            due = date.fromisoformat(due).isoformat()
        except ValueError:
            due = None
        tasks.append({
            "title": title,
            "description": task_text(item.get("description"), private, 500),
            "due_date": due,
        })
    return tasks


def register_hortusfox_routes(app, owner_only):
    cache = StatusCache()

    def care_status(guest=False):
        configured_url = app.config["HORTUSFOX_URL"].strip()
        public_url = base_url(app.config["HORTUSFOX_PUBLIC_URL"])
        key = app.config["HORTUSFOX_API_KEY"].strip()
        guest_enabled = app.config["HORTUSFOX_GUEST_ENABLED"]
        configured = bool(configured_url or public_url)
        if guest and not (configured and guest_enabled):
            return None

        base = base_url(configured_url)
        api_configured = bool(configured_url and key)
        tasks = None
        if not configured:
            status = "unconfigured"
        elif not api_configured:
            status = "link_only"
        else:
            tasks = cache.get((base, key), lambda: fetch_care(base, key)) if base else None
            status = "connected" if tasks is not None else "unreachable"

        result = {
            "status": status,
            "public_url": public_url if guest else public_url or base,
            "summary": {"listed_tasks": len(tasks)} if tasks is not None else None,
            "tasks": tasks or [],
        }
        if not guest:
            result.update(configured=configured, api_configured=api_configured, guest_enabled=guest_enabled)
        return result

    @app.route("/api/hortusfox/status", methods=["GET", "OPTIONS"])
    @owner_only
    def hortusfox_status():
        if request.method == "OPTIONS":
            return "", 204, {"Allow": "GET, HEAD, OPTIONS"}
        return jsonify(care_status())

    return lambda: care_status(guest=True)
