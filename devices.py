"""Device adapters for the owner workspace."""
import json
import math
import re
import sqlite3
from http.client import HTTPException
from pathlib import Path
from typing import Protocol
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


SEED_DEVICES = [
    {"id": "living-lamp", "name": "Reading lamp", "room": "Living room", "kind": "light", "on": True, "brightness": 65},
    {"id": "climate", "name": "Downstairs AC", "room": "Living room", "kind": "climate", "on": True, "temperature": 72, "target": 72, "mode": "cool"},
    {"id": "kitchen-lights", "name": "Pendant lights", "room": "Kitchen", "kind": "light", "on": True, "brightness": 80},
    {"id": "porch-light", "name": "Porch light", "room": "Outside", "kind": "light", "on": False, "brightness": 100},
    {"id": "bedroom-lamp", "name": "Bedside lamp", "room": "Bedroom", "kind": "light", "on": False, "brightness": 40},
    {"id": "office-fan", "name": "Ceiling fan", "room": "Office", "kind": "fan", "on": False, "speed": "low"},
]

DEVICE_DEFAULTS = {
    "light": {"on": False, "brightness": 100},
    "climate": {"on": True, "temperature": 72, "target": 72, "mode": "auto"},
    "fan": {"on": False, "speed": "low"},
    "plug": {"on": False},
}
SCENES = ("morning", "evening", "away")
ENTITY_DOMAINS = {"light": {"light"}, "climate": {"climate"}, "fan": {"fan", "switch"}, "plug": {"switch"}, "scene": {"scene"}}
FAN_PERCENTAGES = {"low": 33, "medium": 66, "high": 100}
HVAC_MODES = ("off", "heat", "cool", "heat_cool", "auto", "dry", "fan_only")


def load_device_inventory(path, *, demo_defaults=False):
    try:
        inventory = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return SEED_DEVICES
    except json.JSONDecodeError as error:
        raise ValueError(f"Invalid JSON at line {error.lineno}, column {error.colno}.") from error
    except (OSError, UnicodeDecodeError) as error:
        raise ValueError("The file must be readable UTF-8.") from error
    if not isinstance(inventory, list):
        raise ValueError("Expected a list of devices.")
    devices = {}
    for index, device in enumerate(inventory, start=1):
        if not isinstance(device, dict) or device.keys() - {"entity_id"} != {"id", "name", "room", "kind"}:
            raise ValueError(f"Device {index} must have id, name, room, and kind, and may have entity_id.")
        device_id = device["id"]
        if not isinstance(device_id, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", device_id):
            raise ValueError(f"Device {index}.id must use lowercase letters, digits, and single hyphens between words.")
        if device_id in devices:
            raise ValueError(f"Device {index}.id is already used.")
        for field in ("name", "room"):
            if not isinstance(device[field], str) or not device[field].strip():
                raise ValueError(f"Device {index}.{field} must be non-empty text.")
        kind = device["kind"]
        if not isinstance(kind, str) or kind not in ENTITY_DOMAINS:
            raise ValueError(f"Device {index}.kind must be light, climate, fan, plug, or scene.")
        if kind == "scene" and device_id not in SCENES:
            raise ValueError(f"Device {index}.id must be morning, evening, or away for a scene.")
        if "entity_id" in device:
            entity = device["entity_id"]
            if (not isinstance(entity, str) or not re.fullmatch(r"[a-z_]+\.[a-z0-9_]+", entity)
                    or entity.split(".")[0] not in ENTITY_DOMAINS[kind]):
                raise ValueError(f"Device {index}.entity_id must match its kind and use a valid Home Assistant entity ID.")
        devices[device_id] = {**device, **DEVICE_DEFAULTS.get(kind, {})}
    if demo_defaults:
        for seed in SEED_DEVICES:
            device = devices.get(seed["id"])
            if device is not None and device["kind"] == seed["kind"]:
                device.update({key: seed[key] for key in DEVICE_DEFAULTS[seed["kind"]]})
    return list(devices.values())


def automation_devices(inventory):
    return [{key: device[key] for key in ("id", "name", "room", "kind")} for device in inventory]


class DeviceAdapter(Protocol):
    def snapshot(self) -> dict: ...
    def automation_catalog(self) -> dict: ...
    def list_devices(self) -> list[dict]: ...
    def update(self, device_id: str, changes: dict) -> dict: ...
    def scene(self, name: str) -> list[dict]: ...


class MockDevices:
    """Persistent, thread-safe-per-operation demo adapter; never talks to hardware."""

    def __init__(self, database, inventory):
        inventory = [{key: value for key, value in device.items() if key != "entity_id"}
                     for device in inventory if device["kind"] != "scene"]
        self.database = str(database)
        self.device_ids = dict.fromkeys(device["id"] for device in inventory)
        self._automation_devices = automation_devices(inventory)
        with sqlite3.connect(self.database) as db:
            db.execute("CREATE TABLE IF NOT EXISTS devices (id TEXT PRIMARY KEY, state TEXT NOT NULL)")
            db.execute("BEGIN IMMEDIATE")
            for device in inventory:
                row = db.execute("SELECT state FROM devices WHERE id = ?", (device["id"],)).fetchone()
                previous = json.loads(row[0]) if row else {}
                saved = {}
                if previous.get("kind") == device["kind"]:
                    saved = {key: previous[key] for key in DEVICE_DEFAULTS[device["kind"]] if key in previous}
                db.execute("INSERT OR REPLACE INTO devices VALUES (?, ?)",
                           (device["id"], json.dumps({**device, **saved})))

    def snapshot(self):
        return {"provider": "mock", "health": "simulated", "scenes": list(SCENES), "devices": self.list_devices()}

    def automation_catalog(self):
        return {"devices": self._automation_devices, "scenes": list(SCENES)}

    def list_devices(self):
        with sqlite3.connect(self.database) as db:
            states = dict(db.execute("SELECT id, state FROM devices"))
            return [json.loads(states[device_id]) for device_id in self.device_ids]

    @staticmethod
    def validate(device, changes):
        allowed = {"on"}
        allowed |= {"brightness"} if device["kind"] == "light" else set()
        allowed |= {"target", "mode"} if device["kind"] == "climate" else set()
        allowed |= {"speed"} if device["kind"] == "fan" else set()
        if not changes or set(changes) - allowed:
            raise ValueError("Unsupported device setting.")
        for key, value in changes.items():
            if key == "on" and type(value) is not bool:
                raise ValueError("Power must be on or off.")
            if key in {"brightness", "target"}:
                low, high = (0, 100) if key == "brightness" else (60, 85)
                if type(value) is not int or not low <= value <= high:
                    raise ValueError(f"{key.capitalize()} must be a whole number from {low} to {high}.")
            if key == "mode" and value not in ("cool", "heat", "auto", "off"):
                raise ValueError("Choose a valid climate mode.")
            if key == "speed" and value not in ("low", "medium", "high"):
                raise ValueError("Choose a valid fan speed.")

    def update(self, device_id, changes):
        if device_id not in self.device_ids:
            raise KeyError(device_id)
        with sqlite3.connect(self.database, isolation_level="IMMEDIATE") as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT state FROM devices WHERE id = ?", (device_id,)).fetchone()
            if not row:
                raise KeyError(device_id)
            device = json.loads(row[0])
            self.validate(device, changes)
            device.update(changes)
            if device["kind"] == "light":
                if "brightness" in changes and "on" not in changes:
                    device["on"] = changes["brightness"] > 0
                # A power-on must produce light, even after dimming to zero.
                if device["on"] and device["brightness"] == 0:
                    device["brightness"] = 100
            if device["kind"] == "climate" and "mode" in changes:
                device["on"] = changes["mode"] != "off"
            db.execute("UPDATE devices SET state = ? WHERE id = ?", (json.dumps(device), device_id))
            return device

    def scene(self, name):
        if name not in SCENES:
            raise ValueError("Unknown scene.")
        with sqlite3.connect(self.database) as db:
            db.execute("BEGIN IMMEDIATE")
            for device_id, state in db.execute("SELECT id, state FROM devices").fetchall():
                if device_id not in self.device_ids:
                    continue
                device = json.loads(state)
                if device["kind"] == "light":
                    device["on"] = name != "away" and (name == "evening" or device["room"] != "Outside")
                    if device["on"]:
                        device["brightness"] = 45 if name == "evening" else 80
                elif device["kind"] == "climate":
                    device.update(target=78 if name == "away" else 72, mode="auto", on=True)
                elif device["kind"] == "fan":
                    device["on"] = False
                db.execute("UPDATE devices SET state = ? WHERE id = ?", (json.dumps(device), device_id))
        return self.list_devices()


class DeviceBackendError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def number(value):
    return value if type(value) is int or (type(value) is float and math.isfinite(value)) else None


class HomeAssistantAdapter:
    def __init__(self, url, token, inventory):
        url = url.strip().rstrip("/")
        try:
            parsed = urlsplit(url)
            valid = (parsed.scheme in {"http", "https"} and parsed.hostname
                     and parsed.username is None and parsed.password is None
                     and not any(char in url for char in "\\?#")
                     and not any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in url)
                     and (parsed.port is None or parsed.port > 0))
        except ValueError:
            valid = False
        if not valid:
            raise ValueError("HA_URL must be an absolute HTTP or HTTPS URL without credentials, a query, or a fragment.")
        if not token.isascii() or any(not 33 <= ord(char) <= 126 for char in token):
            raise ValueError("HA_TOKEN must be a Home Assistant access token without whitespace.")
        self.url = url
        self._token = token
        self._opener = build_opener(NoRedirect())
        self._devices = {device["id"]: device for device in inventory
                         if device["kind"] != "scene" and "entity_id" in device}
        self._scenes = {device["id"]: device["entity_id"] for device in inventory
                        if device["kind"] == "scene" and "entity_id" in device}

    def automation_catalog(self):
        return {"devices": automation_devices(self._devices.values()), "scenes": list(self._scenes)}

    def snapshot(self):
        data = {"provider": "home_assistant", "url": self.url, "scenes": list(self._scenes)}
        try:
            return {**data, "health": "connected", "devices": self.list_devices()}
        except DeviceBackendError as error:
            return {**data, "health": "unreachable", "devices": [], "detail": str(error)}

    def _request(self, path, data=None):
        headers = {"Authorization": f"Bearer {self._token}", "Accept": "application/json"}
        body = None
        if data is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(data).encode()
        try:
            with self._opener.open(Request(f"{self.url}/api/{path}", data=body, headers=headers), timeout=3) as response:
                if data is None:
                    return json.load(response)
        except HTTPError as error:
            error.close()
            if data is None and path.startswith("states/") and error.code == 404:
                raise DeviceBackendError("This entity was not found in Home Assistant. Check its mapping.") from None
            if data is not None and error.code in (400, 404, 422):
                raise DeviceBackendError("Home Assistant rejected this command.") from None
            raise DeviceBackendError("Could not connect to Home Assistant. Check its URL and access token.") from None
        except (OSError, ValueError, HTTPException):
            raise DeviceBackendError("Could not connect to Home Assistant. Check its URL and access token.") from None

    def _unit(self):
        config = self._request("config")
        units = config.get("unit_system") if isinstance(config, dict) else None
        unit = units.get("temperature") if isinstance(units, dict) else None
        if unit not in ("°F", "°C"):
            raise DeviceBackendError("Home Assistant did not report a supported temperature unit.")
        return unit

    def _present(self, device, record, unit=None):
        kind = device["kind"]
        result = {key: device[key] for key in ("id", "name", "room", "kind")}
        state = record.get("state")
        if (not isinstance(state, str) or state in ("unknown", "unavailable")
                or (kind == "plug" and state not in ("on", "off"))):
            return {**result, "on": False, "available": False}
        attrs = record.get("attributes")
        attrs = attrs if isinstance(attrs, dict) else {}
        result.update(on=state != "off", available=True)
        if kind == "light":
            brightness = number(attrs.get("brightness"))
            modes = attrs.get("supported_color_modes")
            dimmable = (any(mode not in ("onoff", "unknown") for mode in modes)
                        if isinstance(modes, list) else brightness is not None)
            result.update(dimmable=dimmable, brightness=round(brightness * 100 / 255)
                          if brightness is not None and 0 <= brightness <= 255 else None)
        elif kind == "climate":
            modes = attrs.get("hvac_modes")
            result.update(temperature=number(attrs.get("current_temperature")), target=number(attrs.get("temperature")),
                          target_min=number(attrs.get("min_temp")), target_max=number(attrs.get("max_temp")),
                          target_step=number(attrs.get("target_temp_step")) or 1, temperature_unit=unit,
                          mode=state if state in HVAC_MODES else None,
                          modes=[mode for mode in HVAC_MODES if isinstance(modes, list) and mode in modes])
        elif kind == "fan":
            domain = device["entity_id"].split(".")[0]
            features = attrs.get("supported_features")
            percentage = number(attrs.get("percentage"))
            has_speed = domain == "fan" and (bool(features & 1) if type(features) is int else percentage is not None)
            speed = None
            if percentage is not None and percentage > 0:
                speed = min(FAN_PERCENTAGES, key=lambda key: abs(FAN_PERCENTAGES[key] - percentage))
            result.update(has_speed=has_speed, speed=speed)
        return result

    def list_devices(self):
        records = self._request("states")
        if not isinstance(records, list):
            raise DeviceBackendError("Home Assistant did not return device states.")
        states = {item["entity_id"]: item for item in records
                  if isinstance(item, dict) and isinstance(item.get("entity_id"), str)}
        unit = self._unit() if any(device["kind"] == "climate" for device in self._devices.values()) else None
        return [self._present(device, states.get(device["entity_id"], {}), unit) for device in self._devices.values()]

    def _state(self, entity):
        state = self._request(f"states/{entity}")
        if not isinstance(state, dict):
            raise DeviceBackendError("Home Assistant did not return a device state.")
        return state

    def _service(self, entity, service, **data):
        domain = entity.split(".")[0]
        self._request(f"services/{domain}/{service}", {"entity_id": entity, **data})

    def update(self, device_id, changes):
        device = self._devices[device_id]
        entity, kind = device["entity_id"], device["kind"]
        state = self._state(entity)
        unit = self._unit() if kind == "climate" else None
        current = self._present(device, state, unit)
        if not current["available"]:
            raise DeviceBackendError("This device is unavailable in Home Assistant.")
        settings = {"light": {"brightness"}, "climate": {"target", "mode"}, "fan": {"speed"}, "plug": set()}
        if not changes or set(changes) - ({"on"} | settings[kind]):
            raise ValueError("Unsupported device setting.")
        on = changes.get("on")
        if "on" in changes and type(on) is not bool:
            raise ValueError("Power must be on or off.")
        if kind == "light":
            brightness = changes.get("brightness")
            if "brightness" in changes and (not current["dimmable"] or type(brightness) is not int or not 0 <= brightness <= 100):
                raise ValueError("Brightness must be supported and a whole number from 0 to 100.")
            if on is False or brightness == 0:
                self._service(entity, "turn_off")
            else:
                self._service(entity, "turn_on", **({"brightness_pct": brightness} if brightness is not None else {}))
        elif kind == "fan":
            speed = changes.get("speed")
            if "speed" in changes and (not current["has_speed"] or not isinstance(speed, str) or speed not in FAN_PERCENTAGES):
                raise ValueError("Choose a supported fan speed.")
            if on is False:
                self._service(entity, "turn_off")
                current["speed"] = None
            elif speed is not None:
                self._service(entity, "turn_on", percentage=FAN_PERCENTAGES[speed])
                current["speed"] = speed
            else:
                self._service(entity, "turn_on")
            return {**current, "on": on is not False}
        elif kind == "plug":
            self._service(entity, "turn_on" if on else "turn_off")
            return {**current, "on": on}
        else:
            target, mode = number(changes.get("target")), changes.get("mode")
            low, high = current["target_min"], current["target_max"]
            if "target" in changes and (current["target"] is None or None in (target, low, high) or not low <= target <= high):
                raise ValueError("Choose a target temperature within the thermostat's supported range.")
            if "mode" in changes and mode not in current["modes"]:
                raise ValueError("Choose a supported climate mode.")
            if mode is not None:
                self._service(entity, "set_hvac_mode", hvac_mode=mode)
            elif on is not None:
                self._service(entity, "turn_on" if on else "turn_off")
            if target is not None:
                self._service(entity, "set_temperature", temperature=target)
        return self._present(device, self._state(entity), unit)

    def scene(self, name):
        if name not in self._scenes:
            raise ValueError("This scene is not configured in Home Assistant.")
        entity = self._scenes[name]
        self._state(entity)
        self._service(entity, "turn_on")
        return self.list_devices()
