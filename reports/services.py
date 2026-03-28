from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Dict, Mapping

from django.contrib.auth import get_user_model
from django.db.models import Avg, Count, Q, Sum
from django.db.models.functions import TruncMonth

from leaves.models import LeaveBalance, LeaveRequest


APPROVED_STATUS_VALUES = {
    LeaveRequest.Status.ACTIVE,
    LeaveRequest.Status.COMPLETED,
    "approved",
}

LEAVE_CODE_NAMES = {
    "CL": ["casual leave", "casual", "cl"],
    "EL": ["earned leave", "earned", "el"],
    "ML": ["medical leave", "sick leave", "medical", "sick", "ml"],
}


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value.strip())
    except Exception:
        return None


def _map_leave_type_code(name: str) -> str | None:
    lowered = (name or "").strip().lower()
    for code, matches in LEAVE_CODE_NAMES.items():
        if lowered in matches:
            return code
    if "casual" in lowered:
        return "CL"
    if "earned" in lowered:
        return "EL"
    if "medical" in lowered or "sick" in lowered:
        return "ML"
    return None


def _approved_q() -> Q:
    return Q(status__in=list(APPROVED_STATUS_VALUES))


def _filtered_queryset(filters: Mapping[str, str] | None = None):
    filters = filters or {}
    qs = LeaveRequest.objects.select_related("employee", "leave_type")

    employee_id = (filters.get("employee") or "").strip()
    start_date = _parse_date(filters.get("start_date"))
    end_date = _parse_date(filters.get("end_date"))
    leave_type = (filters.get("leave_type") or "").strip().lower()
    status = (filters.get("status") or "").strip().lower()

    if employee_id:
        try:
            qs = qs.filter(employee_id=int(employee_id))
        except ValueError:
            pass

    if start_date:
        qs = qs.filter(start_date__gte=start_date)
    if end_date:
        qs = qs.filter(end_date__lte=end_date)

    if leave_type:
        if leave_type in {"cl", "el", "ml"}:
            names = LEAVE_CODE_NAMES[leave_type]
            q = Q()
            for n in names:
                q |= Q(leave_type__name__icontains=n)
            qs = qs.filter(q)
        else:
            qs = qs.filter(leave_type__name__icontains=leave_type)

    if status:
        if status == "approved":
            qs = qs.filter(_approved_q())
        elif status in {"pending", "rejected", "active", "completed", "cancelled"}:
            qs = qs.filter(status=status)

    return qs


def get_total_metrics(filters: Mapping[str, str] | None = None) -> Dict[str, float | int]:
    qs = _filtered_queryset(filters)
    User = get_user_model()

    total_leaves = qs.count()
    total_leave_days = float(qs.aggregate(total=Sum("requested_days"))["total"] or 0.0)
    total_users = User.objects.filter(role="employee", is_active=True).count()
    avg_leave_per_employee = round((total_leaves / total_users), 2) if total_users else 0.0

    active_users = User.objects.filter(role="employee", is_active=True, is_active_employee=True).count()
    inactive_users = User.objects.filter(role="employee").exclude(is_active=True, is_active_employee=True).count()

    return {
        "total_leaves": total_leaves,
        "total_leave_days": round(total_leave_days, 1),
        "total_users": total_users,
        "avg_leave_per_employee": avg_leave_per_employee,
        "active_users": active_users,
        "inactive_users": inactive_users,
    }


def get_leave_distribution(filters: Mapping[str, str] | None = None) -> Dict[str, Dict[str, float | int]]:
    qs = _filtered_queryset(filters)
    total = qs.count() or 1

    raw = {"CL": 0, "EL": 0, "ML": 0}
    for row in qs.values("leave_type__name").annotate(count=Count("id")):
        code = _map_leave_type_code(row["leave_type__name"])
        if code in raw:
            raw[code] += row["count"]

    result: Dict[str, Dict[str, float | int]] = {}
    for code, count in raw.items():
        result[code] = {
            "count": count,
            "percent": round((count * 100.0) / total, 2),
        }
    return result


def get_status_distribution(filters: Mapping[str, str] | None = None) -> Dict[str, Dict[str, float | int]]:
    qs = _filtered_queryset(filters)
    total = qs.count() or 1

    approved = qs.filter(_approved_q()).count()
    pending = qs.filter(status=LeaveRequest.Status.PENDING).count()
    rejected = qs.filter(status=LeaveRequest.Status.REJECTED).count()

    raw = {
        "Approved": approved,
        "Pending": pending,
        "Rejected": rejected,
    }
    result: Dict[str, Dict[str, float | int]] = {}
    for label, count in raw.items():
        result[label] = {
            "count": count,
            "percent": round((count * 100.0) / total, 2),
        }
    return result


def get_monthly_trend(filters: Mapping[str, str] | None = None) -> Dict[str, int]:
    qs = _filtered_queryset(filters)
    monthly = (
        qs.annotate(month=TruncMonth("start_date"))
        .values("month")
        .annotate(count=Count("id"))
        .order_by("month")
    )

    result: Dict[str, int] = {}
    for row in monthly:
        month = row["month"]
        if month:
            result[month.strftime("%b %Y")] = row["count"]
    return result


def get_top_employees(filters: Mapping[str, str] | None = None):
    qs = _filtered_queryset(filters)
    rows = (
        qs.values("employee_id", "employee__first_name", "employee__last_name", "employee__employee_id", "employee__email")
        .annotate(leave_count=Count("id"), leave_days=Sum("requested_days"))
        .order_by("-leave_count", "-leave_days")[:5]
    )

    output = []
    for row in rows:
        name = f"{row['employee__first_name']} {row['employee__last_name']}".strip() or row["employee__email"]
        output.append(
            {
                "employee_pk": row["employee_id"],
                "employee_id": row["employee__employee_id"] or "N/A",
                "name": name,
                "leave_count": row["leave_count"],
                "leave_days": float(row["leave_days"] or 0.0),
            }
        )
    return output


def get_department_stats(filters: Mapping[str, str] | None = None):
    qs = _filtered_queryset(filters)
    rows = (
        qs.values("employee__designation")
        .annotate(leave_count=Count("id"), leave_days=Sum("requested_days"))
        .order_by("-leave_count")
    )

    result = []
    for row in rows:
        result.append(
            {
                "designation": row["employee__designation"] or "Unassigned",
                "leave_count": row["leave_count"],
                "leave_days": float(row["leave_days"] or 0.0),
            }
        )
    return result


def get_utilization_rate(filters: Mapping[str, str] | None = None) -> Dict[str, float]:
    filters = filters or {}
    employee_id = (filters.get("employee") or "").strip()

    balances = LeaveBalance.objects.exclude(leave_type__name__iexact="Leave Without Pay").select_related("leave_type", "employee")
    if employee_id:
        try:
            balances = balances.filter(employee_id=int(employee_id))
        except ValueError:
            pass
    else:
        balances = balances.filter(employee__role="employee", employee__is_active=True)

    total_capacity = Decimal(str(balances.aggregate(total=Sum("leave_type__default_balance_days"))["total"] or 0))
    remaining = Decimal(str(balances.aggregate(total=Sum("days_available"))["total"] or 0))

    used = total_capacity - remaining
    if used < Decimal("0.0"):
        used = Decimal("0.0")

    utilization = (used * Decimal("100.0") / total_capacity) if total_capacity > Decimal("0") else Decimal("0.0")

    return {
        "used_leaves": float(round(used, 1)),
        "total_capacity": float(round(total_capacity, 1)),
        "utilization_percent": float(round(utilization, 2)),
    }


def get_insights(filters: Mapping[str, str] | None = None) -> Dict[str, str | float]:
    qs = _filtered_queryset(filters)
    total = qs.count()

    avg_duration = float(round(qs.aggregate(avg=Avg("requested_days"))["avg"] or 0.0, 2))

    leave_distribution = get_leave_distribution(filters)
    status_distribution = get_status_distribution(filters)
    monthly_trend = get_monthly_trend(filters)
    top_employees = get_top_employees(filters)
    utilization = get_utilization_rate(filters)

    most_used_type = max(leave_distribution.items(), key=lambda x: x[1]["count"])[0] if leave_distribution else "N/A"
    peak_month = max(monthly_trend.items(), key=lambda x: x[1])[0] if monthly_trend else "N/A"
    frequent_applicant = top_employees[0]["name"] if top_employees else "N/A"

    approved_count = status_distribution.get("Approved", {}).get("count", 0)
    rejected_count = status_distribution.get("Rejected", {}).get("count", 0)

    approval_rate = round((approved_count * 100.0) / total, 2) if total else 0.0
    rejection_rate = round((rejected_count * 100.0) / total, 2) if total else 0.0

    return {
        "average_leave_duration": avg_duration,
        "most_used_leave_type": most_used_type,
        "peak_leave_month": peak_month,
        "most_frequent_applicant": frequent_applicant,
        "approval_rate": approval_rate,
        "rejection_rate": rejection_rate,
        "leave_utilization_percent": utilization["utilization_percent"],
    }


def get_growth_line_data(filters: Mapping[str, str] | None = None) -> Dict[str, int]:
    monthly = get_monthly_trend(filters)
    cumulative: Dict[str, int] = {}
    running = 0
    for month, value in monthly.items():
        running += int(value)
        cumulative[month] = running
    return cumulative


def get_previous_period_delta(filters: Mapping[str, str] | None = None) -> Dict[str, float | int]:
    filters = dict(filters or {})
    start = _parse_date(filters.get("start_date"))
    end = _parse_date(filters.get("end_date"))

    if not start or not end or end < start:
        return {"current": _filtered_queryset(filters).count(), "previous": 0, "delta_percent": 0.0}

    span_days = (end - start).days + 1
    prev_end = start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=span_days - 1)

    current_count = _filtered_queryset(filters).count()
    previous_count = _filtered_queryset({
        **filters,
        "start_date": prev_start.isoformat(),
        "end_date": prev_end.isoformat(),
    }).count()

    if previous_count == 0:
        delta = 100.0 if current_count > 0 else 0.0
    else:
        delta = ((current_count - previous_count) * 100.0) / previous_count

    return {
        "current": current_count,
        "previous": previous_count,
        "delta_percent": round(delta, 2),
    }
