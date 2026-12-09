from __future__ import annotations

import calendar
import csv
import datetime as dt
import json
import os
import shutil
import sqlite3
import tempfile
from contextlib import contextmanager
from io import BytesIO, StringIO
from pathlib import Path
from zoneinfo import ZoneInfo
from zipfile import ZIP_DEFLATED, ZipFile

from flask import Flask, Response, g, jsonify, render_template, request, url_for
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from excel_import import parse_workbook
from pdf_export import build_leave_pdf


ROOT = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DATA_DIR", ROOT / "data"))
DB_PATH = Path(os.environ.get("DATABASE_PATH", DATA_DIR / "concedii.sqlite3"))
SEED_PATH = ROOT / "data" / "initial_2026.json"
INSTANCE_LABEL = os.environ.get("APP_LABEL", "TEST")
app = Flask(__name__)
DATA_DIR.mkdir(parents=True, exist_ok=True)
APP_TIMEZONE = ZoneInfo("Europe/Bucharest")


def local_today() -> dt.date:
    return dt.datetime.now(APP_TIMEZONE).date()

LEAVE_TYPES = {
    "CO": {"label": "Odihnă (CO)", "color": "#8eaadb", "consumes": True},
    "CM": {"label": "Medical (CM)", "color": "#d5a6bd", "consumes": False},
    "CFP": {"label": "Fără plată (CFP)", "color": "#ffe599", "consumes": False},
    "REMOTE": {"label": "Remote", "color": "#b6d7a8", "consumes": False},
    "ALTELE": {"label": "Altele", "color": "#dd7e6b", "consumes": False},
}

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS teams (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL COLLATE NOCASE UNIQUE
);
CREATE TABLE IF NOT EXISTS employees (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL COLLATE NOCASE UNIQUE,
    active INTEGER NOT NULL DEFAULT 1,
    team_id INTEGER REFERENCES teams(id),
    role_label TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS entitlements (
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    year INTEGER NOT NULL,
    days REAL NOT NULL CHECK(days >= 0 AND days <= 366),
    PRIMARY KEY(employee_id, year)
);
CREATE TABLE IF NOT EXISTS leave_days (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    leave_date TEXT NOT NULL,
    leave_type TEXT NOT NULL,
    fraction REAL NOT NULL CHECK(fraction > 0 AND fraction <= 1),
    note TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'app',
    created_by TEXT NOT NULL DEFAULT 'Import Excel',
    approved_by TEXT NOT NULL DEFAULT 'Import Excel',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(employee_id, leave_date)
);
CREATE INDEX IF NOT EXISTS ix_leave_date ON leave_days(leave_date);
CREATE TABLE IF NOT EXISTS balance_adjustments (
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    year INTEGER NOT NULL,
    days_delta REAL NOT NULL,
    note TEXT NOT NULL,
    PRIMARY KEY(employee_id, year)
);
CREATE TABLE IF NOT EXISTS carryovers (
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    year INTEGER NOT NULL,
    days REAL NOT NULL CHECK(days >= -366 AND days <= 366),
    PRIMARY KEY(employee_id, year)
);
CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS activity_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_name TEXT NOT NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id INTEGER,
    details TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS leave_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    selected_dates TEXT NOT NULL,
    leave_type TEXT NOT NULL,
    fraction REAL NOT NULL CHECK(fraction > 0 AND fraction <= 1),
    note TEXT NOT NULL DEFAULT '',
    requested_by TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'approved', 'rejected')),
    decided_by TEXT NOT NULL DEFAULT '',
    decision_note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    decided_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_leave_requests_status ON leave_requests(status, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_activity_created ON activity_log(created_at DESC);
"""


def connect_db() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection


@contextmanager
def db_session():
    connection = connect_db()
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_db() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with db_session() as db:
        db.executescript(SCHEMA)
        employee_columns = {row[1] for row in db.execute("PRAGMA table_info(employees)")}
        if "team_id" not in employee_columns:
            db.execute("ALTER TABLE employees ADD COLUMN team_id INTEGER REFERENCES teams(id)")
        if "role_label" not in employee_columns:
            db.execute("ALTER TABLE employees ADD COLUMN role_label TEXT NOT NULL DEFAULT ''")
        leave_columns = {row[1] for row in db.execute("PRAGMA table_info(leave_days)")}
        if "created_by" not in leave_columns:
            db.execute("ALTER TABLE leave_days ADD COLUMN created_by TEXT NOT NULL DEFAULT 'Import Excel'")
        if "approved_by" not in leave_columns:
            db.execute("ALTER TABLE leave_days ADD COLUMN approved_by TEXT NOT NULL DEFAULT 'Import Excel'")
        if "created_at" not in leave_columns:
            db.execute("ALTER TABLE leave_days ADD COLUMN created_at TEXT NOT NULL DEFAULT ''")
            db.execute("UPDATE leave_days SET created_at = CURRENT_TIMESTAMP WHERE created_at = ''")
        if "entry_id" not in leave_columns:
            # Leagă fiecare zi de înregistrarea (concediul introdus) din care face parte.
            db.execute("ALTER TABLE leave_days ADD COLUMN entry_id INTEGER REFERENCES leave_requests(id)")
            for entry in db.execute("SELECT id, employee_id, selected_dates FROM leave_requests WHERE status = 'approved'").fetchall():
                for day in json.loads(entry["selected_dates"]):
                    db.execute(
                        "UPDATE leave_days SET entry_id = ? WHERE employee_id = ? AND leave_date = ? AND entry_id IS NULL AND source != 'excel'",
                        (entry["id"], entry["employee_id"], day),
                    )
        db.execute("CREATE INDEX IF NOT EXISTS ix_leave_entry ON leave_days(entry_id)")
        legacy_users = db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'users'").fetchone()
        if legacy_users:
            db.execute("DELETE FROM users")
        data = None
        if SEED_PATH.exists():
            data = json.loads(SEED_PATH.read_text(encoding="utf-8"))
            team_ids = {}
            for team_name in sorted({str(person.get("team", "")).strip() for person in data["employees"] if person.get("team")}):
                db.execute("INSERT OR IGNORE INTO teams(name) VALUES(?)", (team_name,))
            team_ids = {row["name"]: row["id"] for row in db.execute("SELECT id, name FROM teams")}
        seeded = db.execute("SELECT value FROM app_settings WHERE key = 'seed_2026'").fetchone()
        if seeded:
            if data:
                for person in data["employees"]:
                    if not person.get("team"):
                        continue
                    db.execute(
                        "UPDATE employees SET team_id = COALESCE(team_id, ?), role_label = CASE WHEN role_label = '' THEN ? ELSE role_label END WHERE name = ?",
                        (team_ids[person["team"]], person.get("role_label", ""), person["name"]),
                    )
            return
        if not data:
            db.execute("INSERT INTO app_settings(key, value) VALUES('seed_2026', 'missing')")
            return
        year = int(data["year"])
        for person in data["employees"]:
            cur = db.execute(
                "INSERT INTO employees(name, team_id, role_label) VALUES(?, ?, ?)",
                (person["name"], team_ids.get(person.get("team")), person.get("role_label", "")),
            )
            employee_id = cur.lastrowid
            db.execute(
                "INSERT INTO entitlements(employee_id, year, days) VALUES(?, ?, ?)",
                (employee_id, year, person["entitlement"]),
            )
            if abs(float(person.get("adjustment", 0))) > 0.001:
                adjustment = float(person["adjustment"])
                db.execute(
                    "INSERT INTO balance_adjustments(employee_id, year, days_delta, note) VALUES(?, ?, ?, ?)",
                    (
                        employee_id,
                        year,
                        adjustment,
                        "Reconciliere import Excel: totalul CO din foaia Total diferă de zilele albastre din calendar.",
                    ),
                )
            for event in person["events"]:
                db.execute(
                    "INSERT INTO leave_days(employee_id, leave_date, leave_type, fraction, note, source) VALUES(?, ?, ?, ?, '', 'excel')",
                    (employee_id, event["date"], event["type"], event["days"]),
                )
        db.execute("INSERT INTO app_settings(key, value) VALUES('seed_2026', 'complete')")


initialize_db()


@app.before_request
def load_current_user():
    g.user = {
        "id": None,
        "display_name": "Fără autentificare",
    }
    return None


def current_user_dict() -> dict | None:
    return getattr(g, "user", None)


def record_activity(
    db: sqlite3.Connection,
    action: str,
    entity_type: str,
    entity_id: int | None,
    details: str,
    actor_name: str | None = None,
) -> None:
    user = current_user_dict() or {}
    db.execute(
        "INSERT INTO activity_log(actor_name, action, entity_type, entity_id, details) VALUES(?, ?, ?, ?, ?)",
        (actor_name or user.get("display_name", "Sistem"), action, entity_type, entity_id, details),
    )


@app.get("/healthz")
def healthz():
    return jsonify({"status": "ok"})


@app.get("/")
def index():
    return render_template(
        "index.html",
        current_year=local_today().year,
        leave_types=LEAVE_TYPES,
        app_label=INSTANCE_LABEL,
    )


def parse_year(value: str | None) -> int:
    try:
        year = int(value or local_today().year)
    except (TypeError, ValueError):
        raise ValueError("Anul selectat nu este valid.")
    if year < 2000 or year > 2200:
        raise ValueError("Anul trebuie să fie între 2000 și 2200.")
    return year


def json_error(message: str, status: int = 400):
    return jsonify({"error": message}), status


def clean_days(value, maximum=366) -> float:
    try:
        days = float(value)
    except (TypeError, ValueError):
        raise ValueError("Numărul de zile trebuie să fie numeric.")
    if not 0 <= days <= maximum:
        raise ValueError(f"Numărul de zile trebuie să fie între 0 și {maximum}.")
    return round(days, 2)


def clean_carryover(value) -> float | None:
    """Zilele reportate din anul anterior; pot fi negative dacă angajatul a depășit soldul."""
    if value is None or str(value).strip() == "":
        return None
    try:
        days = float(str(value).replace(",", "."))
    except ValueError:
        raise ValueError("Zilele reportate trebuie să fie numerice.")
    if not -366 <= days <= 366:
        raise ValueError("Zilele reportate trebuie să fie între -366 și 366.")
    return round(days, 2)


def save_carryover(db: sqlite3.Connection, employee_id: int, year: int, days: float | None) -> None:
    if days is None:
        db.execute("DELETE FROM carryovers WHERE employee_id = ? AND year = ?", (employee_id, year))
    else:
        db.execute(
            "INSERT INTO carryovers(employee_id, year, days) VALUES(?, ?, ?) "
            "ON CONFLICT(employee_id, year) DO UPDATE SET days = excluded.days",
            (employee_id, year, days),
        )


def summary_for(year: int) -> dict:
    with db_session() as db:
        employees = db.execute(
            "SELECT e.id, e.name, e.team_id, e.role_label, t.name AS team_name FROM employees e "
            "LEFT JOIN teams t ON t.id = e.team_id WHERE e.active = 1 ORDER BY e.name COLLATE NOCASE",
        ).fetchall()
        employee_ids = [row["id"] for row in employees]
        id_clause = " AND employee_id IN (" + ",".join("?" for _ in employee_ids) + ")" if employee_ids else " AND 1 = 0"
        scope_params = tuple(employee_ids)
        quotas = {
            row["employee_id"]: float(row["days"])
            for row in db.execute("SELECT employee_id, days FROM entitlements WHERE year = ?" + id_clause, (year, *scope_params))
        }
        spent = {
            row["employee_id"]: float(row["amount"] or 0)
            for row in db.execute(
                "SELECT employee_id, SUM(fraction) AS amount FROM leave_days "
                "WHERE leave_type = 'CO' AND substr(leave_date, 1, 4) = ?" + id_clause + " GROUP BY employee_id",
                (str(year), *scope_params),
            )
        }
        separate_days = {
            (row["employee_id"], row["leave_type"]): float(row["amount"] or 0)
            for row in db.execute(
                "SELECT employee_id, leave_type, SUM(fraction) AS amount FROM leave_days "
                "WHERE leave_type IN ('CM', 'REMOTE') AND substr(leave_date, 1, 4) = ?" + id_clause + " "
                "GROUP BY employee_id, leave_type",
                (str(year), *scope_params),
            )
        }
        carryovers = {
            row["employee_id"]: float(row["days"])
            for row in db.execute("SELECT employee_id, days FROM carryovers WHERE year = ?" + id_clause, (year, *scope_params))
        }
        adjustments = {
            row["employee_id"]: {"days": float(row["days_delta"]), "note": row["note"]}
            for row in db.execute(
                "SELECT employee_id, days_delta, note FROM balance_adjustments WHERE year = ?" + id_clause, (year, *scope_params)
            )
        }
        result = []
        for employee in employees:
            employee_id = employee["id"]
            annual = quotas.get(employee_id, 0.0)
            carryover = carryovers.get(employee_id, 0.0)
            quota = annual + carryover
            adjustment = adjustments.get(employee_id, {"days": 0.0, "note": ""})
            consumed = round(spent.get(employee_id, 0.0) + adjustment["days"], 2)
            result.append(
                {
                    "id": employee_id,
                    "name": employee["name"],
                    "team_id": employee["team_id"],
                    "team_name": employee["team_name"] or "Nealocat",
                    "role_label": employee["role_label"],
                    "entitlement": round(quota, 2),
                    "annual": round(annual, 2),
                    "annual_set": employee_id in quotas,
                    "carryover": round(carryover, 2),
                    "carryover_set": employee_id in carryovers,
                    "consumed": consumed,
                    "calendar_co": round(spent.get(employee_id, 0.0), 2),
                    "medical_days": round(separate_days.get((employee_id, "CM"), 0.0), 2),
                    "remote_days": round(separate_days.get((employee_id, "REMOTE"), 0.0), 2),
                    "adjustment": round(adjustment["days"], 2),
                    "adjustment_note": adjustment["note"],
                    "remaining": round(quota - consumed, 2),
                }
            )
    return {
        "year": year,
        "employees": result,
        "totals": {
            "employees": len(result),
            "entitlement": round(sum(row["entitlement"] for row in result), 2),
            "consumed": round(sum(row["consumed"] for row in result), 2),
            "remaining": round(sum(row["remaining"] for row in result), 2),
            "adjustments": sum(abs(row["adjustment"]) > 0.001 for row in result),
        },
    }


@app.get("/api/summary")
def api_summary():
    try:
        year = parse_year(request.args.get("year"))
    except ValueError as exc:
        return json_error(str(exc))
    return jsonify(summary_for(year))


@app.get("/api/teams")
def api_teams():
    with db_session() as db:
        rows = db.execute("SELECT id, name FROM teams ORDER BY name COLLATE NOCASE").fetchall()
    return jsonify({"teams": [dict(row) for row in rows]})


@app.get("/api/activity")
def api_activity():
    try:
        limit = max(1, min(500, int(request.args.get("limit", 200))))
    except ValueError:
        limit = 200
    with db_session() as db:
        rows = db.execute(
            "SELECT id, actor_name, action, entity_type, entity_id, details, created_at FROM activity_log "
            "ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return jsonify({"activity": [dict(row) for row in rows]})


@app.get("/api/calendar")
def api_calendar():
    try:
        year = parse_year(request.args.get("year"))
        month = int(request.args.get("month", local_today().month))
        if not 1 <= month <= 12:
            raise ValueError("Luna selectată nu este validă.")
    except ValueError as exc:
        return json_error(str(exc))
    first = dt.date(year, month, 1)
    last_day = calendar.monthrange(year, month)[1]
    last = dt.date(year, month, last_day)
    with db_session() as db:
        sql = (
            "SELECT l.id, l.employee_id, e.name, l.leave_date, l.leave_type, l.fraction, l.note, l.source, l.created_by, l.approved_by "
            "FROM leave_days l JOIN employees e ON e.id = l.employee_id "
            "WHERE l.leave_date BETWEEN ? AND ?"
        )
        params = [first.isoformat(), last.isoformat()]
        sql += " ORDER BY l.leave_date, e.name COLLATE NOCASE"
        rows = db.execute(sql, params).fetchall()
    events = [
        {
            "id": row["id"],
            "employee_id": row["employee_id"],
            "name": row["name"],
            "date": row["leave_date"],
            "type": row["leave_type"],
            "label": LEAVE_TYPES.get(row["leave_type"], LEAVE_TYPES["ALTELE"])["label"],
            "fraction": float(row["fraction"]),
            "note": row["note"],
            "source": row["source"],
            "created_by": row["created_by"],
            "approved_by": row["approved_by"],
            "status": "approved",
        }
        for row in rows
    ]
    request_sql = (
        "SELECT r.id, r.employee_id, e.name, r.selected_dates, r.leave_type, r.fraction, r.note, r.requested_by "
        "FROM leave_requests r JOIN employees e ON e.id = r.employee_id "
        "WHERE r.status = 'pending' AND r.start_date <= ? AND r.end_date >= ?"
    )
    request_params = [last.isoformat(), first.isoformat()]
    with db_session() as db:
        pending_rows = db.execute(request_sql, request_params).fetchall()
    for row in pending_rows:
        for pending_date in json.loads(row["selected_dates"]):
            if first.isoformat() <= pending_date <= last.isoformat():
                events.append({
                    "id": f"pending-{row['id']}-{pending_date}",
                    "request_id": row["id"],
                    "employee_id": row["employee_id"],
                    "name": row["name"],
                    "date": pending_date,
                    "type": row["leave_type"],
                    "label": LEAVE_TYPES.get(row["leave_type"], LEAVE_TYPES["ALTELE"])["label"],
                    "fraction": float(row["fraction"]),
                    "note": row["note"],
                    "source": "request",
                    "created_by": row["requested_by"],
                    "approved_by": "",
                    "status": "pending",
                })
    events.sort(key=lambda item: (item["date"], item["name"].casefold(), item["status"]))
    holidays = romanian_public_holidays(year)
    blocked_dates = [
        (first + dt.timedelta(days=offset)).isoformat()
        for offset in range(last_day)
        if (first + dt.timedelta(days=offset)).weekday() >= 5
        or (first + dt.timedelta(days=offset)) in holidays
    ]
    return jsonify({"year": year, "month": month, "events": events, "blocked_dates": blocked_dates})


def monthly_report_for(year: int, month: int) -> dict:
    first = dt.date(year, month, 1)
    last = dt.date(year, month, calendar.monthrange(year, month)[1])
    with db_session() as db:
        employee_sql = "SELECT e.id, e.name, e.team_id, t.name AS team_name FROM employees e LEFT JOIN teams t ON t.id = e.team_id"
        employee_params = ()
        event_sql = (
            "SELECT l.employee_id, l.leave_date, l.leave_type, l.fraction, l.created_by, l.approved_by "
            "FROM leave_days l JOIN employees e ON e.id = l.employee_id WHERE l.leave_date BETWEEN ? AND ?"
        )
        event_params = [first.isoformat(), last.isoformat()]
        employees = db.execute(employee_sql + " ORDER BY e.name COLLATE NOCASE", employee_params).fetchall()
        events = db.execute(event_sql + " ORDER BY l.leave_date", event_params).fetchall()

    totals_by_employee = {
        employee["id"]: {
            "id": employee["id"],
            "name": employee["name"],
            "team_name": employee["team_name"] or "Nealocat",
            "CO": 0.0,
            "CM": 0.0,
            "REMOTE": 0.0,
            "dates": {"CO": [], "CM": [], "REMOTE": []},
            "entered_by": set(),
            "approved_by": set(),
        }
        for employee in employees
    }
    for event in events:
        leave_type = event["leave_type"]
        if leave_type not in {"CO", "CM", "REMOTE"}:
            continue
        entry = totals_by_employee.get(event["employee_id"])
        if not entry:
            continue
        fraction = float(event["fraction"])
        entry["entered_by"].add(event["created_by"] or "Import Excel")
        entry["approved_by"].add(event["approved_by"] or "Import Excel")
        entry[leave_type] = round(entry[leave_type] + fraction, 2)
        entry["dates"][leave_type].append(
            {"date": event["leave_date"], "fraction": fraction, "created_by": event["created_by"] or "Import Excel", "approved_by": event["approved_by"] or "Import Excel"}
        )

    rows = [
        employee for employee in totals_by_employee.values()
        if employee["CO"] or employee["CM"] or employee["REMOTE"]
    ]
    for employee in rows:
        employee["entered_by"] = ", ".join(sorted(employee["entered_by"], key=str.casefold))
        employee["approved_by"] = ", ".join(sorted(employee["approved_by"], key=str.casefold))
    summary = {
        "employees": len(rows),
        "employees_with_co": sum(employee["CO"] > 0 for employee in rows),
        "co_days": round(sum(employee["CO"] for employee in rows), 2),
        "medical_days": round(sum(employee["CM"] for employee in rows), 2),
        "remote_days": round(sum(employee["REMOTE"] for employee in rows), 2),
    }
    return {"year": year, "month": month, "start_date": first.isoformat(), "end_date": last.isoformat(), "summary": summary, "employees": rows}


@app.get("/api/monthly-report")
def api_monthly_report():
    try:
        year = parse_year(request.args.get("year"))
        month = int(request.args.get("month", local_today().month))
        if not 1 <= month <= 12:
            raise ValueError("Luna selectată nu este validă.")
    except ValueError as exc:
        return json_error(str(exc))
    return jsonify(monthly_report_for(year, month))


@app.get("/api/requests")
def api_leave_requests():
    sql = (
        "SELECT r.id, r.employee_id, e.name AS employee_name, t.name AS team_name, r.start_date, r.end_date, "
        "r.selected_dates, r.leave_type, r.fraction, r.note, r.requested_by, r.status, r.decided_by, "
        "r.decision_note, r.created_at, r.decided_at FROM leave_requests r "
        "JOIN employees e ON e.id = r.employee_id LEFT JOIN teams t ON t.id = e.team_id WHERE 1 = 1"
    )
    params = []
    sql += " ORDER BY r.id DESC LIMIT 500"
    with db_session() as db:
        rows = db.execute(sql, params).fetchall()
    requests_list = []
    for row in rows:
        item = dict(row)
        dates = json.loads(item.pop("selected_dates"))
        item["dates"] = dates
        item["days"] = round(len(dates) * float(item["fraction"]), 2)
        item["type_label"] = LEAVE_TYPES.get(item["leave_type"], LEAVE_TYPES["ALTELE"])["label"]
        requests_list.append(item)
    return jsonify({"requests": requests_list})


@app.post("/api/requests/<int:request_id>/approve")
def api_approve_leave_request(request_id: int):
    body = request.get_json(silent=True) or {}
    approver = str(body.get("approved_by", "")).strip()[:120]
    if not approver:
        return json_error("Completează numele persoanei care aprobă cererea.")
    with db_session() as db:
        request_row = db.execute(
            "SELECT r.*, e.name AS employee_name FROM leave_requests r JOIN employees e ON e.id = r.employee_id "
            "WHERE r.id = ?", (request_id,)
        ).fetchone()
        if not request_row:
            return json_error("Cererea nu a fost găsită.", 404)
        if request_row["status"] != "pending":
            return json_error("Doar cererile în așteptare pot fi aprobate.", 409)
        dates = json.loads(request_row["selected_dates"])
        placeholders = ",".join("?" for _ in dates)
        conflicts = db.execute(
            f"SELECT leave_date FROM leave_days WHERE employee_id = ? AND leave_date IN ({placeholders}) ORDER BY leave_date",
            (request_row["employee_id"], *dates),
        ).fetchall()
        if conflicts:
            return jsonify({"error": "Nu se poate aproba: angajatul are deja o absență aprobată în aceste date.", "dates": [row[0] for row in conflicts]}), 409
        db.executemany(
            "INSERT INTO leave_days(employee_id, leave_date, leave_type, fraction, note, source, created_by, approved_by, entry_id) "
            "VALUES(?, ?, ?, ?, ?, 'approved-request', ?, ?, ?)",
            [
                (request_row["employee_id"], day, request_row["leave_type"], request_row["fraction"], request_row["note"], request_row["requested_by"], approver, request_id)
                for day in dates
            ],
        )
        db.execute(
            "UPDATE leave_requests SET status = 'approved', decided_by = ?, decided_at = CURRENT_TIMESTAMP WHERE id = ?",
            (approver, request_id),
        )
        record_activity(
            db, "A aprobat cererea de concediu", "leave_request", request_id,
            f"{request_row['employee_name']} · {request_row['leave_type']} · {len(dates) * float(request_row['fraction']):g} zile solicitate de {request_row['requested_by']}",
            actor_name=approver,
        )
    return jsonify({"ok": True})


@app.post("/api/requests/<int:request_id>/reject")
def api_reject_leave_request(request_id: int):
    body = request.get_json(silent=True) or {}
    reason = str(body.get("reason", "")).strip()[:250]
    decider = str(body.get("decided_by", "")).strip()[:120]
    if not decider:
        return json_error("Completează numele persoanei care respinge cererea.")
    with db_session() as db:
        row = db.execute(
            "SELECT r.id, r.status, r.leave_type, r.requested_by, e.name AS employee_name, r.start_date, r.end_date "
            "FROM leave_requests r JOIN employees e ON e.id = r.employee_id WHERE r.id = ?", (request_id,)
        ).fetchone()
        if not row:
            return json_error("Cererea nu a fost găsită.", 404)
        if row["status"] != "pending":
            return json_error("Doar cererile în așteptare pot fi respinse.", 409)
        db.execute(
            "UPDATE leave_requests SET status = 'rejected', decided_by = ?, decision_note = ?, decided_at = CURRENT_TIMESTAMP WHERE id = ?",
            (decider, reason, request_id),
        )
        record_activity(
            db, "A respins cererea de concediu", "leave_request", request_id,
            f"{row['employee_name']} · {row['leave_type']} · {row['start_date']} – {row['end_date']} · solicitat de {row['requested_by']}" + (f" · motiv: {reason}" if reason else ""),
            actor_name=decider,
        )
    return jsonify({"ok": True})


@app.post("/api/employees")
def api_create_employee():
    body = request.get_json(silent=True) or {}
    name = str(body.get("name", "")).strip()
    if not name or len(name) > 120:
        return json_error("Introdu un nume cu maximum 120 de caractere.")
    try:
        year = parse_year(str(body.get("year", "")))
        entitlement = clean_days(body.get("entitlement", 0))
        carryover = clean_carryover(body.get("carryover"))
    except ValueError as exc:
        return json_error(str(exc))
    try:
        team_id = int(body.get("team_id")) if body.get("team_id") else None
    except (TypeError, ValueError):
        return json_error("Selectează o echipă validă.")
    if not team_id:
        return json_error("Asociază angajatul unei echipe.")
    try:
        with db_session() as db:
            if team_id and not db.execute("SELECT 1 FROM teams WHERE id = ?", (team_id,)).fetchone():
                return json_error("Echipa selectată nu a fost găsită.", 404)
            cursor = db.execute("INSERT INTO employees(name, team_id) VALUES(?, ?)", (name, team_id))
            db.execute(
                "INSERT INTO entitlements(employee_id, year, days) VALUES(?, ?, ?)",
                (cursor.lastrowid, year, entitlement),
            )
            save_carryover(db, cursor.lastrowid, year, carryover)
            record_activity(db, "A adăugat un angajat", "employee", cursor.lastrowid, f"{name} · {team_id or 'fără echipă'}")
    except sqlite3.IntegrityError:
        return json_error("Există deja un angajat cu acest nume.", 409)
    return jsonify({"ok": True})


@app.delete("/api/employees/<int:employee_id>")
def api_remove_employee(employee_id: int):
    with db_session() as db:
        employee = db.execute("SELECT name FROM employees WHERE id = ? AND active = 1", (employee_id,)).fetchone()
        cursor = db.execute(
            "UPDATE employees SET active = 0 WHERE id = ? AND active = 1",
            (employee_id,),
        )
        if cursor.rowcount == 0:
            return json_error("Angajatul activ nu a fost găsit.", 404)
        record_activity(db, "A eliminat un angajat", "employee", employee_id, employee["name"])
    return jsonify({"ok": True})


@app.post("/api/employees/<int:employee_id>/entitlement")
def api_update_entitlement(employee_id: int):
    body = request.get_json(silent=True) or {}
    name = str(body.get("name", "")).strip()
    if not name or len(name) > 120:
        return json_error("Introdu un nume cu maximum 120 de caractere.")
    try:
        year = parse_year(str(body.get("year", "")))
        entitlement = clean_days(body.get("entitlement", 0))
        carryover = clean_carryover(body.get("carryover"))
    except ValueError as exc:
        return json_error(str(exc))
    try:
        team_id = int(body.get("team_id")) if body.get("team_id") else None
    except (TypeError, ValueError):
        return json_error("Selectează o echipă validă.")
    if not team_id:
        return json_error("Asociază angajatul unei echipe.")
    with db_session() as db:
        exists = db.execute("SELECT id, name FROM employees WHERE id = ? AND active = 1", (employee_id,)).fetchone()
        if not exists:
            return json_error("Angajatul nu a fost găsit.", 404)
        duplicate = db.execute("SELECT 1 FROM employees WHERE name = ? COLLATE NOCASE AND id != ?", (name, employee_id)).fetchone()
        if duplicate:
            return json_error("Există deja un angajat cu acest nume.", 409)
        if team_id and not db.execute("SELECT 1 FROM teams WHERE id = ?", (team_id,)).fetchone():
            return json_error("Echipa selectată nu a fost găsită.", 404)
        db.execute("UPDATE employees SET name = ?, team_id = ? WHERE id = ?", (name, team_id, employee_id))
        db.execute(
            "INSERT INTO entitlements(employee_id, year, days) VALUES(?, ?, ?) "
            "ON CONFLICT(employee_id, year) DO UPDATE SET days = excluded.days",
            (employee_id, year, entitlement),
        )
        if "carryover" in body:
            save_carryover(db, employee_id, year, carryover)
        carry_text = f" + {carryover:g} reportate" if "carryover" in body and carryover is not None else ""
        record_activity(db, "A modificat angajatul", "employee", employee_id, f"{exists['name']} → {name} · {team_id or 'fără echipă'} · {entitlement:g} zile{carry_text} în {year}")
    return jsonify({"ok": True})


@app.get("/api/year-opening")
def api_year_opening():
    """Soldul cu care începe fiecare angajat anul ales: zile noi + zile reportate din anul anterior."""
    try:
        year = parse_year(request.args.get("year") or str(local_today().year + 1))
    except ValueError as exc:
        return json_error(str(exc))
    previous = {row["id"]: row for row in summary_for(year - 1)["employees"]}
    target = summary_for(year)["employees"]
    rows = []
    for employee in target:
        before = previous.get(employee["id"], {})
        remaining = before.get("remaining", 0.0)
        rows.append(
            {
                "id": employee["id"],
                "name": employee["name"],
                "team_name": employee["team_name"],
                "previous_entitlement": before.get("entitlement", 0.0),
                "previous_consumed": before.get("consumed", 0.0),
                "previous_remaining": remaining,
                "previous_annual": before.get("annual", 0.0),
                "annual": employee["annual"] if employee["annual_set"] else None,
                "carryover": employee["carryover"] if employee["carryover_set"] else None,
                "suggested_carryover": remaining,
            }
        )
    return jsonify({"year": year, "previous_year": year - 1, "employees": rows})


@app.post("/api/year-opening")
def api_save_year_opening():
    body = request.get_json(silent=True) or {}
    try:
        year = parse_year(str(body.get("year", "")))
    except ValueError as exc:
        return json_error(str(exc))
    rows = body.get("rows")
    if not isinstance(rows, list) or not rows:
        return json_error("Nu există rânduri de salvat.")
    cleaned = []
    for item in rows:
        try:
            employee_id = int(item.get("employee_id"))
            annual_raw = item.get("annual")
            annual = None if annual_raw is None or str(annual_raw).strip() == "" else clean_days(str(annual_raw).replace(",", "."))
            carryover = clean_carryover(item.get("carryover"))
        except (TypeError, ValueError, AttributeError) as exc:
            message = str(exc) if isinstance(exc, ValueError) and str(exc) else "Date invalide."
            return json_error(f"Rândul angajatului {item.get('name') or item.get('employee_id')}: {message}")
        cleaned.append((employee_id, annual, carryover))
    saved = 0
    with db_session() as db:
        active = {row["id"]: row["name"] for row in db.execute("SELECT id, name FROM employees WHERE active = 1")}
        for employee_id, annual, carryover in cleaned:
            if employee_id not in active:
                continue
            if annual is not None:
                db.execute(
                    "INSERT INTO entitlements(employee_id, year, days) VALUES(?, ?, ?) "
                    "ON CONFLICT(employee_id, year) DO UPDATE SET days = excluded.days",
                    (employee_id, year, annual),
                )
            save_carryover(db, employee_id, year, carryover)
            saved += 1
        record_activity(db, f"A stabilit soldurile de început pentru {year}", "year_opening", year, f"{saved} angajați")
    return jsonify({"ok": True, "saved": saved})


def backup_database(label: str) -> Path:
    """Copie a bazei în data/backups înainte de o operație mare (ex. import)."""
    backup_dir = DATA_DIR / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now(APP_TIMEZONE).strftime("%Y%m%d-%H%M%S")
    target_path = backup_dir / f"{label}-{stamp}.sqlite3"
    source = connect_db()
    target = sqlite3.connect(target_path)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()
    return target_path


def is_nonworking_day(day: dt.date) -> bool:
    return day.weekday() >= 5 or day in romanian_public_holidays(day.year)


def plan_excel_import(db: sqlite3.Connection, parsed: dict) -> dict:
    """Compară workbook-ul cu baza și întoarce ce s-ar schimba, fără să scrie nimic."""
    year = parsed["year"]
    year_prefix = str(year)
    employees_by_name = {
        row["name"].casefold(): row
        for row in db.execute("SELECT id, name, active, team_id FROM employees")
    }
    teams = {row["id"]: row["name"] for row in db.execute("SELECT id, name FROM teams")}
    plan_rows = []
    last_team_id = None
    for person in parsed["employees"]:
        existing = employees_by_name.get(person["name"].casefold())
        if existing and existing["team_id"]:
            last_team_id = existing["team_id"]
        team_id = existing["team_id"] if existing else last_team_id
        entry = {
            "name": person["name"],
            "source_row": person["source_row"],
            "employee_id": existing["id"] if existing else None,
            "status": "nou" if not existing else ("inactiv" if not existing["active"] else "existent"),
            "team_id": team_id,
            "team_name": teams.get(team_id, "Nealocat"),
            "entitlement_new": person["entitlement"],
            "entitlement_old": None,
            "excel_used": person["excel_used"],
            "calendar_co": person["calendar_co"],
            "adjustment": person["adjustment"],
            "events": person["events"],
            "added": 0,
            "removed": 0,
            "changed": 0,
            "kept_app_days": [],
        }
        if existing:
            old = db.execute(
                "SELECT days FROM entitlements WHERE employee_id = ? AND year = ?", (existing["id"], year)
            ).fetchone()
            entry["entitlement_old"] = float(old["days"]) if old else None
            current = {
                row["leave_date"]: (row["leave_type"], float(row["fraction"]), row["source"])
                for row in db.execute(
                    "SELECT leave_date, leave_type, fraction, source FROM leave_days "
                    "WHERE employee_id = ? AND substr(leave_date, 1, 4) = ?",
                    (existing["id"], year_prefix),
                )
            }
            incoming = {event["date"]: (event["type"], float(event["days"])) for event in person["events"]}
            for date, (leave_type, fraction) in incoming.items():
                old_entry = current.get(date)
                if old_entry is None:
                    entry["added"] += 1
                elif old_entry[2] != "excel":
                    entry["kept_app_days"].append(date)
                elif (old_entry[0], old_entry[1]) != (leave_type, fraction):
                    entry["changed"] += 1
            entry["removed"] = sum(
                1 for date, value in current.items() if value[2] == "excel" and date not in incoming
            )
        else:
            entry["added"] = len(person["events"])
        plan_rows.append(entry)

    in_excel = {person["name"].casefold() for person in parsed["employees"]}
    missing = [
        row["name"] for key, row in employees_by_name.items() if row["active"] and key not in in_excel
    ]
    summary = {
        "employees": len(plan_rows),
        "new_employees": sum(row["status"] == "nou" for row in plan_rows),
        "entitlement_changes": sum(
            row["entitlement_old"] is not None and abs(row["entitlement_old"] - row["entitlement_new"]) > 0.001
            for row in plan_rows
        ),
        "added": sum(row["added"] for row in plan_rows),
        "changed": sum(row["changed"] for row in plan_rows),
        "removed": sum(row["removed"] for row in plan_rows),
        "kept_app_days": sum(len(row["kept_app_days"]) for row in plan_rows),
        "co_used": round(sum(row["excel_used"] for row in plan_rows), 2),
        "entitlement": round(sum(row["entitlement_new"] for row in plan_rows), 2),
    }
    return {"year": year, "rows": plan_rows, "missing_from_excel": sorted(missing, key=str.casefold), "summary": summary, "warnings": parsed["warnings"]}


def apply_excel_import(db: sqlite3.Connection, plan: dict) -> None:
    year = plan["year"]
    note = "Reconciliere import Excel: totalul CO din foaia Total diferă de zilele albastre din calendar."
    for row in plan["rows"]:
        employee_id = row["employee_id"]
        if employee_id is None:
            employee_id = db.execute(
                "INSERT INTO employees(name, team_id) VALUES(?, ?)", (row["name"], row["team_id"])
            ).lastrowid
        db.execute(
            "INSERT INTO entitlements(employee_id, year, days) VALUES(?, ?, ?) "
            "ON CONFLICT(employee_id, year) DO UPDATE SET days = excluded.days",
            (employee_id, year, row["entitlement_new"]),
        )
        db.execute("DELETE FROM balance_adjustments WHERE employee_id = ? AND year = ?", (employee_id, year))
        if abs(row["adjustment"]) > 0.001:
            db.execute(
                "INSERT INTO balance_adjustments(employee_id, year, days_delta, note) VALUES(?, ?, ?, ?)",
                (employee_id, year, row["adjustment"], note),
            )
        db.execute(
            "DELETE FROM leave_days WHERE employee_id = ? AND source = 'excel' AND substr(leave_date, 1, 4) = ?",
            (employee_id, str(year)),
        )
        kept = set(row["kept_app_days"])
        db.executemany(
            "INSERT OR IGNORE INTO leave_days(employee_id, leave_date, leave_type, fraction, note, source) "
            "VALUES(?, ?, ?, ?, '', 'excel')",
            [
                (employee_id, event["date"], event["type"], event["days"])
                for event in row["events"]
                if event["date"] not in kept
            ],
        )
    summary = plan["summary"]
    record_activity(
        db,
        f"A importat Excel pentru {year}",
        "import",
        year,
        f"{summary['employees']} angajați ({summary['new_employees']} noi) · +{summary['added']} / ~{summary['changed']} / -{summary['removed']} zile",
    )


@app.post("/api/import-excel")
def api_import_excel():
    upload = request.files.get("file")
    if not upload or not upload.filename:
        return json_error("Alege fișierul Excel (.xlsx).")
    if not upload.filename.lower().endswith((".xlsx", ".xlsm")):
        return json_error("Fișierul trebuie să fie Excel (.xlsx).")
    try:
        year = parse_year(request.form.get("year"))
    except ValueError as exc:
        return json_error(str(exc))
    apply = request.form.get("mode") == "apply"
    try:
        parsed = parse_workbook(BytesIO(upload.read()), year, is_nonworking_day)
    except ValueError as exc:
        return json_error(str(exc))
    except Exception:
        return json_error("Fișierul nu a putut fi citit. Verifică dacă este workbook-ul de concedii salvat ca .xlsx.")
    if not parsed["employees"]:
        return json_error("Nu am găsit angajați în foaia Total (coloana B, de la rândul 6).")
    backup_path = None
    if apply:
        backup_path = backup_database(f"inainte-de-import-{year}")
    with db_session() as db:
        plan = plan_excel_import(db, parsed)
        if apply:
            apply_excel_import(db, plan)
    rows = [{key: value for key, value in row.items() if key != "events"} for row in plan["rows"]]
    return jsonify(
        {
            "applied": apply,
            "year": year,
            "summary": plan["summary"],
            "rows": rows,
            "missing_from_excel": plan["missing_from_excel"],
            "warnings": plan["warnings"],
            "backup": backup_path.name if backup_path else None,
        }
    )


def orthodox_easter(year: int) -> dt.date:
    a = year % 4
    b = year % 7
    c = year % 19
    d = (19 * c + 15) % 30
    e = (2 * a + 4 * b - d + 34) % 7
    month = (d + e + 114) // 31
    day = ((d + e + 114) % 31) + 1
    return dt.date(year, month, day) + dt.timedelta(days=13)


def romanian_public_holidays(year: int) -> set[dt.date]:
    fixed = {(1, 1), (1, 2), (1, 6), (1, 7), (1, 24), (5, 1), (6, 1), (8, 15), (11, 30), (12, 1), (12, 25), (12, 26)}
    holidays = {dt.date(year, month, day) for month, day in fixed}
    easter = orthodox_easter(year)
    holidays.update({easter - dt.timedelta(days=2), easter, easter + dt.timedelta(days=1), easter + dt.timedelta(days=49), easter + dt.timedelta(days=50)})
    return holidays


def selected_workdays(start: dt.date, end: dt.date) -> list[dt.date]:
    dates = []
    holidays = romanian_public_holidays(start.year)
    current = start
    while current <= end:
        if current.weekday() < 5 and current not in holidays:
            dates.append(current)
        current += dt.timedelta(days=1)
    return dates


@app.post("/api/leave")
def api_create_leave():
    body = request.get_json(silent=True) or {}
    try:
        employee_id = int(body.get("employee_id"))
        start = dt.date.fromisoformat(str(body.get("start_date", "")))
        end = dt.date.fromisoformat(str(body.get("end_date", "")))
        fraction = float(body.get("fraction", 1))
    except (TypeError, ValueError):
        return json_error("Completează angajatul, data și durata concediului.")
    leave_type = str(body.get("leave_type", ""))
    if leave_type not in LEAVE_TYPES:
        return json_error("Selectează un tip de concediu valid.")
    if start.year != end.year or end < start or (end - start).days > 366:
        return json_error("Intervalul trebuie să fie valid și să rămână în același an.")
    if fraction not in (0.5, 1.0):
        return json_error("Durata unei zile poate fi 0,5 sau 1 zi.")
    dates = selected_workdays(start, end)
    if not dates:
        return json_error("Nu se pot înregistra absențe în weekend sau în zilele de sărbătoare legală. Alege cel puțin o zi lucrătoare.")
    note = str(body.get("note", "")).strip()[:250]
    entered_by = str(body.get("entered_by", "")).strip()[:120]
    if not entered_by:
        return json_error("Completează numele persoanei care introduce concediul.")
    with db_session() as db:
        employee = db.execute("SELECT id, name, team_id FROM employees WHERE id = ? AND active = 1", (employee_id,)).fetchone()
        if not employee:
            return json_error("Angajatul selectat nu a fost găsit.", 404)
        placeholders = ",".join("?" for _ in dates)
        conflicts = db.execute(
            f"SELECT leave_date FROM leave_days WHERE employee_id = ? AND leave_date IN ({placeholders}) ORDER BY leave_date",
            (employee_id, *(day.isoformat() for day in dates)),
        ).fetchall()
        if conflicts:
            return jsonify({"error": "Angajatul are deja concediu sau absență în aceste date.", "dates": [row[0] for row in conflicts]}), 409
        requested_dates = [day.isoformat() for day in dates]
        cursor = db.execute(
            "INSERT INTO leave_requests(employee_id, start_date, end_date, selected_dates, leave_type, fraction, note, requested_by, status, decided_by, decided_at) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, 'approved', ?, CURRENT_TIMESTAMP)",
            (employee_id, start.isoformat(), end.isoformat(), json.dumps(requested_dates), leave_type, fraction, note, entered_by, entered_by),
        )
        entry_id = cursor.lastrowid
        db.executemany(
            "INSERT INTO leave_days(employee_id, leave_date, leave_type, fraction, note, source, created_by, approved_by, entry_id) "
            "VALUES(?, ?, ?, ?, ?, 'app', ?, ?, ?)",
            [(employee_id, day, leave_type, fraction, note, entered_by, entered_by, entry_id) for day in requested_dates],
        )
        record_activity(
            db,
            "A adăugat concediu",
            "leave_entry",
            entry_id,
            f"{employee['name']} · {leave_type} · {dates[0].isoformat()} – {dates[-1].isoformat()} · {len(dates) * fraction:g} zile",
            actor_name=entered_by,
        )
    return jsonify({"ok": True, "status": "added", "created": len(dates), "excluded": (end - start).days + 1 - len(dates)})


@app.delete("/api/leave/<int:leave_id>")
def api_delete_leave(leave_id: int):
    with db_session() as db:
        leave = db.execute(
            "SELECT l.employee_id, e.name, l.leave_date, l.leave_type, l.fraction FROM leave_days l "
            "JOIN employees e ON e.id = l.employee_id WHERE l.id = ?", (leave_id,)
        ).fetchone()
        cursor = db.execute("DELETE FROM leave_days WHERE id = ?", (leave_id,))
        if cursor.rowcount == 0:
            return json_error("Ziua de concediu nu a fost găsită.", 404)
        record_activity(
            db, "A șters concediu", "leave", leave["employee_id"],
            f"{leave['name']} · {leave['leave_type']} · {leave['leave_date']} · {float(leave['fraction']):g} zile",
        )
    return jsonify({"ok": True})


def next_workday(day: dt.date) -> dt.date:
    day += dt.timedelta(days=1)
    while day.weekday() >= 5 or day in romanian_public_holidays(day.year):
        day += dt.timedelta(days=1)
    return day


def leave_entries_for(year: int, employee_ids: list[int] | None = None) -> list[dict]:
    """Concediile anului ca perioade: fiecare concediu introdus în aplicație este o înregistrare;
    zilele din importul Excel sunt grupate în perioade de zile lucrătoare consecutive."""
    sql = (
        "SELECT l.id, l.employee_id, e.name, t.name AS team_name, l.leave_date, l.leave_type, l.fraction, l.note, "
        "l.source, l.created_by, l.entry_id, r.created_at AS entry_created_at, r.note AS entry_note, r.requested_by "
        "FROM leave_days l JOIN employees e ON e.id = l.employee_id LEFT JOIN teams t ON t.id = e.team_id "
        "LEFT JOIN leave_requests r ON r.id = l.entry_id WHERE substr(l.leave_date, 1, 4) = ?"
    )
    params: list = [str(year)]
    if employee_ids:
        sql += " AND l.employee_id IN (" + ",".join("?" for _ in employee_ids) + ")"
        params.extend(employee_ids)
    with db_session() as db:
        rows = db.execute(sql + " ORDER BY l.employee_id, l.leave_date", params).fetchall()

    def new_group(row, kind):
        return {
            "entry_id": row["entry_id"],
            "kind": kind,
            "employee_id": row["employee_id"],
            "name": row["name"],
            "team_name": row["team_name"] or "Nealocat",
            "type": row["leave_type"],
            "label": LEAVE_TYPES.get(row["leave_type"], LEAVE_TYPES["ALTELE"])["label"],
            "fraction": float(row["fraction"]),
            "dates": [],
            "days": 0.0,
            "note": (row["entry_note"] if row["entry_id"] else row["note"]) or "",
            "entered_by": (row["requested_by"] if row["entry_id"] else row["created_by"]) or "Import Excel",
            "entered_at": row["entry_created_at"] if row["entry_id"] else None,
        }

    groups: dict = {}
    runs: list[dict] = []
    open_runs: dict = {}
    for row in rows:
        if row["entry_id"]:
            group = groups.setdefault(("entry", row["entry_id"], row["leave_type"]), new_group(row, "app"))
        else:
            kind = "excel" if row["source"] == "excel" else "app"
            key = (row["employee_id"], row["leave_type"], float(row["fraction"]), row["source"], row["created_by"], row["note"])
            day = dt.date.fromisoformat(row["leave_date"])
            group = open_runs.get(key)
            if group is None or next_workday(dt.date.fromisoformat(group["dates"][-1])) != day:
                group = new_group(row, kind)
                runs.append(group)
                open_runs[key] = group
        group["dates"].append(row["leave_date"])
        group["days"] = round(group["days"] + float(row["fraction"]), 2)

    entries = list(groups.values()) + runs
    for entry in entries:
        entry["dates"].sort()
        entry["start"] = entry["dates"][0]
        entry["end"] = entry["dates"][-1]
        entry["sort_key"] = entry["entered_at"] or f"{entry['start']} 00:00:00"
    # Ce vine din Excel nu are dată de introducere: stă înaintea concediilor introduse în aplicație.
    entries.sort(key=lambda item: (item["entered_at"] is not None, item["sort_key"], item["start"], item["name"].casefold()))
    return entries


@app.get("/api/leave-entries")
def api_leave_entries():
    try:
        year = parse_year(request.args.get("year"))
        employee_id = int(request.args["employee_id"]) if request.args.get("employee_id") else None
    except ValueError as exc:
        return json_error(str(exc) or "Angajat invalid.")
    entries = leave_entries_for(year, [employee_id] if employee_id else None)
    leave_type = request.args.get("type")
    if leave_type in LEAVE_TYPES:
        entries = [entry for entry in entries if entry["type"] == leave_type]
    if request.args.get("source") in ("app", "excel"):
        entries = [entry for entry in entries if entry["kind"] == request.args["source"]]
    return jsonify({"year": year, "entries": entries})


@app.post("/api/leave-entries/delete")
def api_delete_leave_entry():
    body = request.get_json(silent=True) or {}
    try:
        employee_id = int(body.get("employee_id"))
        dates = [dt.date.fromisoformat(str(day)).isoformat() for day in body.get("dates") or []]
        entry_id = int(body["entry_id"]) if body.get("entry_id") else None
    except (TypeError, ValueError):
        return json_error("Concediul selectat nu este valid.")
    if not dates:
        return json_error("Concediul selectat nu are zile.")
    placeholders = ",".join("?" for _ in dates)
    with db_session() as db:
        employee = db.execute("SELECT name FROM employees WHERE id = ?", (employee_id,)).fetchone()
        if not employee:
            return json_error("Angajatul nu a fost găsit.", 404)
        sql = f"DELETE FROM leave_days WHERE employee_id = ? AND leave_date IN ({placeholders})"
        params = [employee_id, *dates]
        if entry_id:
            sql += " AND entry_id = ?"
            params.append(entry_id)
        else:
            sql += " AND entry_id IS NULL"
        deleted = db.execute(sql, params).rowcount
        if not deleted:
            return json_error("Concediul nu a fost găsit sau a fost deja șters.", 404)
        if entry_id and not db.execute("SELECT 1 FROM leave_days WHERE entry_id = ?", (entry_id,)).fetchone():
            db.execute("DELETE FROM leave_requests WHERE id = ?", (entry_id,))
        record_activity(
            db, "A șters concediu", "leave_entry", entry_id,
            f"{employee['name']} · {dates[0]} – {dates[-1]} · {deleted} zile din calendar",
        )
    return jsonify({"ok": True, "deleted": deleted})


@app.get("/export-concedii.pdf")
def export_leave_pdf():
    try:
        year = parse_year(request.args.get("year"))
        ids = [int(part) for part in request.args.get("ids", "").split(",") if part.strip()]
    except ValueError:
        return json_error("Selecția de angajați nu este validă.")
    summary = {row["id"]: row for row in summary_for(year)["employees"]}
    selected = [summary[employee_id] for employee_id in ids if employee_id in summary] if ids else sorted(summary.values(), key=lambda row: row["name"].casefold())
    if not selected:
        return json_error("Alege cel puțin un angajat.")
    entries = leave_entries_for(year, [row["id"] for row in selected])
    people = []
    for employee in selected:
        own = sorted((entry for entry in entries if entry["employee_id"] == employee["id"]), key=lambda item: (item["start"], item["sort_key"]))
        totals: dict = {}
        for entry in own:
            totals[entry["type"]] = round(totals.get(entry["type"], 0.0) + entry["days"], 2)
        people.append({"summary": employee, "entries": own, "totals": totals})
    pdf = build_leave_pdf(year, people, local_today())
    if len(selected) == 1:
        slug = "".join(char if char.isalnum() else "-" for char in selected[0]["name"]).strip("-").lower()
        filename = f"concedii-{year}-{slug}.pdf"
    else:
        filename = f"concedii-{year}-{len(selected)}-angajati.pdf"
    return Response(pdf, mimetype="application/pdf", headers={"Content-Disposition": f"attachment; filename={filename}"})


@app.get("/export.csv")
def export_csv():
    try:
        year = parse_year(request.args.get("year"))
    except ValueError as exc:
        return json_error(str(exc))
    summary = summary_for(year)
    output = StringIO()
    writer = csv.writer(output, delimiter=";")
    writer.writerow(["Nume angajat", "Zile CO anuale", "Zile reportate", "Zile CO acordate", "Zile CO consumate", "Sold rămas", "Zile medicale", "Zile Remote", "Ajustare Excel"])
    for employee in summary["employees"]:
        writer.writerow([employee["name"], employee["annual"], employee["carryover"], employee["entitlement"], employee["consumed"], employee["remaining"], employee["medical_days"], employee["remote_days"], employee["adjustment"]])
    filename = f"sold-concedii-{year}.csv"
    return Response(
        "\ufeff" + output.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@app.get("/export-monthly.xlsx")
def export_monthly_xlsx():
    try:
        year = parse_year(request.args.get("year"))
        month = int(request.args.get("month", local_today().month))
        if not 1 <= month <= 12:
            raise ValueError("Luna selectată nu este validă.")
    except ValueError as exc:
        return json_error(str(exc))
    report = monthly_report_for(year, month)

    month_names = ["Ianuarie", "Februarie", "Martie", "Aprilie", "Mai", "Iunie", "Iulie", "August", "Septembrie", "Octombrie", "Noiembrie", "Decembrie"]
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Raport lunar"
    sheet.merge_cells("A1:J1")
    sheet["A1"] = f"Raport concedii · {month_names[month - 1]} {year}"
    sheet["A1"].font = Font(name="Aptos Display", size=16, bold=True, color="FFFFFF")
    sheet["A1"].fill = PatternFill("solid", fgColor="142642")
    sheet["A1"].alignment = Alignment(vertical="center")
    sheet.row_dimensions[1].height = 30
    sheet.merge_cells("A2:J2")
    sheet["A2"] = (
        f"Total CO aprobat: {report['summary']['co_days']:g} zile · "
        f"Angajați cu CO: {report['summary']['employees_with_co']} · "
        "Medicalul și Remote sunt evidențiate separat."
    )
    sheet["A2"].font = Font(name="Aptos", size=11, color="333333")
    sheet["A2"].alignment = Alignment(vertical="center")
    sheet.row_dimensions[2].height = 23

    headers = ["Angajat", "Echipă", "CO (zile)", "Date CO", "Medical (zile)", "Date medicale", "Remote (zile)", "Date Remote", "Introdus de", "Aprobat de"]
    def date_list(entries: list[dict]) -> str:
        return ", ".join(
            f"{dt.date.fromisoformat(entry['date']).strftime('%d.%m.%Y')}"
            f"{' (½ zi)' if entry['fraction'] < 1 else ''}"
            for entry in entries
        )

    header_row = 4
    for column, label in enumerate(headers, 1):
        cell = sheet.cell(header_row, column, label)
        cell.font = Font(name="Aptos", size=10, bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="3978D1")
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    sheet.row_dimensions[header_row].height = 25

    for row_number, employee in enumerate(report["employees"], header_row + 1):
        values = [
            employee["name"], employee["team_name"], employee["CO"], date_list(employee["dates"]["CO"]), employee["CM"],
            date_list(employee["dates"]["CM"]), employee["REMOTE"], date_list(employee["dates"]["REMOTE"]), employee["entered_by"], employee["approved_by"],
        ]
        for column, value in enumerate(values, 1):
            cell = sheet.cell(row_number, column, value)
            cell.font = Font(name="Aptos", size=10, color="111111")
            cell.alignment = Alignment(vertical="top", wrap_text=column in {1, 2, 4, 6, 8, 9, 10})
            cell.border = Border(bottom=Side(style="hair", color="D9E0E8"))
            if column in {3, 5, 7}:
                cell.number_format = "0.##"

    total_row = header_row + len(report["employees"]) + 1
    totals = [
        "TOTAL",
        "",
        report["summary"]["co_days"],
        "",
        report["summary"]["medical_days"],
        "",
        report["summary"]["remote_days"],
        "",
        "",
        "",
    ]
    for column, value in enumerate(totals, 1):
        cell = sheet.cell(total_row, column, value)
        cell.font = Font(name="Aptos", size=10, bold=True, color="111111")
        cell.fill = PatternFill("solid", fgColor="EAF0F7")
        cell.alignment = Alignment(vertical="center")
    for column in (3, 5, 7):
        sheet.cell(total_row, column).number_format = "0.##"

    for column, width in enumerate([30, 18, 13, 36, 17, 36, 15, 36, 25, 25], 1):
        sheet.column_dimensions[chr(64 + column)].width = width
    sheet.freeze_panes = "A5"
    sheet.auto_filter.ref = f"A{header_row}:J{max(header_row, total_row - 1)}"
    sheet.sheet_view.showGridLines = False
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.print_title_rows = "1:4"

    buffer = BytesIO()
    workbook.save(buffer)
    filename = f"raport-concedii-{year}-{month:02d}.xlsx"
    return Response(
        buffer.getvalue(),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@app.get("/backup.zip")
def download_backup():
    source = connect_db()
    archive_buffer = BytesIO()
    try:
        with tempfile.TemporaryDirectory(prefix="concedii-backup-") as temp_dir:
            backup_path = Path(temp_dir) / "concedii.sqlite3"
            target = sqlite3.connect(backup_path)
            try:
                source.backup(target)
            finally:
                target.close()
            with ZipFile(archive_buffer, "w", ZIP_DEFLATED) as archive:
                archive.write(backup_path, arcname="concedii.sqlite3")
                archive.writestr(
                    "RESTORE.txt",
                    "BACKUP CALENDAR CONCEDII\n\n"
                    "Arhiva include baza completă a aplicației: angajați, echipe, solduri, "
                    "concedii aprobate, cereri în așteptare și istoricul lor, plus jurnalul de activitate. "
                    "Aplicația nu folosește conturi de logare.\n\n"
                    "RESTAURARE PE SYNOLOGY\n"
                    "1. Oprește proiectul calendarului din Container Manager.\n"
                    "2. Păstrează o copie a folderului data existent înainte de înlocuire.\n"
                    "3. Extrage arhiva. Copiază concedii.sqlite3 în folderul proiectului, în data/concedii.sqlite3.\n"
                    "4. Pornește proiectul. Aplicația va folosi datele restaurate fără autentificare.\n",
                )
        archive_buffer.seek(0)
        filename = f"backup-concedii-{local_today().isoformat()}.zip"
        return Response(
            archive_buffer.getvalue(),
            mimetype="application/zip",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )
    finally:
        source.close()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=False)
