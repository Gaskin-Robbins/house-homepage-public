"""Owner-only recent activity from Baby Buddy."""
import json
from datetime import datetime
from math import isfinite
from urllib.request import Request, build_opener

from flask import jsonify, request

from monitoring import StatusCache, base_url
from vantage import MAX_RESPONSE_BYTES, TIMEOUT, NoRedirects, http_url

RECENT_LIMIT = 3
TIMER_LIMIT = 20


def read_list(opener, base, key, endpoint, limit):
    req = Request(f"{base}/api/{endpoint}/?limit={limit}",
                  headers={"Authorization": f"Token {key}", "Accept": "application/json"})
    with opener.open(req, timeout=TIMEOUT) as response:
        body = response.read(MAX_RESPONSE_BYTES + 1)
    if len(body) > MAX_RESPONSE_BYTES:
        raise ValueError("Baby Buddy response is too large")
    data = json.loads(body)
    rows = data.get("results") if isinstance(data, dict) else data
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("Expected a Baby Buddy list")
    return rows[:limit]


def short_text(value):
    return value.strip()[:100] if isinstance(value, str) else ""


def feeding_amount(value):
    if type(value) is int:
        return str(value)
    if type(value) is float and isfinite(value):
        return str(value).removesuffix(".0")
    return short_text(value)


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError("Expected a Baby Buddy timestamp")
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError("Expected a timezone in the Baby Buddy timestamp")
    return stamp


def sleep_minutes(row):
    elapsed = timestamp(row.get("end")) - timestamp(row.get("start"))
    return max(0, int(elapsed.total_seconds() // 60))


def fetch_summary(base, key):
    opener = build_opener(NoRedirects())

    def rows(endpoint, limit=RECENT_LIMIT):
        return read_list(opener, base, key, endpoint, limit)

    children = {child["id"]: short_text(child.get("first_name")) for child in rows("children", 100)
                if type(child.get("id")) is int}

    def entry(row, field):
        child_id = row.get("child")
        return {"child": children.get(child_id, "") if type(child_id) is int else "",
                "time": timestamp(row.get(field)).isoformat()}

    return {
        "feedings": [{**entry(row, "end"), "type": short_text(row.get("type")),
                      "method": short_text(row.get("method")), "amount": feeding_amount(row.get("amount"))}
                     for row in rows("feedings")],
        "sleep": [{**entry(row, "end"), "nap": row.get("nap") is True,
                   "minutes": sleep_minutes(row)}
                  for row in rows("sleep")],
        "changes": [{**entry(row, "time"), "wet": row.get("wet") is True, "solid": row.get("solid") is True}
                    for row in rows("changes")],
        "timers": [{**entry(row, "start"), "name": short_text(row.get("name"))}
                   for row in rows("timers", TIMER_LIMIT)],
    }


def register_babybuddy_routes(app, owner_only):
    cache = StatusCache()

    @app.route("/api/babybuddy/status", methods=["GET", "OPTIONS"])
    @owner_only
    def babybuddy_status():
        if request.method == "OPTIONS":
            return "", 204, {"Allow": "GET, HEAD, OPTIONS"}
        base = base_url(app.config["BABYBUDDY_URL"])
        key = app.config["BABYBUDDY_API_KEY"].strip()
        public = http_url(app.config["BABYBUDDY_PUBLIC_URL"]) or base
        if not public:
            return jsonify(status="unconfigured")
        if not (base and key):
            return jsonify(status="link_only", public_url=public)
        summary = cache.get((base, key), lambda: fetch_summary(base, key))
        if summary is None:
            return jsonify(status="unreachable", public_url=public)
        return jsonify(status="connected", public_url=public, summary=summary)
