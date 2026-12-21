"""Owner-only, read-only bridge to Homelab Vantage."""
import json
from http.client import HTTPException
from math import isfinite
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener

from flask import Blueprint, jsonify, request

TIMEOUT = 3
MAX_RESPONSE_BYTES = 1024 * 1024
UPSTREAM_ERRORS = (OSError, HTTPException, ValueError, RecursionError)


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def http_url(value):
    try:
        url = value.strip()
        if any(char.isspace() or ord(char) < 32 or char == "\\" for char in url):
            return ""
        parsed = urlsplit(url)
        if (parsed.scheme in {"http", "https"} and parsed.hostname
                and parsed.username is None and parsed.port != 0):
            return url
    except ValueError:
        pass
    return ""


def finite_number(text):
    value = float(text)
    if not isfinite(value):
        raise ValueError("Expected a finite Vantage number")
    return value


def fetch_object(url):
    with build_opener(NoRedirects()).open(url, timeout=TIMEOUT) as response:
        body = response.read(MAX_RESPONSE_BYTES + 1)
    if len(body) > MAX_RESPONSE_BYTES:
        raise ValueError("Vantage response is too large")
    value = json.loads(body, parse_float=finite_number, parse_constant=finite_number)
    if not isinstance(value, dict):
        raise ValueError("Expected a Vantage object")
    return value


def as_object(value):
    return value if isinstance(value, dict) else {}


def objects(value):
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def strings(value):
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def status(section):
    value = section.get("status")
    return value if isinstance(value, str) and value else "no_data"


def normalize_summary(summary, alerts):
    containers = as_object(summary.get("containers"))
    tailscale = as_object(summary.get("tailscale"))
    backups = as_object(summary.get("backups"))
    router = as_object(summary.get("router"))
    sampled_at = summary.get("sampled_at")
    return {
        "sampled_at": sampled_at if type(sampled_at) in (int, float) else None,
        "system": as_object(summary.get("system")),
        "services": objects(summary.get("services")),
        "containers": {"status": status(containers), "items": objects(containers.get("items"))},
        "tailscale": {
            "status": status(tailscale),
            "backend": tailscale.get("backend"),
            "peers": [{**peer, "ips": strings(peer.get("ips"))} for peer in objects(tailscale.get("peers"))],
            "serve": [{**route, "paths": strings(route.get("paths"))} for route in objects(tailscale.get("serve"))]
            if isinstance(tailscale.get("serve"), list) else None,
        },
        "backups": {**backups, "status": status(backups)},
        "router": {**router, "status": status(router)},
        "alerts": {"metrics": as_object(alerts.get("metrics")), "rules": objects(alerts["rules"])}
        if isinstance(alerts.get("rules"), list) else None,
    }


def register_vantage_routes(app, owner_only):
    vantage = Blueprint("vantage", __name__, url_prefix="/api/vantage")

    @vantage.route("/summary", methods=["GET", "OPTIONS"])
    @owner_only
    def summary():
        if request.method == "OPTIONS":
            return "", 204, {"Allow": "GET, HEAD, OPTIONS"}
        configured_url = (app.config["VANTAGE_URL"] or "").strip()
        if not configured_url:
            return jsonify(configured=False, status="unconfigured", public_url="", summary=None)

        base = http_url(configured_url)
        public_url = http_url(app.config["VANTAGE_PUBLIC_URL"] or base)
        if not base or "?" in base or "#" in base:
            return jsonify(configured=True, status="unreachable", public_url=public_url, summary=None,
                           error="VANTAGE_URL must be an HTTP(S) base URL.")
        base = base.rstrip("/")
        try:
            data = fetch_object(f"{base}/api/summary")
        except UPSTREAM_ERRORS:
            return jsonify(configured=True, status="unreachable", public_url=public_url, summary=None,
                           error="The homepage server couldn’t reach Homelab Vantage.")

        alerts = as_object(data.get("alerts"))
        if not isinstance(alerts.get("rules"), list):
            try:
                alerts = fetch_object(f"{base}/api/alerts")
            except UPSTREAM_ERRORS:
                pass
        return jsonify(configured=True, status="connected", public_url=public_url,
                       summary=normalize_summary(data, alerts))

    app.register_blueprint(vantage)
