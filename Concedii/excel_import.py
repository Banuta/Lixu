"""Citirea workbook-ului „Concedii <an>.xlsx” (foaia Total + 12 foi lunare).

Structura așteptată, aceeași ca la importul inițial:
- foaia „Total”: de la rândul 6, B = nume, C = zile CO acordate, E = CO luate, G = rămase;
- foile lunare (Ian … Dec), în ordine după „Total”: rândul 5 are numărul zilei în C:AG,
  rândurile angajaților au aceleași numere ca în „Total”; tipul absenței este culoarea celulei,
  iar valoarea 0,5 înseamnă jumătate de zi.
"""
from __future__ import annotations

import datetime as dt
from typing import BinaryIO

from openpyxl import load_workbook

FIRST_EMPLOYEE_ROW = 6
DAY_HEADER_ROW = 5
FIRST_DAY_COLUMN = 3  # C
LAST_DAY_COLUMN = 33  # AG

# Nuanțele folosite în workbook. Albastrul CO apare în mai multe tonuri de la o lună la alta.
REFERENCE_COLORS = {
    "CO": ["8EAADB", "9FC5E8", "9CC2E5", "BDD7EE", "6FA8DC"],
    "CM": ["D5A6BD"],
    "CFP": ["FFE599"],
    "REMOTE": ["B6D7A8"],
    "ALTELE": ["DD7E6B"],
}
MAX_COLOR_DISTANCE = 40


def _rgb(hex_color: str) -> tuple[int, int, int]:
    return int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)


def _cell_color(cell) -> str | None:
    fill = cell.fill
    if fill is None or fill.fill_type != "solid":
        return None
    color = fill.fgColor
    if color is None or color.type != "rgb" or not isinstance(color.rgb, str):
        return None
    return color.rgb[-6:].upper()


def classify_color(hex_color: str | None) -> str | None:
    if not hex_color:
        return None
    red, green, blue = _rgb(hex_color)
    best_type, best_distance = None, None
    for leave_type, shades in REFERENCE_COLORS.items():
        for shade in shades:
            r, g, b = _rgb(shade)
            distance = ((red - r) ** 2 + (green - g) ** 2 + (blue - b) ** 2) ** 0.5
            if best_distance is None or distance < best_distance:
                best_type, best_distance = leave_type, distance
    return best_type if best_distance is not None and best_distance <= MAX_COLOR_DISTANCE else None


def _number(value) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(str(value).replace(",", "."))
    except ValueError:
        return None


def _clean_name(value) -> str:
    return " ".join(str(value or "").split())


def parse_workbook(stream: BinaryIO, year: int, is_nonworking) -> dict:
    """Întoarce angajații din workbook cu zilele colorate.

    `is_nonworking(date)` spune dacă o zi e weekend sau sărbătoare legală; zilele colorate
    pe asemenea date sunt raportate și ignorate, la fel ca în aplicație.
    """
    workbook = load_workbook(stream, data_only=True)
    sheet_names = workbook.sheetnames
    total_name = next((name for name in sheet_names if name.strip().casefold() == "total"), None)
    if not total_name:
        raise ValueError("Fișierul nu are foaia „Total”.")
    month_names = [name for name in sheet_names if name != total_name][:12]
    if len(month_names) != 12:
        raise ValueError("Fișierul trebuie să aibă foaia „Total” și 12 foi lunare (Ian … Dec).")

    total = workbook[total_name]
    employees = []
    warnings = []
    seen = set()
    for row in range(FIRST_EMPLOYEE_ROW, total.max_row + 1):
        name = _clean_name(total.cell(row, 2).value)
        if not name:
            used = _number(total.cell(row, 5).value) or 0
            if used:
                warnings.append(f"Rândul {row} din Total nu are nume, dar are {used:g} zile CO luate; a fost ignorat.")
            continue
        if name.casefold() in seen:
            warnings.append(f"„{name}” apare de două ori în Total (rândul {row}); s-a păstrat prima apariție.")
            continue
        seen.add(name.casefold())
        entitlement = _number(total.cell(row, 3).value)
        if entitlement is None:
            warnings.append(f"{name}: nu are zile acordate în Total!C{row}; s-a folosit 0.")
            entitlement = 0.0
        employees.append(
            {
                "source_row": row,
                "name": name,
                "entitlement": round(entitlement, 2),
                "excel_used": round(_number(total.cell(row, 5).value) or 0.0, 2),
                "excel_remaining": round(_number(total.cell(row, 7).value) or 0.0, 2),
                "events": [],
            }
        )

    by_row = {employee["source_row"]: employee for employee in employees}
    ignored_nonworking = 0
    for month_index, sheet_name in enumerate(month_names, 1):
        sheet = workbook[sheet_name]
        day_columns = {}
        for column in range(FIRST_DAY_COLUMN, LAST_DAY_COLUMN + 1):
            day = _number(sheet.cell(DAY_HEADER_ROW, column).value)
            if day is None or day != int(day):
                continue
            try:
                day_columns[column] = dt.date(year, month_index, int(day))
            except ValueError:
                continue
        for row, employee in by_row.items():
            month_name = _clean_name(sheet.cell(row, 2).value)
            if month_name and month_name.casefold() != employee["name"].casefold():
                warnings.append(
                    f"{sheet_name}!B{row} este „{month_name}”, iar în Total este „{employee['name']}”; s-a folosit rândul din Total."
                )
            for column, date in day_columns.items():
                cell = sheet.cell(row, column)
                leave_type = classify_color(_cell_color(cell))
                if not leave_type:
                    continue
                value = _number(cell.value)
                fraction = value if value is not None and 0 < value < 1 else 1.0
                if is_nonworking(date):
                    ignored_nonworking += 1
                    continue
                employee["events"].append({"date": date.isoformat(), "type": leave_type, "days": fraction})

    for employee in employees:
        employee["calendar_co"] = round(sum(e["days"] for e in employee["events"] if e["type"] == "CO"), 2)
        employee["adjustment"] = round(employee["excel_used"] - employee["calendar_co"], 2)
    if ignored_nonworking:
        warnings.append(f"{ignored_nonworking} celule colorate în weekend sau sărbători legale au fost ignorate.")
    return {"year": year, "employees": employees, "warnings": warnings}
