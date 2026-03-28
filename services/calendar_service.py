from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Dict, Any

from leaves.models import LeaveRequest
from services.holiday_service import get_month_holiday_map

APPROVED_STATUSES = {
    LeaveRequest.Status.ACTIVE,
    LeaveRequest.Status.COMPLETED,
    "approved",  # legacy value
}

PENDING_STATUSES = {LeaveRequest.Status.PENDING}
REJECTED_STATUSES = {LeaveRequest.Status.REJECTED}
CALENDAR_VISIBLE_STATUSES = APPROVED_STATUSES | PENDING_STATUSES | REJECTED_STATUSES


def _month_bounds(year: int, month: int) -> tuple[date, date]:
    start = date(year, month, 1)
    if month == 12:
        end = date(year + 1, 1, 1) - timedelta(days=1)
    else:
        end = date(year, month + 1, 1) - timedelta(days=1)
    return start, end


def _status_key(raw_status: str) -> str:
    status = str(raw_status or "").lower()
    if status in APPROVED_STATUSES:
        return "approved"
    if status in PENDING_STATUSES:
        return "pending"
    if status in REJECTED_STATUSES:
        return "rejected"
    return "other"


def _cell_with_flags(day_date: date, events: list[dict[str, Any]], holidays: list[dict[str, Any]]) -> dict[str, Any]:
    # Priority for display indicator in compact cells:
    # holiday > approved > pending > rejected
    indicator = "none"
    if holidays:
        indicator = "holiday"
    elif any(ev.get("status_key") == "approved" for ev in events):
        indicator = "approved"
    elif any(ev.get("status_key") == "pending" for ev in events):
        indicator = "pending"
    elif any(ev.get("status_key") == "rejected" for ev in events):
        indicator = "rejected"

    return {
        "date": day_date.isoformat(),
        "day": day_date.day,
        "indicator": indicator,
        "events": events,
        "holidays": holidays,
    }


def generate_month_calendar(month: int, year: int) -> dict[str, Any]:
    """
    Returns a compact 6x7 month matrix (Mon-first) for UI rendering.
    """
    month_start, month_end = _month_bounds(year, month)
    offset = month_start.weekday()  # Monday=0
    total_cells = 42

    days = []
    for index in range(total_cells):
        day_num = index - offset + 1
        if day_num < 1 or day_num > month_end.day:
            days.append({"date": None, "in_month": False})
            continue
        day_date = date(year, month, day_num)
        days.append({"date": day_date.isoformat(), "in_month": True})

    return {
        "month": f"{year:04d}-{month:02d}",
        "month_label": month_start.strftime("%B %Y"),
        "weekdays": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
        "cells": days,
    }


def get_holidays(month: int, year: int) -> dict[str, list[dict[str, Any]]]:
    return get_month_holiday_map(year=year, month=month)


def get_employee_calendar(user, month: int, year: int) -> dict[str, Any]:
    month_start, month_end = _month_bounds(year, month)
    holiday_map = get_holidays(month=month, year=year)

    qs = (
        LeaveRequest.objects.filter(
            employee=user,
            status__in=list(CALENDAR_VISIBLE_STATUSES),
            start_date__lte=month_end,
            end_date__gte=month_start,
        )
        .select_related("leave_type")
        .order_by("start_date", "id")
    )

    events_by_day: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for req in qs:
        cursor = max(req.start_date, month_start)
        stop = min(req.end_date, month_end)
        status_key = _status_key(req.status)
        while cursor <= stop:
            iso = cursor.isoformat()
            events_by_day[iso].append(
                {
                    "id": req.id,
                    "leave_type": req.leave_type.name,
                    "status": str(req.status or ""),
                    "status_key": status_key,
                    "start_date": req.start_date.isoformat(),
                    "end_date": req.end_date.isoformat(),
                }
            )
            cursor += timedelta(days=1)

    month_meta = generate_month_calendar(month=month, year=year)
    cells: list[dict[str, Any]] = []
    for c in month_meta["cells"]:
        if not c.get("in_month") or not c.get("date"):
            cells.append({"date": None, "in_month": False})
            continue
        day_date = date.fromisoformat(c["date"])
        day_events = events_by_day.get(c["date"], [])
        day_holidays = holiday_map.get(c["date"], [])
        row = _cell_with_flags(day_date, day_events, day_holidays)
        row["in_month"] = True
        cells.append(row)

    return {
        "role": "employee",
        "month": month_meta["month"],
        "month_label": month_meta["month_label"],
        "weekdays": month_meta["weekdays"],
        "cells": cells,
        "legend": {
            "approved": "Approved Leave",
            "pending": "Pending Leave",
            "rejected": "Rejected Leave",
            "holiday": "Holiday",
        },
    }


def get_admin_calendar(month: int, year: int) -> dict[str, Any]:
    month_start, month_end = _month_bounds(year, month)
    holiday_map = get_holidays(month=month, year=year)

    qs = (
        LeaveRequest.objects.filter(
            status__in=list(CALENDAR_VISIBLE_STATUSES),
            start_date__lte=month_end,
            end_date__gte=month_start,
        )
        .select_related("employee", "leave_type")
        .order_by("start_date", "id")
    )

    per_day_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for req in qs:
        cursor = max(req.start_date, month_start)
        stop = min(req.end_date, month_end)
        status_key = _status_key(req.status)
        employee_name = f"{req.employee.first_name} {req.employee.last_name}".strip() or req.employee.username
        while cursor <= stop:
            iso = cursor.isoformat()
            per_day_rows[iso].append(
                {
                    "request_id": req.id,
                    "employee_id": req.employee_id,
                    "employee_name": employee_name,
                    "leave_type": req.leave_type.name,
                    "status_key": status_key,
                }
            )
            cursor += timedelta(days=1)

    month_meta = generate_month_calendar(month=month, year=year)
    cells: list[dict[str, Any]] = []
    for c in month_meta["cells"]:
        if not c.get("in_month") or not c.get("date"):
            cells.append({"date": None, "in_month": False})
            continue

        day_date = date.fromisoformat(c["date"])
        day_rows = per_day_rows.get(c["date"], [])
        day_holidays = holiday_map.get(c["date"], [])

        unique_employee_names = sorted({row["employee_name"] for row in day_rows})
        approved_count = sum(1 for row in day_rows if row["status_key"] == "approved")
        pending_count = sum(1 for row in day_rows if row["status_key"] == "pending")
        rejected_count = sum(1 for row in day_rows if row["status_key"] == "rejected")

        row = _cell_with_flags(day_date, day_rows, day_holidays)
        row.update(
            {
                "in_month": True,
                "employee_count": len(unique_employee_names),
                "approved_count": approved_count,
                "pending_count": pending_count,
                "rejected_count": rejected_count,
                "busy_level": "high" if len(unique_employee_names) >= 5 else ("medium" if len(unique_employee_names) >= 3 else "low"),
                "employees": unique_employee_names[:10],
            }
        )
        cells.append(row)

    return {
        "role": "admin",
        "month": month_meta["month"],
        "month_label": month_meta["month_label"],
        "weekdays": month_meta["weekdays"],
        "cells": cells,
        "legend": {
            "approved": "Approved Leave",
            "pending": "Pending Leave",
            "rejected": "Rejected Leave",
            "holiday": "Holiday",
        },
    }


def map_leave_data(*, month: int, year: int, employee_id: int | None = None) -> dict[str, list[dict[str, Any]]]:
    """
    Returns per-day leave events clipped to selected month.
    Key: ISO date (YYYY-MM-DD)
    """
    month_start, month_end = _month_bounds(year, month)
    qs = LeaveRequest.objects.filter(
        status__in=CALENDAR_VISIBLE_STATUSES,
        start_date__lte=month_end,
        end_date__gte=month_start,
    ).select_related("employee", "leave_type")

    if employee_id:
        qs = qs.filter(employee_id=employee_id)

    mapped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for req in qs:
        current = max(req.start_date, month_start)
        end = min(req.end_date, month_end)
        while current <= end:
            mapped[current.isoformat()].append(
                {
                    "id": req.id,
                    "employee_id": req.employee_id,
                    "employee_username": req.employee.username,
                    "leave_type": req.leave_type.name,
                    "status": req.status,
                    "status_key": _status_key(req.status),
                    "start_date": req.start_date.isoformat(),
                    "end_date": req.end_date.isoformat(),
                }
            )
            current += timedelta(days=1)

    return dict(mapped)


def get_leave_heatmap_data(month: int, year: int) -> Dict[str, int]:
    """
    Returns daily leave intensity map for approved leave ranges in a month.
    Example: {"2026-04-01": 2, "2026-04-02": 5}
    """
    month_start, month_end = _month_bounds(year, month)

    qs = (
        LeaveRequest.objects.filter(
            status__in=APPROVED_STATUSES,
            start_date__lte=month_end,
            end_date__gte=month_start,
        )
        .values_list("employee_id", "start_date", "end_date")
        .order_by("start_date")
    )

    per_day_employee_ids = defaultdict(set)
    for employee_id, start_date, end_date in qs:
        current = max(start_date, month_start)
        end = min(end_date, month_end)
        while current <= end:
            per_day_employee_ids[current.isoformat()].add(employee_id)
            current += timedelta(days=1)

    return {day: len(employee_ids) for day, employee_ids in sorted(per_day_employee_ids.items())}


def get_department_heatmap(month: int, year: int) -> Dict[str, Dict[str, int]]:
    """
    Returns nested map by department and day.
    Example: {"Engineering": {"2026-04-01": 2, ...}, ...}
    """
    month_start, month_end = _month_bounds(year, month)

    qs = (
        LeaveRequest.objects.filter(
            status__in=APPROVED_STATUSES,
            start_date__lte=month_end,
            end_date__gte=month_start,
        )
        .exclude(employee__office_location__isnull=True)
        .exclude(employee__office_location__exact="")
        .values_list("employee__office_location", "employee_id", "start_date", "end_date")
    )

    department_daily_ids = defaultdict(lambda: defaultdict(set))
    for department, employee_id, start_date, end_date in qs:
        current = max(start_date, month_start)
        end = min(end_date, month_end)
        while current <= end:
            department_daily_ids[department][current.isoformat()].add(employee_id)
            current += timedelta(days=1)

    result: Dict[str, Dict[str, int]] = {}
    for department, day_map in department_daily_ids.items():
        result[department] = {day: len(employee_ids) for day, employee_ids in sorted(day_map.items())}
    return result
