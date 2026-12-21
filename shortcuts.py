import hmac

from flask import Blueprint, jsonify, request

from devices import DeviceAdapter, DeviceBackendError


def authorize_shortcuts(configured_token):
    scheme, _, supplied = request.headers.get("Authorization", "").partition(" ")
    supplied = supplied.strip()
    if (not configured_token or scheme.lower() != "bearer" or not supplied
            or not hmac.compare_digest(supplied.encode(), configured_token.encode())):
        return jsonify(error="A valid bearer token is required."), 401, {"WWW-Authenticate": "Bearer"}


def shortcuts_catalog(adapter: DeviceAdapter):
    catalog = adapter.automation_catalog()
    rooms = {}
    for device in catalog["devices"]:
        lights = rooms.setdefault(device["room"], [])
        if device["kind"] == "light":
            lights.append(device["id"])
    return {
        **catalog,
        "rooms": [{"name": name, "lights": lights} for name, lights in rooms.items()],
    }


def automation_changes(*optional):
    body = request.get_json()
    if not isinstance(body, dict) or body.keys() - {"action", *optional}:
        raise ValueError("Expected an action and supported device settings.")
    action = body.get("action")
    if action not in ("on", "off", "toggle"):
        raise ValueError("Action must be on, off, or toggle.")
    if "brightness" in body and (type(body["brightness"]) is not int or not 0 <= body["brightness"] <= 100):
        raise ValueError("Brightness must be a whole number from 0 to 100.")
    return action, {key: body[key] for key in optional if key in body}


def power_changes(on, settings):
    settings = dict(settings)
    if settings.get("brightness") == 0:
        on = False
    if not on:
        settings.pop("brightness", None)
    return {"on": on, **settings}


def create_shortcuts_blueprint(adapter: DeviceAdapter):
    blueprint = Blueprint("shortcuts", __name__, url_prefix="/api/shortcuts")

    @blueprint.errorhandler(ValueError)
    def invalid_settings(error):
        return jsonify(error=str(error)), 400

    @blueprint.errorhandler(DeviceBackendError)
    def unavailable(error):
        return jsonify(error=str(error), code="device_backend_error"), 503

    @blueprint.get("/status")
    def status():
        return jsonify(shortcuts_catalog(adapter))

    @blueprint.post("/rooms/lights")
    @blueprint.post("/rooms/<path:room>/lights")
    def room_lights(room=None):
        if room is None:
            room = request.args.get("room")
        action, settings = automation_changes("brightness")
        catalog = shortcuts_catalog(adapter)
        ids = next((item["lights"] for item in catalog["rooms"] if item["name"] == room), [])
        if not ids:
            return jsonify(error="No lights found in this room."), 404
        lights = [device for device in adapter.list_devices() if device["id"] in ids]
        if len(lights) != len(ids) or any(not light.get("available", True) for light in lights):
            raise DeviceBackendError("One or more lights in this room are unavailable.")
        on = action == "on" or (action == "toggle" and not any(light["on"] for light in lights))
        changes = power_changes(on, settings)
        for light in lights:
            adapter.update(light["id"], changes if light.get("dimmable", True) else {"on": changes["on"]})
        return jsonify(ok=True, message=f"{room} lights turned {'on' if changes['on'] else 'off'}", count=len(lights))

    @blueprint.post("/devices/<device_id>")
    def device(device_id):
        action, settings = automation_changes("brightness", "target")
        configured = next((item for item in adapter.automation_catalog()["devices"] if item["id"] == device_id), None)
        if not configured:
            return jsonify(error="Device not found."), 404
        if ("brightness" in settings and configured["kind"] != "light"
                or "target" in settings and configured["kind"] != "climate"):
            raise ValueError("Unsupported device setting.")
        on = action == "on"
        if action == "toggle":
            current = next((item for item in adapter.list_devices() if item["id"] == device_id), None)
            if not current or not current.get("available", True):
                raise DeviceBackendError("This device is unavailable.")
            on = not current["on"]
        changes = power_changes(on, settings)
        result = adapter.update(device_id, changes)
        return jsonify(ok=True, message=f"{result['name']} turned {'on' if changes['on'] else 'off'}", device_id=device_id)

    @blueprint.post("/scenes/<scene_id>")
    def scene(scene_id):
        if scene_id not in adapter.automation_catalog()["scenes"]:
            return jsonify(error="Scene not found."), 404
        adapter.scene(scene_id)
        return jsonify(ok=True, message=f"{scene_id.replace('-', ' ').capitalize()} scene triggered", scene_id=scene_id)

    return blueprint
