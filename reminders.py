"""Publish owner-only House to-do reminders to ntfy."""
import re
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime, timezone
from urllib.request import Request, build_opener

from flask import jsonify, request

from monitoring import base_url
from vantage import TIMEOUT, UPSTREAM_ERRORS, NoRedirects, http_url

DEFAULT_INTERVAL = 60
PUBLISH_ERROR = "Couldn't send an alert to ntfy. Check the server settings and topic permissions."
DB_ERROR = "Couldn't check House to-dos. Try again later."
DUE_TASKS = """FROM tasks AS task
    LEFT JOIN todo_reminder_alerts AS alert ON alert.task_id = task.id AND alert.due_date = task.due_date
    WHERE task.done = 0 AND task.due_date <= ?"""


def reminder_settings(config):
    base = base_url(config["NTFY_URL"])
    topic = config["NTFY_REMINDERS_TOPIC"].strip() or config["NTFY_TOPIC"].strip()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", topic):
        topic = ""
    enabled = str(config["NTFY_REMINDERS_ENABLED"]).strip().lower() not in {"false", "0", "no"}
    try:
        interval = int(config["NTFY_REMINDERS_INTERVAL_MINUTES"])
    except (TypeError, ValueError):
        interval = DEFAULT_INTERVAL
    return {"base": base, "configured": bool(base and topic), "topic": topic, "enabled": enabled,
            "public_url": http_url(config["NTFY_PUBLIC_URL"]) or base,
            "interval_minutes": min(1440, max(5, interval))}


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def publish(settings, token, title, body, priority, tags):
    headers = {"Title": title, "Priority": str(priority), "Tags": tags,
               "Content-Type": "text/plain; charset=utf-8"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = Request(f"{settings['base']}/{settings['topic']}", data=body.encode("utf-8"),
                  headers=headers, method="POST")
    with build_opener(NoRedirects()).open(req, timeout=TIMEOUT) as response:
        if not 200 <= response.status < 300:
            raise ValueError("ntfy did not accept the alert")
    return timestamp()


class ReminderChecker:
    def __init__(self, config, database, house_today):
        self.config = config
        self.database = database
        self.house_today = house_today
        self.lock = threading.Lock()
        self.result = {"last_checked": None, "last_error": None}

    def status(self, settings):
        today = self.house_today().isoformat()
        with closing(sqlite3.connect(self.database)) as db:
            due, pending = db.execute(f"SELECT COUNT(*), COUNT(*) - COUNT(alert.task_id) {DUE_TASKS}",
                                      (today,)).fetchone()
            last_sent, = db.execute("SELECT MAX(sent_at) FROM todo_reminder_alerts").fetchone()
        return {key: settings[key] for key in ("configured", "enabled", "topic", "public_url", "interval_minutes")} | {
            "due_count": due, "pending_count": pending, "last_sent": last_sent, **self.result,
        }

    def check(self, settings):
        with self.lock:
            checked = timestamp()
            try:
                result = self.check_tasks(settings)
            except sqlite3.Error:
                self.result = {"last_checked": checked, "last_error": DB_ERROR}
                raise
            self.result = {"last_checked": checked, "last_error": PUBLISH_ERROR if result["failed"] else None}
            return result

    def check_tasks(self, settings):
        today = self.house_today().isoformat()
        token = self.config["NTFY_TOKEN"].strip()
        checked = sent = failed = 0
        with closing(sqlite3.connect(self.database)) as db:
            pending = db.execute(f"SELECT task.id, task.due_date {DUE_TASKS} AND alert.task_id IS NULL "
                                 "ORDER BY task.due_date, task.id", (today,)).fetchall()
            for task_id, due_date in pending:
                with db:
                    # Recheck under SQLite's write lock so overlapping checks can't send the same cycle.
                    db.execute("BEGIN IMMEDIATE")
                    task = db.execute(f"SELECT task.title, task.detail {DUE_TASKS} AND alert.task_id IS NULL "
                                      "AND task.id = ? AND task.due_date = ?", (today, task_id, due_date)).fetchone()
                    if task is None:
                        continue
                    checked += 1
                    title, detail = task
                    overdue = due_date < today
                    body = f"{title}\n{'Overdue since' if overdue else 'Due today'}: {due_date}"
                    if detail:
                        body += f"\n\n{detail}"
                    try:
                        sent_at = publish(settings, token, "House to-do overdue" if overdue else "House to-do due",
                                          body, 4 if overdue else 3, "house,warning" if overdue else "house,calendar")
                    except UPSTREAM_ERRORS:
                        failed += 1
                        continue
                    db.execute("INSERT INTO todo_reminder_alerts (task_id, due_date, sent_at) VALUES (?, ?, ?)",
                               (task_id, due_date, sent_at))
                    sent += 1
        return {"checked": checked, "sent": sent, "failed": failed}

    def run(self):
        settings = reminder_settings(self.config)
        while settings["configured"] and settings["enabled"]:
            try:
                self.check(settings)
            except sqlite3.Error:
                pass
            time.sleep(settings["interval_minutes"] * 60)
            settings = reminder_settings(self.config)


def register_reminder_routes(app, database, owner_only, house_today):
    checker = ReminderChecker(app.config, database, house_today)

    @app.route("/api/maintenance/reminders/status", methods=["GET", "OPTIONS"])
    @owner_only
    def reminder_status():
        if request.method == "OPTIONS":
            return "", 204, {"Allow": "GET, HEAD, OPTIONS"}
        try:
            return jsonify(checker.status(reminder_settings(app.config)))
        except sqlite3.Error:
            return jsonify(error=DB_ERROR), 503

    @app.route("/api/maintenance/reminders/test", methods=["POST", "OPTIONS"])
    @owner_only
    def test_reminder():
        if request.method == "OPTIONS":
            return "", 204, {"Allow": "POST, OPTIONS"}
        settings = reminder_settings(app.config)
        if not settings["configured"]:
            return jsonify(error="House to-do reminders aren't configured."), 400
        try:
            sent_at = publish(settings, app.config["NTFY_TOKEN"].strip(), "House to-do reminders",
                              "This is a test alert from House to-dos.", 3, "house")
        except UPSTREAM_ERRORS:
            return jsonify(error=PUBLISH_ERROR), 502
        return jsonify(ok=True, topic=settings["topic"], sent_at=sent_at)

    @app.route("/api/maintenance/reminders/check", methods=["POST", "OPTIONS"])
    @owner_only
    def check_reminders():
        if request.method == "OPTIONS":
            return "", 204, {"Allow": "POST, OPTIONS"}
        settings = reminder_settings(app.config)
        if not settings["configured"]:
            return jsonify(error="House to-do reminders aren't configured."), 400
        try:
            return jsonify(ok=True, **checker.check(settings))
        except sqlite3.Error:
            return jsonify(error=DB_ERROR), 503

    settings = reminder_settings(app.config)
    if not app.testing and settings["configured"] and settings["enabled"] and "todo_reminder_worker" not in app.extensions:
        worker = threading.Thread(target=checker.run, name="todo-reminders", daemon=True)
        app.extensions["todo_reminder_worker"] = worker
        worker.start()
