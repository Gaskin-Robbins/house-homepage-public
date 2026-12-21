"""Owner-only, read-only status from Healthchecks and ntfy."""
import json
import re
from threading import Lock
from time import monotonic
from urllib.request import Request, build_opener

from flask import jsonify, request

from vantage import MAX_RESPONSE_BYTES, TIMEOUT, UPSTREAM_ERRORS, NoRedirects, http_url, strings

CACHE_SECONDS = 30
SUMMARY_STATUSES = ("up", "down", "grace", "paused")
CHECK_STATUSES = (*SUMMARY_STATUSES, "new")


class StatusCache:
    def __init__(self):
        self.lock = Lock()
        self.key = None
        self.expires = 0
        self.result = None

    def get(self, key, loader):
        with self.lock:
            if key != self.key or monotonic() >= self.expires:
                try:
                    self.result = loader()
                except UPSTREAM_ERRORS:
                    self.result = None
                self.key = key
                self.expires = monotonic() + CACHE_SECONDS
            return self.result


def base_url(value):
    url = http_url(value)
    return url.rstrip("/") if "?" not in url and "#" not in url else ""


def fetch(url, headers):
    req = Request(url, headers=headers)
    with build_opener(NoRedirects()).open(req, timeout=TIMEOUT) as response:
        body = response.read(MAX_RESPONSE_BYTES + 1)
    if len(body) > MAX_RESPONSE_BYTES:
        raise ValueError("Monitoring response is too large")
    return body


def text_or_none(value):
    return value if isinstance(value, str) else None


def fetch_checks(base, key):
    data = json.loads(fetch(f"{base}/api/v3/checks/", {"X-Api-Key": key}))
    if not isinstance(data, dict) or not isinstance(data.get("checks"), list):
        raise ValueError("Expected a Healthchecks check list")
    checks = []
    summary = dict.fromkeys(SUMMARY_STATUSES, 0)
    for item in data["checks"]:
        if not isinstance(item, dict) or item.get("status") not in CHECK_STATUSES:
            continue
        status = item["status"]
        tags = item.get("tags")
        n_pings = item.get("n_pings")
        checks.append({
            "name": text_or_none(item.get("name")) or "Unnamed check",
            "status": status,
            "last_ping": text_or_none(item.get("last_ping")),
            "next_ping": text_or_none(item.get("next_ping")),
            "tags": tags.split() if isinstance(tags, str) else strings(tags),
            "n_pings": n_pings if type(n_pings) is int and n_pings >= 0 else 0,
        })
        if status in summary:
            summary[status] += 1
    return {"checks": checks, "summary": {**summary, "total": len(checks)}}


def fetch_alerts(base, topic, token):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    body = fetch(f"{base}/{topic}/json?poll=1&since=72h", headers)
    alerts = []
    malformed = False
    parsed = False
    for line in body.splitlines():
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except (ValueError, RecursionError):
            malformed = True
            continue
        if not isinstance(item, dict):
            malformed = True
            continue
        parsed = True
        if item.get("event") != "message":
            continue
        timestamp = item.get("time")
        priority = item.get("priority")
        alerts.append({
            "id": text_or_none(item.get("id")) or "",
            "time": timestamp if type(timestamp) is int and 0 <= timestamp <= 8_640_000_000_000 else None,
            "title": text_or_none(item.get("title")) or "",
            "message": text_or_none(item.get("message")) or "",
            "priority": priority if type(priority) is int and 1 <= priority <= 5 else 3,
            "tags": strings(item.get("tags")),
        })
    if malformed and not parsed:
        raise ValueError("Expected ntfy event objects")
    alerts.sort(key=lambda item: item["time"] or 0, reverse=True)
    return {"alerts": alerts[:10]}


def healthchecks_status(config, cache):
    url = config["HEALTHCHECKS_URL"].strip()
    key = config["HEALTHCHECKS_API_KEY"].strip()
    public = config["HEALTHCHECKS_PUBLIC_URL"].strip()
    base = base_url(url)
    configured = bool(url or public)
    api_configured = bool(url and key)
    result = cache.get((base, key), lambda: fetch_checks(base, key)) if base and key else None
    status = ("unconfigured" if not configured else "link_only" if not api_configured
              else "unreachable" if result is None else "connected")
    return {"configured": configured, "api_configured": api_configured, "status": status,
            "public_url": http_url(public) or base, **(result or {"checks": [], "summary": None})}


def ntfy_status(config, cache):
    url = config["NTFY_URL"].strip()
    topic = config["NTFY_TOPIC"].strip()
    token = config["NTFY_TOKEN"].strip()
    public = config["NTFY_PUBLIC_URL"].strip()
    base = base_url(url)
    configured = bool(url or public)
    api_configured = bool(url and topic)
    result = (cache.get((base, topic, token), lambda: fetch_alerts(base, topic, token))
              if base and re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", topic) else None)
    status = ("unconfigured" if not configured else "link_only" if not api_configured
              else "unreachable" if result is None else "connected")
    return {"configured": configured, "api_configured": api_configured, "status": status,
            "public_url": http_url(public) or base, "topic": topic if api_configured else "",
            **(result or {"alerts": []})}


def register_monitoring_routes(app, owner_only):
    healthchecks_cache = StatusCache()
    ntfy_cache = StatusCache()

    @app.route("/api/monitoring/status", methods=["GET", "OPTIONS"])
    @owner_only
    def monitoring_status():
        if request.method == "OPTIONS":
            return "", 204, {"Allow": "GET, HEAD, OPTIONS"}
        return jsonify(healthchecks=healthchecks_status(app.config, healthchecks_cache),
                       ntfy=ntfy_status(app.config, ntfy_cache))
