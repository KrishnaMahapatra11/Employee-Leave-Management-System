from __future__ import annotations

from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from leaves.models import LeaveRequest

APPROVED_STATUSES = {
    LeaveRequest.Status.ACTIVE,
    LeaveRequest.Status.COMPLETED,
    "approved",  # legacy status value
}

LOW_MAX = 2
MEDIUM_MAX = 5


def _month_bounds(year: int, month: int) -> tuple[date, date]:
    start = date(year, month, 1)
    end = date(year, month, monthrange(year, month)[1])
    return start, end


def _level_for_count(count: int) -> str:
    if count <= 0:
        return "none"
    if count <= LOW_MAX:
        return "low"
    if count <= MEDIUM_MAX:
        return "medium"
    return "high"


def build_leave_heatmap(*, month: int, year: int, include_details: bool = False) -> dict[str, Any]:
    """
    Build month-wise leave heatmap payload for approved leaves.

    Returns:
      {
        "month": 3,
        "year": 2026,
        "days": [{"day": 1, "date": "2026-03-01", "count": 0, "level": "none", ...}],
        "count_by_date": {"2026-03-01": 0, ...},
        "peak_count": 5,
        "peak_dates": ["2026-03-13"],
      }
    """
    month_start, month_end = _month_bounds(year, month)

    # Initialize all days with zero so frontend always gets a complete grid for the month.
    day_counts: dict[str, int] = {}
    cursor = month_start
    while cursor <= month_end:
        day_counts[cursor.isoformat()] = 0
        cursor += timedelta(days=1)

    qs = (
        LeaveRequest.objects.filter(
            status__in=list(APPROVED_STATUSES),
            start_date__lte=month_end,
            end_date__gte=month_start,
        )
        .select_related("employee", "leave_type")
        .only(
            "id",
            "start_date",
            "end_date",
            "status",
            "employee__first_name",
            "employee__last_name",
            "employee__username",
            "leave_type__name",
        )
        .order_by("start_date", "id")
    )

    detail_names: dict[str, set[str]] = defaultdict(set)
    detail_types: dict[str, set[str]] = defaultdict(set)

    for req in qs.iterator(chunk_size=300):
        current = max(req.start_date, month_start)
        last = min(req.end_date, month_end)
        employee_name = (f"{req.employee.first_name} {req.employee.last_name}".strip() or req.employee.username)
        leave_type_name = req.leave_type.name

        while current <= last:
            key = current.isoformat()
            day_counts[key] = day_counts.get(key, 0) + 1

            if include_details:
                detail_names[key].add(employee_name)
                detail_types[key].add(leave_type_name)

            current += timedelta(days=1)

    peak_count = max(day_counts.values(), default=0)
    peak_dates = [d for d, c in day_counts.items() if c == peak_count and peak_count > 0]

    days: list[dict[str, Any]] = []
    for idx in range(1, monthrange(year, month)[1] + 1):
        day_date = date(year, month, idx)
        iso = day_date.isoformat()
        count = day_counts.get(iso, 0)

        row: dict[str, Any] = {
            "day": idx,
            "date": iso,
            "count": count,
            "level": _level_for_count(count),
            "is_peak": count > 0 and count == peak_count,
        }

        if include_details:
            row["employees"] = sorted(detail_names.get(iso, set()))
            row["leave_types"] = sorted(detail_types.get(iso, set()))

        days.append(row)

    return {
        "month": month,
        "year": year,
        "days": days,
        "count_by_date": day_counts,
        "peak_count": peak_count,
        "peak_dates": peak_dates,
        "legend": {
            "none": "No leave",
            "low": "Low leave (1-2)",
            "medium": "Moderate leave (3-5)",
            "high": "High leave risk (6+)",
        },
    }
