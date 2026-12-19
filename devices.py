"""Device boundary: replace MockDevices with a real integration, not the UI."""
import json
import re
import sqlite3
from pathlib import Path
from typing import Protocol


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
}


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
        if not isinstance(device, dict) or device.keys() != {"id", "name", "room", "kind"}:
            raise ValueError(f"Device {index} must have exactly id, name, room, and kind.")
        device_id = device["id"]
        if not isinstance(device_id, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", device_id):
            raise ValueError(f"Device {index}.id must use lowercase letters, digits, and single hyphens between words.")
        if device_id in devices:
            raise ValueError(f"Device {index}.id is already used.")
        for field in ("name", "room"):
            if not isinstance(device[field], str) or not device[field].strip():
                raise ValueError(f"Device {index}.{field} must be non-empty text.")
        kind = device["kind"]
        if not isinstance(kind, str) or kind not in DEVICE_DEFAULTS:
            raise ValueError(f"Device {index}.kind must be light, climate, or fan.")
        devices[device_id] = {**device, **DEVICE_DEFAULTS[kind]}
    if demo_defaults:
        for seed in SEED_DEVICES:
            device = devices.get(seed["id"])
            if device is not None and device["kind"] == seed["kind"]:
                device.update({key: seed[key] for key in DEVICE_DEFAULTS[seed["kind"]]})
    return list(devices.values())


class DeviceAdapter(Protocol):
    def list_devices(self) -> list[dict]: ...
    def update(self, device_id: str, changes: dict) -> dict: ...
    def scene(self, name: str) -> list[dict]: ...


class MockDevices:
    """Persistent, thread-safe-per-operation demo adapter; never talks to hardware."""

    def __init__(self, database, inventory):
        self.database = str(database)
        self.device_ids = dict.fromkeys(device["id"] for device in inventory)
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
        if name not in {"morning", "evening", "away"}:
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
