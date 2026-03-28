from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from typing import Any, Dict

from django.contrib.auth import get_user_model
from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F, Q, Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone

from leaves.models import LeaveBalance, LeaveRequest
from services.calendar_service import get_department_heatmap
from services.heatmap_service import build_leave_heatmap

User = get_user_model()
APPROVED_STATUSES = {LeaveRequest.Status.ACTIVE, LeaveRequest.Status.COMPLETED, "approved"}


def _safe_percent(part: Decimal | float | int, whole: Decimal | float | int) -> float:
    w = float(whole or 0)
    if w <= 0:
        return 0.0
    return round((float(part or 0) / w) * 100, 2)


def _leave_type_code(name: str) -> str | None:
    n = (name or "").lower()
    if "casual" in n or n == "cl":
        return "CL"
    if "earned" in n or n == "el":
        return "EL"
    if "sick" in n or "medical" in n or n == "ml":
        return "ML"
    return None


def build_admin_dashboard_analytics(*, from_date=None, to_date=None, month: int | None = None, year: int | None = None) -> Dict[str, Any]:
    today = timezone.localdate()

    leave_qs = LeaveRequest.objects.select_related("employee", "leave_type")
    if from_date:
        leave_qs = leave_qs.filter(created_at__date__gte=from_date)
    if to_date:
        leave_qs = leave_qs.filter(created_at__date__lte=to_date)

    employee_qs = User.objects.filter(role="employee", is_active=True)
    total_employees = employee_qs.count()
    active_since = timezone.now() - timedelta(days=30)
    active_employees = employee_qs.filter(
        Q(last_login__gte=active_since) | Q(leave_requests__created_at__gte=active_since)
    ).distinct().count()

    total_leave_requests = leave_qs.count()
    pending_requests = leave_qs.filter(status=LeaveRequest.Status.PENDING).count()
    approved_requests = leave_qs.filter(status__in=APPROVED_STATUSES).count()
    rejected_requests = leave_qs.filter(status=LeaveRequest.Status.REJECTED).count()

    type_dist = {"CL": 0, "EL": 0, "ML": 0}
    for row in leave_qs.values("leave_type__name").annotate(count=Count("id")):
        code = _leave_type_code(row["leave_type__name"])
        if code:
            type_dist[code] += row["count"]

    status_dist = {
        "Pending": pending_requests,
        "Approved": approved_requests,
        "Rejected": rejected_requests,
    }

    heatmap_month = month if month and 1 <= month <= 12 else (from_date or today).month
    heatmap_year = year if year and 2000 <= year <= 2100 else (from_date or today).year

    heatmap_payload = build_leave_heatmap(
        month=heatmap_month,
        year=heatmap_year,
        include_details=True,
    )
    heatmap_data = heatmap_payload["count_by_date"]
    heatmap_days = heatmap_payload["days"]
    dept_heatmap = get_department_heatmap(heatmap_month, heatmap_year)

    currently_on_leave = (
        LeaveRequest.objects.filter(
            status__in=APPROVED_STATUSES,
            start_date__lte=today,
            end_date__gte=today,
        )
        .values("employee_id")
        .distinct()
        .count()
    )

    balances = (
        LeaveBalance.objects.select_related("leave_type", "employee")
        .filter(employee__role="employee", employee__is_active=True)
        .exclude(leave_type__name__iexact="Leave Without Pay")
    )
    total_capacity = balances.aggregate(total=Sum("leave_type__default_balance_days"))["total"] or Decimal("0")
    total_remaining = balances.aggregate(total=Sum("days_available"))["total"] or Decimal("0")
    total_used = Decimal(str(total_capacity)) - Decimal(str(total_remaining))
    if total_used < 0:
        total_used = Decimal("0")

    system_health = {
        "employees_on_leave_percent": _safe_percent(currently_on_leave, total_employees),
        "leave_capacity_used_percent": _safe_percent(total_used, total_capacity),
        "peak_leave_days": heatmap_payload["peak_count"],
    }

    # Approval workflow insights
    reviewed_qs = leave_qs.filter(reviewed_at__isnull=False)
    avg_delta = reviewed_qs.annotate(
        delta=ExpressionWrapper(F("reviewed_at") - F("created_at"), output_field=DurationField())
    ).aggregate(avg=Avg("delta"))["avg"]
    avg_approval_hours = round(avg_delta.total_seconds() / 3600, 2) if avg_delta else 0.0

    workflow = {
        "avg_approval_hours": avg_approval_hours,
        "pending_approvals": pending_requests,
        "approved_today": leave_qs.filter(status__in=APPROVED_STATUSES, reviewed_at__date=today).count(),
        "rejected_today": leave_qs.filter(status=LeaveRequest.Status.REJECTED, reviewed_at__date=today).count(),
    }

    # Alerts / events
    next_week = today + timedelta(days=7)
    upcoming_leaves = list(
        LeaveRequest.objects.select_related("employee", "leave_type")
        .filter(status__in=APPROVED_STATUSES, start_date__gte=today, start_date__lte=next_week)
        .order_by("start_date")[:7]
    )
    upcoming = [
        {
            "employee": r.employee.get_full_name() or r.employee.username,
            "leave_type": r.leave_type.name,
            "from": r.start_date.isoformat(),
            "to": r.end_date.isoformat(),
        }
        for r in upcoming_leaves
    ]

    low_balance_rows = balances.filter(days_available__lte=Decimal("2.0")).order_by("days_available")[:10]
    low_balance = [
        {
            "employee": b.employee.get_full_name() or b.employee.username,
            "employee_id": b.employee.employee_id,
            "leave_type": b.leave_type.name,
            "remaining": str(b.days_available),
        }
        for b in low_balance_rows
    ]

    threshold = max(3, (total_employees + 4) // 5) if total_employees else 3
    high_load_days = [{"date": d, "count": c} for d, c in heatmap_data.items() if c >= threshold]

    alerts = {
        "upcoming_leaves": upcoming,
        "low_balance_employees": low_balance,
        "high_load_days": high_load_days,
    }

    top_requesters = list(
        leave_qs.values("employee_id", "employee__first_name", "employee__last_name", "employee__username")
        .annotate(request_count=Count("id"))
        .order_by("-request_count")[:5]
    )
    top_approved = list(
        leave_qs.filter(status__in=APPROVED_STATUSES)
        .values("employee_id", "employee__first_name", "employee__last_name", "employee__username")
        .annotate(request_count=Count("id"))
        .order_by("-request_count")[:5]
    )
    top_rejected = list(
        leave_qs.filter(status=LeaveRequest.Status.REJECTED)
        .values("employee_id", "employee__first_name", "employee__last_name", "employee__username")
        .annotate(request_count=Count("id"))
        .order_by("-request_count")[:5]
    )

    def _normalize(rows):
        return [
            {
                "employee_id": r["employee_id"],
                "name": f"{r['employee__first_name']} {r['employee__last_name']}".strip() or r["employee__username"],
                "count": r["request_count"],
            }
            for r in rows
        ]

    employee_analytics = {
        "top_requesters": _normalize(top_requesters),
        "top_approved": _normalize(top_approved),
        "top_rejected": _normalize(top_rejected),
    }

    monthly = list(
        leave_qs.annotate(month=TruncMonth("created_at"))
        .values("month")
        .annotate(count=Count("id"))
        .order_by("month")
    )
    monthly_trend = [
        {"month": row["month"].strftime("%Y-%m") if row["month"] else "", "count": row["count"]}
        for row in monthly
    ]

    avg_monthly = (sum(row["count"] for row in monthly_trend) / len(monthly_trend)) if monthly_trend else 0.0
    predicted_peak_periods = [
        row for row in monthly_trend if row["count"] >= max(3, round(avg_monthly * 1.2))
    ][-4:]

    anomaly_rows = list(
        leave_qs.values("employee_id", "employee__first_name", "employee__last_name", "employee__username")
        .annotate(request_count=Count("id"))
        .filter(request_count__gte=6)
        .order_by("-request_count")[:10]
    )
    anomaly_detection = [
        {
            "employee_id": row["employee_id"],
            "name": f"{row['employee__first_name']} {row['employee__last_name']}".strip() or row["employee__username"],
            "request_count": row["request_count"],
        }
        for row in anomaly_rows
    ]

    designation = list(
        leave_qs.exclude(employee__designation__isnull=True)
        .exclude(employee__designation__exact="")
        .values("employee__designation")
        .annotate(count=Count("id"))
        .order_by("-count")
    )
    department = list(
        leave_qs.exclude(employee__office_location__isnull=True)
        .exclude(employee__office_location__exact="")
        .values("employee__office_location")
        .annotate(count=Count("id"))
        .order_by("-count")
    )

    team_analytics = {
        "designation": [
            {
                "name": row["employee__designation"],
                "count": row["count"],
                "percent": _safe_percent(row["count"], total_leave_requests),
            }
            for row in designation
        ],
        "department": [
            {
                "name": row["employee__office_location"],
                "count": row["count"],
                "percent": _safe_percent(row["count"], total_leave_requests),
            }
            for row in department
        ],
    }

    urgent_pending = list(
        LeaveRequest.objects.select_related("employee", "leave_type")
        .filter(status=LeaveRequest.Status.PENDING)
        .order_by("created_at")[:6]
    )
    urgent_pending_rows = [
        {
            "employee": r.employee.get_full_name() or r.employee.username,
            "leave_type": r.leave_type.name,
            "applied_on": r.created_at.date().isoformat(),
            "id": r.id,
        }
        for r in urgent_pending
    ]

    recent_reviews = list(
        LeaveRequest.objects.select_related("employee", "leave_type")
        .filter(reviewed_at__isnull=False)
        .order_by("-reviewed_at")[:6]
    )
    recent_review_rows = [
        {
            "employee": r.employee.get_full_name() or r.employee.username,
            "leave_type": r.leave_type.name,
            "status": "Approved" if r.status in APPROVED_STATUSES else "Rejected",
            "reviewed_on": r.reviewed_at.date().isoformat() if r.reviewed_at else "",
        }
        for r in recent_reviews
    ]

    discrepancies = [
        {
            "employee": b.employee.get_full_name() or b.employee.username,
            "employee_id": b.employee.employee_id,
            "delta": str(Decimal(str(b.leave_type.default_balance_days)) - b.days_available),
        }
        for b in balances.order_by("days_available")[:6]
        if b.days_available < 0 or (Decimal(str(b.leave_type.default_balance_days)) - b.days_available) > Decimal("15")
    ]

    quick_actions = {
        "approve_queue": "quick_action_approve_queue",
        "generate_report": "quick_action_generate_report",
        "add_employee": "quick_action_add_employee",
        "update_policy": "quick_action_update_policy",
    }

    system_status = {
        "label": "All Systems Online" if not high_load_days and pending_requests < 25 else "Warning",
        "is_healthy": not high_load_days and pending_requests < 25,
    }

    chart_data = {
        "line_chart": monthly_trend,
        "pie_chart": status_dist,
        "bar_chart": type_dist,
        "heatmap": heatmap_data,
    }

    return {
        "top_metrics": {
            "total_employees": total_employees,
            "active_employees": active_employees,
            "total_leave_requests": total_leave_requests,
            "pending_requests": pending_requests,
            "approved_leaves": approved_requests,
            "rejected_leaves": rejected_requests,
            "leave_utilization_percent": _safe_percent(total_used, total_capacity),
        },
        "system_status": system_status,
        "system_health": system_health,
        "workflow": workflow,
        "alerts": alerts,
        "employee_analytics": employee_analytics,
        "trend": {
            "monthly": monthly_trend,
            "status": status_dist,
            "type": type_dist,
            "predicted_peaks": predicted_peak_periods,
        },
        "team_analytics": team_analytics,
        "anomaly_detection": anomaly_detection,
        "urgent_pending_requests": urgent_pending_rows,
        "recent_reviews": recent_review_rows,
        "balance_discrepancies": discrepancies,
        "heatmap_month": heatmap_month,
        "heatmap_year": heatmap_year,
        "heatmap_days": heatmap_days,
        "heatmap_legend": heatmap_payload["legend"],
        "heatmap_peak_dates": heatmap_payload["peak_dates"],
        "heatmap_data": heatmap_data,
        "department_heatmap": dept_heatmap,
        "chart_data": chart_data,
        "quick_actions": quick_actions,
    }
