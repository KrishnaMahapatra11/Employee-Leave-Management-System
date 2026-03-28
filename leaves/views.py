import calendar
from datetime import date, timedelta
from decimal import Decimal
import csv
import io
import json
import random
import re

from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F, Q, Sum
from django.db.models.functions import TruncMonth
from django.http import HttpRequest, HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_http_methods, require_POST

from .models import LeaveBalance, LeaveRequest, LeaveType
from accounts.models import Notification
from accounts.forms import EmployeeCreateForm, EmployeeUpdateForm
from services.analytics_service import build_admin_dashboard_analytics
from services.calendar_service import (
    generate_month_calendar,
    get_admin_calendar,
    get_employee_calendar,
    map_leave_data,
)
from services.holiday_service import (
    get_dashboard_holiday_window,
    get_month_holiday_map,
    get_monthly_holidays,
    get_next_holiday,
    get_next_holiday_by_month_rollover,
    get_upcoming_holidays,
    get_upcoming_holidays_within_months,
)
from services.policy_service import LeavePolicyService
from reports import services as report_services


DEFAULT_LEAVE_TYPES = [
    # name, default_balance_days, accrual_per_month_days
    # Baseline aligned with commonly used India HR policy ranges.
    ("Sick Leave", 12, 0),
    ("Earned Leave", 18, 0),
    ("Casual Leave", 12, 0),
    ("Maternity Leave", 182, 0),
    ("Paternity Leave", 15, 0),
    ("Bereavement Leave", 3, 0),
    ("Compensatory Off", 2, 0),
    # LWP is unpaid by definition; keep balance at 0.
    ("Leave Without Pay", 0, 0),
]
LEAVE_POLICY_META = {
    "Sick Leave": {
        "code": "SL",
        "description": "Paid medical leave",
        "category": "ML",
        "sub_category": "Sick Leave",
    },
    "Earned Leave": {
        "code": "EL",
        "description": "Planned annual leave",
        "category": "EL",
        "sub_category": "Earned Leave",
    },
    "Casual Leave": {
        "code": "CL",
        "description": "Short personal leave",
        "category": "CL",
        "sub_category": "Casual Leave",
    },
    "Maternity Leave": {
        "code": "MAT",
        "description": "As per statutory entitlement",
        "category": "EL",
        "sub_category": "Maternity Leave",
    },
    "Paternity Leave": {
        "code": "PAT",
        "description": "Parental support leave",
        "category": "EL",
        "sub_category": "Paternity Leave",
    },
    "Bereavement Leave": {
        "code": "BRV",
        "description": "Immediate family bereavement",
        "category": "CL",
        "sub_category": "Bereavement Leave",
    },
    "Compensatory Off": {
        "code": "CO",
        "description": "Offset for extra duty days",
        "category": "CL",
        "sub_category": "Compensatory Off",
    },
    "Leave Without Pay": {
        "code": "LWP",
        "description": "Unpaid leave",
        "category": "CL",
        "sub_category": "Leave Without Pay",
    },
}
LEAVE_CATEGORY_ORDER = {"CL": 0, "EL": 1, "ML": 2}
LEAVE_POLICY_META_BY_LOWER = {k.lower(): v for k, v in LEAVE_POLICY_META.items()}


LEGACY_STATUS_APPROVED = "approved"
APPROVED_STATUS_VALUES = {
    LeaveRequest.Status.ACTIVE,
    LeaveRequest.Status.COMPLETED,
    LEGACY_STATUS_APPROVED,
    "approved",
}

EMPLOYEE_QUOTES = (
    "Small progress every day leads to big results.",
    "Great work starts with showing up consistently.",
    "Focus on one task, finish strong, then move forward.",
    "Discipline today builds freedom tomorrow.",
    "Your growth is hidden inside daily habits.",
)

ADMIN_QUOTES = (
    "Leadership is clarity in moments of complexity.",
    "Strong teams are built through consistent decisions.",
    "Great systems create great outcomes.",
    "People-first leadership drives lasting performance.",
    "The best managers simplify what matters most.",
)


def _normalize_status(status: str) -> str:
    """
    Backwards compatibility:
    - Older DB rows may contain `approved` instead of `active/completed`.
    """
    s = str(status or "").lower()
    if s == LEGACY_STATUS_APPROVED:
        return LeaveRequest.Status.ACTIVE
    return s


def _sync_leave_lifecycle_statuses() -> None:
    """
    Enforce status flow:
    Pending -> Approved(active)/Rejected -> Completed (after end date).
    """
    today = timezone.localdate()
    LeaveRequest.objects.filter(status=LEGACY_STATUS_APPROVED).update(status=LeaveRequest.Status.ACTIVE)
    LeaveRequest.objects.filter(status=LeaveRequest.Status.ACTIVE, end_date__lt=today).update(
        status=LeaveRequest.Status.COMPLETED
    )


def _default_leave_type_names() -> list[str]:
    return [name for name, _, _ in DEFAULT_LEAVE_TYPES]


def _needs_setup() -> bool:
    required = set(_default_leave_type_names())
    existing = set(LeaveType.objects.filter(name__in=required).values_list("name", flat=True))
    return len(existing) != len(required)


def _ensure_indian_leave_policy_defaults() -> None:
    """
    Keeps leave types aligned with the configured India baseline.
    Safe and idempotent for repeated calls.
    """
    for name, default_days, accrual_days in DEFAULT_LEAVE_TYPES:
        LeaveType.objects.update_or_create(
            name=name,
            defaults={
                "default_balance_days": Decimal(str(default_days)),
                "accrual_per_month_days": Decimal(str(accrual_days)),
            },
        )
    LeavePolicyService.ensure_default_policies()


def _policy_meta_for_leave_name(leave_name: str) -> dict:
    meta = LEAVE_POLICY_META_BY_LOWER.get((leave_name or "").strip().lower(), {})
    return {
        "code": meta.get("code", "N/A"),
        "description": meta.get("description", ""),
        "category": meta.get("category", "CL"),
        "sub_category": meta.get("sub_category", leave_name or ""),
    }


def _dashboard_leave_policy_rows() -> list[dict]:
    names = _default_leave_type_names()
    leave_types = {lt.name: lt for lt in LeaveType.objects.filter(name__in=names)}
    rows: list[dict] = []
    seen_names: set[str] = set()
    for name, default_days, accrual_days in DEFAULT_LEAVE_TYPES:
        key = (name or "").strip().lower()
        if not key or key in seen_names:
            continue
        seen_names.add(key)
        lt = leave_types.get(name)
        meta = _policy_meta_for_leave_name(name)
        rows.append(
            {
                "name": name,
                "code": meta.get("code", "N/A"),
                "description": meta.get("description", ""),
                "category": meta.get("category", "CL"),
                "sub_category": meta.get("sub_category", name),
                "default_balance_days": lt.default_balance_days if lt else Decimal(str(default_days)),
                "accrual_per_month_days": lt.accrual_per_month_days if lt else Decimal(str(accrual_days)),
            }
        )
    rows.sort(key=lambda r: (LEAVE_CATEGORY_ORDER.get(r.get("category", "CL"), 99), str(r.get("sub_category", ""))))
    return rows



def _redirect_if_setup_needed(request: HttpRequest):
    if getattr(request.user, "is_authenticated", False) and _needs_setup():
        if request.path.rstrip("/") != "/setup":
            return redirect("setup_required")
    return None


def _role_required(role_value: str):
    """
    Role-checking decorator:
    - blocks unauthorized roles with 403
    - sends unauthenticated users to LOGIN_URL via login_required
    """

    def _decorator(view_func):
        @login_required(login_url="/login/")
        def _wrapped(request, *args, **kwargs):
            session_role = request.session.get("role")
            session_user_id = request.session.get("user_id")
            if (
                session_role != role_value
                or session_user_id != request.user.id
                or getattr(request.user, "role", None) != role_value
            ):
                return redirect("login")
            return view_func(request, *args, **kwargs)

        return _wrapped

    return _decorator


def _current_month_start() -> date:
    today = date.today()
    return today.replace(day=1)


def _months_diff(from_month_start: date, to_month_start: date) -> int:
    return (to_month_start.year - from_month_start.year) * 12 + (to_month_start.month - from_month_start.month)


def _apply_monthly_accrual(user) -> None:
    """
    Adds monthly accrued days based on LeaveBalance.last_accrual_month.
    Called from API endpoints so it works without Celery/cron.
    """
    now_month = _current_month_start()
    with transaction.atomic():
        balances = (
            LeaveBalance.objects.select_related("leave_type")
            .filter(employee=user)
        )
        for bal in balances:
            last = bal.last_accrual_month or now_month
            if last >= now_month:
                continue

            months_to_accrue = _months_diff(last, now_month)
            if months_to_accrue <= 0:
                continue

            # Only accrue if accrual_per_month_days is explicitly configured (> 0).
            accrual_days = bal.leave_type.accrual_per_month_days
            if accrual_days <= 0:
                bal.last_accrual_month = now_month
                bal.save(update_fields=["last_accrual_month"])
                continue

            bal.days_available += accrual_days * months_to_accrue
            bal.last_accrual_month = now_month
            bal.save(update_fields=["days_available", "last_accrual_month", "updated_at"])
            LeavePolicyService.apply_balance_cap(bal)


def _json_body(request: HttpRequest) -> dict:
    import json

    if not request.body:
        return {}
    try:
        return json.loads(request.body.decode("utf-8"))
    except json.JSONDecodeError:
        return {}


def _session_login_quote(request: HttpRequest, role: str) -> str:
    cached_quote = request.session.get("login_quote")
    cached_role = request.session.get("login_quote_role")
    if cached_quote and cached_role == role:
        return cached_quote

    pool = ADMIN_QUOTES if role == "admin" else EMPLOYEE_QUOTES
    quote = random.choice(pool)
    request.session["login_quote"] = quote
    request.session["login_quote_role"] = role
    return quote


def _display_name_for_greeting(user) -> str:
    first = (getattr(user, "first_name", "") or "").strip()
    last = (getattr(user, "last_name", "") or "").strip()
    if first and last and last.isdigit():
        return f"{first}{last}"
    full_name = f"{first} {last}".strip()
    if full_name:
        return full_name
    username = (getattr(user, "username", "") or "").strip()
    local_part = username.split("@", 1)[0] if "@" in username else username
    return local_part[:1].upper() + local_part[1:] if local_part else "User"


def _greeting_line_for_user(user, role_label: str) -> str:
    now = timezone.localtime()
    if now.hour < 12:
        greeting = "Good Morning"
    elif now.hour < 17:
        greeting = "Good Afternoon"
    else:
        greeting = "Good Evening"

    display_name = _display_name_for_greeting(user)
    role_id = (getattr(user, "employee_id", None) or "N/A").strip()
    return f"{greeting}, {display_name}! ({role_label} ID: {role_id})"


_DESIGNATION_PREFIX_RE = re.compile(r"^\s*\[Designation:\s*(.*?)\]\s*", flags=re.IGNORECASE)


def _extract_designation_and_reason(notes: str) -> tuple[str | None, str]:
    raw = str(notes or "")
    match = _DESIGNATION_PREFIX_RE.match(raw)
    if not match:
        return None, raw.strip()
    designation = (match.group(1) or "").strip() or None
    clean_reason = _DESIGNATION_PREFIX_RE.sub("", raw, count=1).strip()
    return designation, clean_reason


def _iso_date(d: date) -> str:
    return d.isoformat()


def _approved_leave_q() -> Q:
    return Q(status__in=list(APPROVED_STATUS_VALUES))


def _parse_status_filter(raw_status: str) -> list[str]:
    """
    Accepts UI values like Approved/Pending/Rejected and maps to DB statuses.
    """
    normalized = str(raw_status or "").strip().lower()
    if not normalized:
        return []
    if normalized == "approved":
        return list(APPROVED_STATUS_VALUES)
    if normalized == "pending":
        return [LeaveRequest.Status.PENDING]
    if normalized == "rejected":
        return [LeaveRequest.Status.REJECTED]
    if normalized == "cancelled":
        return [LeaveRequest.Status.CANCELLED]
    if normalized in {LeaveRequest.Status.ACTIVE, LeaveRequest.Status.COMPLETED}:
        return [normalized]
    return [normalized]


def _status_label(status: str) -> str:
    value = str(status or "").lower()
    if value in APPROVED_STATUS_VALUES:
        return "Approved"
    if value == LeaveRequest.Status.PENDING:
        return "Pending"
    if value == LeaveRequest.Status.REJECTED:
        return "Rejected"
    if value == LeaveRequest.Status.CANCELLED:
        return "Cancelled"
    return value.capitalize() if value else ""


def _duration_days_inclusive(r: LeaveRequest) -> int:
    return (r.end_date - r.start_date).days + 1


def _build_heatmap_data(*, queryset, from_date: date, to_date: date) -> dict[str, int]:
    """
    Build daily leave intensity map for approved date ranges.
    Output example: {"2026-04-01": 2, "2026-04-02": 5}
    """
    heatmap: dict[str, int] = {}
    approved_qs = queryset.filter(_approved_leave_q(), start_date__lte=to_date, end_date__gte=from_date)
    # Use values_list here to avoid defer/select_related conflicts on inherited querysets.
    for start_date, end_date in approved_qs.values_list("start_date", "end_date"):
        d = max(start_date, from_date)
        last = min(end_date, to_date)
        while d <= last:
            key = d.isoformat()
            heatmap[key] = heatmap.get(key, 0) + 1
            d += timedelta(days=1)
    return heatmap


def _holiday_context_payload(
    *,
    from_date: date,
    upcoming_limit: int,
    monthly_year: int | None = None,
    months_ahead: int | None = None,
) -> dict:
    year = monthly_year or from_date.year
    window = get_dashboard_holiday_window(from_date=from_date)
    if months_ahead is not None:
        upcoming = get_upcoming_holidays_within_months(
            months_ahead=months_ahead,
            limit=upcoming_limit,
            from_date=from_date,
        )
    else:
        upcoming = get_upcoming_holidays(limit=upcoming_limit, from_date=from_date)
    return {
        "upcoming_holidays": upcoming,
        "next_holiday": get_next_holiday(from_date=from_date),
        "next_holiday_monthly": window["next_holiday"] or get_next_holiday_by_month_rollover(from_date=from_date),
        "holiday_window": window,
        "holiday_year": year,
    }


def _safe_percent(part: Decimal | float | int, whole: Decimal | float | int) -> float:
    w = float(whole or 0)
    if w <= 0:
        return 0.0
    return round((float(part or 0) / w) * 100, 2)


def _leave_balance_summary_for_employee(user) -> dict:
    """
    Returns leave balance summary keyed by CL/ML/EL.
    """
    balances_qs = (
        LeaveBalance.objects.filter(employee=user)
        .select_related("leave_type")
        .order_by("leave_type__name")
    )

    summary = {
        "CL": {"total_days": Decimal("0.0"), "used_days": Decimal("0.0"), "remaining_days": Decimal("0.0")},
        "ML": {"total_days": Decimal("0.0"), "used_days": Decimal("0.0"), "remaining_days": Decimal("0.0")},
        "EL": {"total_days": Decimal("0.0"), "used_days": Decimal("0.0"), "remaining_days": Decimal("0.0")},
    }

    for bal in balances_qs:
        leave_name = (bal.leave_type.name or "").lower()
        key = None
        if "casual" in leave_name or leave_name == "cl":
            key = "CL"
        elif "medical" in leave_name or "sick" in leave_name or leave_name == "ml":
            key = "ML"
        elif "earned" in leave_name or leave_name == "el":
            key = "EL"

        if key:
            summary[key] = {
                "total_days": bal.total_days,
                "used_days": bal.used_days,
                "remaining_days": bal.remaining_days,
            }

    return summary


def _leave_type_code(leave_type_name: str) -> str | None:
    name = (leave_type_name or "").strip().lower()
    if "casual" in name or name == "cl":
        return "CL"
    if "medical" in name or "sick" in name or name == "ml":
        return "ML"
    if "earned" in name or name == "el":
        return "EL"
    return None


def _build_leave_balance_rows(user) -> list[dict]:
    balances = (
        LeaveBalance.objects.filter(employee=user)
        .select_related("leave_type")
        .order_by("leave_type__name")
    )
    rows = []
    for bal in balances:
        code = _leave_type_code(bal.leave_type.name)
        if code not in {"CL", "ML", "EL"}:
            continue
        rows.append(
            {
                "code": code,
                "leave_type": bal.leave_type.name,
                "total_days": bal.total_days,
                "used_days": bal.used_days,
                "remaining_days": bal.remaining_days,
            }
        )
    return rows


def _create_leave_request_for_employee(
    *,
    employee,
    leave_type_id,
    from_date_str,
    to_date_str,
    reason,
    duration_type: str = LeaveRequest.Duration.LONG,
) -> tuple[LeaveRequest | None, str | None]:
    """
    Shared validation + creation flow used by form view and API.
    """
    if not leave_type_id or not from_date_str or not to_date_str or not reason:
        return None, "All fields are required."

    try:
        leave_type = LeaveType.objects.get(id=leave_type_id)
    except LeaveType.DoesNotExist:
        return None, "Invalid leave type."

    try:
        from_date = date.fromisoformat(str(from_date_str))
        to_date = date.fromisoformat(str(to_date_str))
    except Exception:
        return None, "Invalid date format."

    if from_date > to_date:
        return None, "From date must be on or before to date."

    try:
        requested_days = LeaveRequest.calculate_requested_days(
            duration_type=duration_type,
            start_date=from_date,
            end_date=to_date,
        )
    except ValueError as exc:
        return None, str(exc)

    policy_valid, policy_error = LeavePolicyService.validate_request(leave_type, requested_days)
    if not policy_valid:
        return None, policy_error

    # Requirement: block overlap for any non-rejected requests.
    overlap_exists = LeaveRequest.objects.filter(
        employee=employee,
        start_date__lte=to_date,
        end_date__gte=from_date,
    ).exclude(status=LeaveRequest.Status.REJECTED).exists()
    if overlap_exists:
        return None, "Overlapping leave request exists for these dates."

    _apply_monthly_accrual(employee)
    balance = LeaveBalance.objects.filter(employee=employee, leave_type=leave_type).first()
    if balance is None:
        return None, "Leave balance not initialized for this leave type."

    if requested_days > Decimal(str(balance.remaining_days)):
        return None, "Insufficient leave balance for requested days."

    req = LeaveRequest.objects.create(
        employee=employee,
        leave_type=leave_type,
        start_date=from_date,
        end_date=to_date,
        requested_days=requested_days,
        duration_type=duration_type,
        notes=reason,
        status=LeaveRequest.Status.PENDING,
    )
    return req, None


@login_required
@_role_required("employee")
def client_dashboard(request: HttpRequest):
    role_label = "Employee"
    return render(
        request,
        "leaves/client_dashboard.html",
        {
            "role": request.user.role,
            "username": request.user.username,
            "role_label": role_label,
            "role_id": (getattr(request.user, "employee_id", None) or "N/A").strip(),
            "greeting_name": _display_name_for_greeting(request.user),
            "greeting_line": _greeting_line_for_user(request.user, role_label),
        },
    )


@login_required
@_role_required("admin")
def admin_dashboard(request: HttpRequest):
    maybe_redirect = _redirect_if_setup_needed(request)
    if maybe_redirect:
        return maybe_redirect

    _ensure_indian_leave_policy_defaults()
    _sync_leave_lifecycle_statuses()

    context = _admin_context(request, "dashboard")

    today = timezone.localdate()
    selected_month = request.GET.get("month")
    selected_year = request.GET.get("year")

    try:
        selected_month_int = int(selected_month) if selected_month else today.month
    except (TypeError, ValueError):
        selected_month_int = today.month
    if selected_month_int < 1 or selected_month_int > 12:
        selected_month_int = today.month

    try:
        selected_year_int = int(selected_year) if selected_year else today.year
    except (TypeError, ValueError):
        selected_year_int = today.year
    if selected_year_int < 2000 or selected_year_int > 2100:
        selected_year_int = today.year

    analytics = build_admin_dashboard_analytics(month=selected_month_int, year=selected_year_int)

    context.update(analytics)
    context.update({"leave_policy_rows": _dashboard_leave_policy_rows()})
    context.update(
        {
            # Keep legacy top-level keys for compatibility with any existing snippets.
            "total_employees": analytics["top_metrics"]["total_employees"],
            "total_requests": analytics["top_metrics"]["total_leave_requests"],
            "pending_requests": analytics["top_metrics"]["pending_requests"],
            "approved_leaves": analytics["top_metrics"]["approved_leaves"],
            "chart_data_json": json.dumps(analytics["chart_data"]),
            "heatmap_json": json.dumps(analytics["heatmap_data"]),
            "heatmap_days_json": json.dumps(analytics["heatmap_days"]),
            "department_heatmap_json": json.dumps(analytics["department_heatmap"]),
            "selected_heatmap_month": analytics["heatmap_month"],
            "selected_heatmap_year": analytics["heatmap_year"],
            "heatmap_month_options": [{"value": m, "label": calendar.month_name[m]} for m in range(1, 13)],
            "heatmap_year_options": [analytics["heatmap_year"] - 1, analytics["heatmap_year"], analytics["heatmap_year"] + 1],
        }
    )
    context.update(
        _holiday_context_payload(
            from_date=date.today(),
            upcoming_limit=20,
            monthly_year=date.today().year,
            months_ahead=2,
        )
    )

    return render(request, "leaves/admin_dashboard_summary.html", context)


@login_required
def setup_required(request: HttpRequest):
    if request.method == "GET" and not _needs_setup():
        # Already initialized - route to dashboard.
        return redirect("admin_dashboard" if request.user.role == "admin" else "employee_dashboard")

    if request.method == "POST":
        if request.user.role not in {"admin", "employee"}:
            return HttpResponseForbidden("Invalid role.")

        with transaction.atomic():
            for name, default_days, accrual_days in DEFAULT_LEAVE_TYPES:
                LeaveType.objects.update_or_create(
                    name=name,
                    defaults={"default_balance_days": default_days, "accrual_per_month_days": accrual_days},
                )

            LeavePolicyService.ensure_default_policies()

            # Ensure balances exist for all employees.
            User = get_user_model()
            current_month_start = _current_month_start()
            leave_types = list(LeaveType.objects.order_by("name"))
            employees_qs = User.objects.filter(role="employee")
            for emp in employees_qs:
                for lt in leave_types:
                    LeaveBalance.objects.update_or_create(
                        employee=emp,
                        leave_type=lt,
                        defaults={
                            "days_available": Decimal(str(lt.default_balance_days)),
                            "last_accrual_month": current_month_start,
                        },
                    )

        return redirect("admin_dashboard" if request.user.role == "admin" else "employee_dashboard")

    display_name = getattr(request.user, "email", None) or request.user.username
    role_label = "Admin" if request.user.role == "admin" else "Employee"
    return render(
        request,
        "leaves/setup_required.html",
        {"role": request.user.role, "username": display_name, "role_label": role_label, "active_page": ""},
    )


def _employee_context(request: HttpRequest, active_page: str) -> dict:
    role_label = "Employee"
    display_name = getattr(request.user, "email", None) or request.user.username
    return {
        "role": request.user.role,
        "role_label": role_label,
        "role_id": (getattr(request.user, "employee_id", None) or "N/A").strip(),
        "greeting_name": _display_name_for_greeting(request.user),
        "username": display_name,
        "active_page": active_page,
        "greeting_line": _greeting_line_for_user(request.user, role_label),
    }


@login_required
@_role_required("employee")
def employee_dashboard(request: HttpRequest):
    maybe_redirect = _redirect_if_setup_needed(request)
    if maybe_redirect:
        return maybe_redirect

    _ensure_indian_leave_policy_defaults()
    _sync_leave_lifecycle_statuses()

    session_user_id = request.session.get("user_id")
    current_user = request.user
    if session_user_id and session_user_id != current_user.id:
        current_user = get_object_or_404(get_user_model(), id=session_user_id, role="employee")

    _apply_monthly_accrual(current_user)
    leave_balances = _leave_balance_summary_for_employee(current_user)

    context = _employee_context(request, "dashboard")
    context.update(
        {
            "employee": {
                "name": current_user.name,
                "employee_id": current_user.employee_id,
                "designation": current_user.designation,
                "office": current_user.office,
            },
            "leave_balances": leave_balances,
            "leave_policy_rows": _dashboard_leave_policy_rows(),
        }
    )
    context.update(
        _holiday_context_payload(
            from_date=date.today(),
            upcoming_limit=20,
            monthly_year=date.today().year,
            months_ahead=2,
        )
    )
    return render(request, "leaves/dashboard.html", context)


@login_required
@_role_required("employee")
def employee_apply_leave(request: HttpRequest):
    return redirect("employee_requests")


@login_required
@_role_required("employee")
@require_http_methods(["GET", "POST"])
def apply_leave(request: HttpRequest):
    maybe_redirect = _redirect_if_setup_needed(request)
    if maybe_redirect:
        return maybe_redirect

    current_user = request.user
    employee_name = (
        getattr(current_user, "name", "")
        or current_user.get_full_name()
        or current_user.username
    )
    employee_details = {
        "employee_id": current_user.employee_id,
        "name": employee_name,
        "designation": current_user.designation,
        "office": current_user.office,
    }

    if request.method == "POST":
        leave_type = request.POST.get("leave_type")
        from_date = request.POST.get("from_date")
        to_date = request.POST.get("to_date")
        duration_type = (request.POST.get("duration_type") or LeaveRequest.Duration.LONG).strip().lower()
        reason = (request.POST.get("reason") or "").strip()
        _, error = _create_leave_request_for_employee(
            employee=current_user,
            leave_type_id=leave_type,
            from_date_str=from_date,
            to_date_str=to_date,
            reason=reason,
            duration_type=duration_type,
        )
        if error:
            messages.error(request, error)
        else:
            messages.success(request, "Leave request submitted successfully.")
            return redirect("employee_requests")

    leave_types = LeaveType.objects.filter(name__in=_default_leave_type_names()).order_by("name")

    context = _employee_context(request, "apply_leave")
    context.update(
        {
            "employee_details": employee_details,
            "leave_types": leave_types,
            "leave_policy_rows": _dashboard_leave_policy_rows(),
            "quick_actions": {
                "apply_leave_url": "employee_apply_leave",
                "view_leaves_url": "employee_requests",
            },
        }
    )
    return render(request, "leaves/apply_leave.html", context)


@login_required
@_role_required("employee")
def employee_requests(request: HttpRequest):
    return leave_history(request)


def _my_leave_overview_context(current_user) -> dict:
    today = timezone.localdate()
    _apply_monthly_accrual(current_user)

    base_qs = LeaveRequest.objects.filter(employee=current_user).select_related("leave_type")
    balances = list(LeaveBalance.objects.filter(employee=current_user).select_related("leave_type"))

    total_leaves = Decimal("0.0")
    for balance in balances:
        if _leave_type_code(balance.leave_type.name) in {"CL", "EL", "ML"}:
            total_leaves += Decimal(str(balance.total_days))

    used_leaves = (
        base_qs.filter(_approved_leave_q()).aggregate(total=Sum("requested_days"))["total"]
        or Decimal("0.0")
    )
    remaining_leaves = total_leaves - Decimal(str(used_leaves))
    if remaining_leaves < Decimal("0.0"):
        remaining_leaves = Decimal("0.0")

    pending_requests = base_qs.filter(status=LeaveRequest.Status.PENDING).count()
    upcoming_leaves_qs = (
        base_qs.filter(start_date__gte=today)
        .filter(Q(status=LeaveRequest.Status.PENDING) | Q(status__in=list(APPROVED_STATUS_VALUES)))
        .order_by("start_date")[:3]
    )
    upcoming_leaves = [
        {
            "leave_type": r.leave_type.name,
            "from_date": r.start_date.strftime("%d %b %Y"),
            "to_date": r.end_date.strftime("%d %b %Y"),
            "status": _status_label(r.status),
            "status_key": _normalize_status(r.status),
        }
        for r in upcoming_leaves_qs
    ]

    return {
        "base_qs": base_qs,
        "summary_cards": {
            "total": total_leaves,
            "used": used_leaves,
            "remaining": remaining_leaves,
            "pending": pending_requests,
        },
        "upcoming_leaves": upcoming_leaves,
    }


@login_required
@_role_required("employee")
@require_http_methods(["GET"])
def employee_my_leave(request: HttpRequest):
    maybe_redirect = _redirect_if_setup_needed(request)
    if maybe_redirect:
        return maybe_redirect

    overview = _my_leave_overview_context(request.user)

    context = _employee_context(request, "my_leave")
    context.update(
        {
            "summary_cards": overview["summary_cards"],
            "upcoming_leaves": overview["upcoming_leaves"],
            "total_requests": overview["base_qs"].count(),
            "pending": overview["base_qs"].filter(status=LeaveRequest.Status.PENDING).count(),
            "approved": overview["base_qs"].filter(_approved_leave_q()).count(),
            "rejected": overview["base_qs"].filter(status=LeaveRequest.Status.REJECTED).count(),
        }
    )
    return render(request, "leaves/my_leave.html", context)


@login_required
@_role_required("employee")
def employee_calendar(request: HttpRequest):
    maybe_redirect = _redirect_if_setup_needed(request)
    if maybe_redirect:
        return maybe_redirect
    context = _employee_context(request, "calendar")
    context.update(
        _holiday_context_payload(
            from_date=date.today(),
            upcoming_limit=24,
            monthly_year=date.today().year,
            months_ahead=2,
        )
    )
    context["monthly_holidays"] = get_monthly_holidays(year=date.today().year)
    return render(request, "leaves/calendar.html", context)


@login_required
@_role_required("employee")
def employee_reports(request: HttpRequest):
    maybe_redirect = _redirect_if_setup_needed(request)
    if maybe_redirect:
        return maybe_redirect
    return render(request, "leaves/reports.html", _employee_context(request, "reports"))


@login_required
@_role_required("employee")
@require_http_methods(["GET"])
def leave_balance_view(request: HttpRequest):
    maybe_redirect = _redirect_if_setup_needed(request)
    if maybe_redirect:
        return maybe_redirect

    _apply_monthly_accrual(request.user)
    leave_balances = _build_leave_balance_rows(request.user)

    context = _employee_context(request, "profile")
    context.update(
        {
            "employee_details": {
                "employee_id": request.user.employee_id,
                "name": request.user.name,
                "designation": request.user.designation,
                "office": request.user.office,
            },
            "user_employee_id": request.user.employee_id,
            "leave_balances": leave_balances,
            "quick_actions": {
                "apply_leave_url": "employee_apply_leave",
                "view_leaves_url": "employee_requests",
            },
        }
    )
    return render(request, "leaves/profile.html", context)


@login_required
@_role_required("employee")
def employee_profile(request: HttpRequest):
    # Profile renders detailed leave balance summary section; reuse same logic.
    return leave_balance_view(request)


@login_required
@_role_required("admin")
@require_http_methods(["GET"])
def reports_advanced_dashboard(request: HttpRequest):
    """Interactive analytics dashboard shell. Data loads via JSON APIs."""
    maybe_redirect = _redirect_if_setup_needed(request)
    if maybe_redirect:
        return maybe_redirect
    context = _admin_context(request, "reports")
    users = get_user_model().objects.filter(role="employee").order_by("first_name", "username")
    leave_types = LeaveType.objects.filter(name__in=_default_leave_type_names()).order_by("name")
    context.update(
        {
            "report_users": users,
            "report_leave_types": leave_types,
        }
    )

    return render(request, "leaves/admin_reports.html", context)


def _reports_filters_from_request(request: HttpRequest) -> dict:
    return {
        "employee": (request.GET.get("employee") or "").strip(),
        "start_date": (request.GET.get("start_date") or "").strip(),
        "end_date": (request.GET.get("end_date") or "").strip(),
        "leave_type": (request.GET.get("leave_type") or "").strip(),
        "status": (request.GET.get("status") or "").strip(),
    }


@login_required
@_role_required("admin")
@require_http_methods(["GET"])
def reports_summary_api(request: HttpRequest):
    filters = _reports_filters_from_request(request)
    payload = {
        "metrics": report_services.get_total_metrics(filters),
        "insights": report_services.get_insights(filters),
        "trend_delta": report_services.get_previous_period_delta(filters),
        "utilization": report_services.get_utilization_rate(filters),
    }
    return JsonResponse(payload)


@login_required
@_role_required("admin")
@require_http_methods(["GET"])
def reports_charts_api(request: HttpRequest):
    filters = _reports_filters_from_request(request)
    payload = {
        "leave_distribution": report_services.get_leave_distribution(filters),
        "status_distribution": report_services.get_status_distribution(filters),
        "monthly_trend": report_services.get_monthly_trend(filters),
        "growth_line": report_services.get_growth_line_data(filters),
        "department_stats": report_services.get_department_stats(filters),
    }
    return JsonResponse(payload)


@login_required
@_role_required("admin")
@require_http_methods(["GET"])
def reports_top_employees_api(request: HttpRequest):
    filters = _reports_filters_from_request(request)
    payload = {
        "top_employees": report_services.get_top_employees(filters),
    }
    return JsonResponse(payload)


@login_required
@_role_required("admin")
@require_http_methods(["GET"])
def reports_trends_api(request: HttpRequest):
    filters = _reports_filters_from_request(request)
    payload = {
        "monthly_trend": report_services.get_monthly_trend(filters),
        "growth_line": report_services.get_growth_line_data(filters),
        "status_distribution": report_services.get_status_distribution(filters),
    }
    return JsonResponse(payload)


@login_required
@_role_required("admin")
@require_http_methods(["GET"])
def reports_dashboard(request: HttpRequest):
    """Backward-compatible alias to advanced reports dashboard."""
    return reports_advanced_dashboard(request)


def _admin_context(request: HttpRequest, active_page: str) -> dict:
    role_label = "Admin"
    display_name = getattr(request.user, "email", None) or request.user.username
    return {
        "role": request.user.role,
        "role_label": role_label,
        "role_id": (getattr(request.user, "employee_id", None) or "N/A").strip(),
        "greeting_name": _display_name_for_greeting(request.user),
        "username": display_name,
        "active_page": active_page,
        "greeting_line": _greeting_line_for_user(request.user, role_label),
    }


@login_required
@_role_required("admin")
def admin_reports(request: HttpRequest):
    return reports_advanced_dashboard(request)


@login_required
@_role_required("admin")
def admin_approvals(request: HttpRequest):
    maybe_redirect = _redirect_if_setup_needed(request)
    if maybe_redirect:
        return maybe_redirect
    return render(request, "leaves/admin_approvals.html", _admin_context(request, "approvals"))


@login_required
@_role_required("admin")
def admin_employees(request: HttpRequest):
    return employee_directory(request)


@login_required
@_role_required("admin")
@require_http_methods(["GET"])
def admin_profile(request: HttpRequest):
    maybe_redirect = _redirect_if_setup_needed(request)
    if maybe_redirect:
        return maybe_redirect

    context = _admin_context(request, "")
    context.update(
        {
            "admin_details": {
                "name": request.user.get_full_name() or request.user.username,
                "email": request.user.email,
                "role": "Admin",
                "last_login": request.user.last_login,
                "employee_id": request.user.employee_id,
            },
            "user_employee_id": request.user.employee_id,
        }
    )
    return render(request, "leaves/admin_profile.html", context)


@login_required
@_role_required("admin")
@require_http_methods(["GET", "POST"])
def employee_directory(request: HttpRequest):
    """
    Admin employee directory with search, counts, edit and delete actions.
    """
    maybe_redirect = _redirect_if_setup_needed(request)
    if maybe_redirect:
        return maybe_redirect

    User = get_user_model()

    if request.method == "POST":
        action = (request.POST.get("action") or "").strip().lower()
        employee_pk = request.POST.get("record_id") or request.POST.get("employee_id")

        if action == "create":
            form = EmployeeCreateForm(request.POST)
            if form.is_valid():
                cleaned = form.cleaned_data
                email = cleaned["email"]
                local_username = (email.split("@", 1)[0] or "employee").strip().lower()
                username = local_username
                suffix = 1
                while get_user_model().objects.filter(username__iexact=username).exists():
                    suffix += 1
                    username = f"{local_username}{suffix}"

                employee = get_user_model().objects.create(
                    username=username,
                    email=email,
                    first_name=cleaned.get("first_name") or "",
                    last_name=cleaned.get("last_name") or "",
                    employee_id=cleaned.get("employee_id") or "",
                    designation=cleaned.get("designation") or "",
                    office_location=cleaned.get("office_location") or "",
                    date_of_birth=cleaned.get("date_of_birth"),
                    date_joined_company=cleaned.get("date_joined_company") or date.today(),
                    role="employee",
                    is_active=True,
                    is_active_employee=True,
                )
                employee.set_password(cleaned["password"])
                employee.save(update_fields=["password"])

                current_month_start = _current_month_start()
                leave_types = LeaveType.objects.filter(name__in=_default_leave_type_names())
                for leave_type in leave_types:
                    LeaveBalance.objects.update_or_create(
                        employee=employee,
                        leave_type=leave_type,
                        defaults={
                            "days_available": Decimal(str(leave_type.default_balance_days)),
                            "last_accrual_month": current_month_start,
                        },
                    )

                messages.success(request, "Employee added successfully.")
            else:
                messages.error(request, "Unable to add employee. Please verify the form inputs.")

            return redirect("admin_employees")

        if employee_pk and action in {"edit", "delete"}:
            employee = get_object_or_404(User, id=employee_pk, role="employee")

            if action == "edit":
                form = EmployeeUpdateForm(request.POST, user_id=employee.id)
                if form.is_valid():
                    cleaned = form.cleaned_data
                    for field in [
                        "email",
                        "first_name",
                        "last_name",
                        "employee_id",
                        "designation",
                        "office_location",
                        "date_of_birth",
                        "date_joined_company",
                    ]:
                        if field in request.POST and field in cleaned:
                            setattr(employee, field, cleaned[field])
                    employee.save()
                    messages.success(request, "Employee updated successfully.")
                else:
                    messages.error(request, "Unable to update employee. Please verify the input values.")

            if action == "delete":
                employee.is_active = False
                if hasattr(employee, "is_active_employee"):
                    employee.is_active_employee = False
                employee.save(update_fields=["is_active", "is_active_employee"] if hasattr(employee, "is_active_employee") else ["is_active"])
                messages.success(request, "Employee deactivated successfully.")

        return redirect("admin_employees")

    search = (request.GET.get("search") or "").strip()
    employees_qs = User.objects.filter(role="employee").order_by("-date_joined", "-id")

    if search:
        employees_qs = employees_qs.filter(
            Q(first_name__icontains=search)
            | Q(last_name__icontains=search)
            | Q(designation__icontains=search)
            | Q(office_location__icontains=search)
            | Q(employee_id__icontains=search)
        )

    all_employees_qs = User.objects.filter(role="employee")
    context = _admin_context(request, "employees")
    context.update(
        {
            "employees": employees_qs,
            "search_query": search,
            "total_employees": all_employees_qs.count(),
            "managers": all_employees_qs.filter(designation__iexact="Manager").count(),
            "developers": all_employees_qs.filter(designation__iexact="Developer").count(),
            "offices": all_employees_qs.exclude(office_location__isnull=True).exclude(office_location__exact="").values("office_location").distinct().count(),
            "show_add": (request.GET.get("add") or "") == "1",
        }
    )
    return render(request, "leaves/admin_employees.html", context)


@login_required
@_role_required("employee")
@require_http_methods(["GET"])
def leave_history(request: HttpRequest):
    """
    Requests view:
    - Leave history with filters
    - Status chips and pagination
    """
    maybe_redirect = _redirect_if_setup_needed(request)
    if maybe_redirect:
        return maybe_redirect

    current_user = request.user
    status_filter = (request.GET.get("status") or "").strip()
    leave_type_filter = (request.GET.get("type") or "").strip()
    search_filter = (request.GET.get("search") or "").strip()
    _apply_monthly_accrual(current_user)
    base_qs = LeaveRequest.objects.filter(employee=current_user).select_related("leave_type")
    filtered_qs = base_qs.select_related("leave_type")

    status_key = status_filter.lower()
    if status_key == "approved":
        filtered_qs = filtered_qs.filter(_approved_leave_q())
    elif status_key == "pending":
        filtered_qs = filtered_qs.filter(status=LeaveRequest.Status.PENDING)
    elif status_key == "rejected":
        filtered_qs = filtered_qs.filter(status=LeaveRequest.Status.REJECTED)

    if leave_type_filter:
        mapped_type = leave_type_filter.strip().lower()
        if mapped_type == "cl":
            filtered_qs = filtered_qs.filter(Q(leave_type__name__icontains="Casual") | Q(leave_type__name__iexact="CL"))
        elif mapped_type in {"ml", "medical"}:
            filtered_qs = filtered_qs.filter(
                Q(leave_type__name__icontains="Medical")
                | Q(leave_type__name__icontains="Sick")
                | Q(leave_type__name__iexact="ML")
            )
        elif mapped_type == "el":
            filtered_qs = filtered_qs.filter(Q(leave_type__name__icontains="Earned") | Q(leave_type__name__iexact="EL"))
        else:
            filtered_qs = filtered_qs.filter(
                Q(leave_type__name__icontains=leave_type_filter) | Q(leave_type__name__iexact=leave_type_filter)
            )

    if search_filter:
        search_q = Q(notes__icontains=search_filter)
        try:
            date_match = date.fromisoformat(search_filter)
            search_q |= Q(start_date=date_match) | Q(end_date=date_match)
        except ValueError:
            pass
        filtered_qs = filtered_qs.filter(search_q)

    filtered_qs = filtered_qs.order_by("-created_at")

    paginator = Paginator(filtered_qs, 10)
    page_obj = paginator.get_page((request.GET.get("page") or "1").strip())

    leave_rows = [
        {
            "leave_type": r.leave_type.name,
            "from_date": r.start_date.strftime("%d %b %Y"),
            "to_date": r.end_date.strftime("%d %b %Y"),
            "duration": _duration_days_inclusive(r),
            "status": _status_label(r.status),
            "status_key": _normalize_status(r.status),
            "applied_date": timezone.localtime(r.created_at).strftime("%d %b %Y"),
        }
        for r in page_obj.object_list
    ]

    context = _employee_context(request, "requests")
    context.update(
        {
            "leave_history": leave_rows,
            "total_requests": base_qs.count(),
            "pending": base_qs.filter(status=LeaveRequest.Status.PENDING).count(),
            "approved": base_qs.filter(_approved_leave_q()).count(),
            "rejected": base_qs.filter(status=LeaveRequest.Status.REJECTED).count(),
            "status_filter": status_filter,
            "type_filter": leave_type_filter,
            "search_filter": search_filter,
            "page_obj": page_obj,
        }
    )
    return render(request, "leaves/requests.html", context)


@login_required
@_role_required("admin")
def admin_calendar(request: HttpRequest):
    maybe_redirect = _redirect_if_setup_needed(request)
    if maybe_redirect:
        return maybe_redirect
    context = _admin_context(request, "calendar")
    context.update(
        _holiday_context_payload(
            from_date=date.today(),
            upcoming_limit=24,
            monthly_year=date.today().year,
            months_ahead=2,
        )
    )
    context["monthly_holidays"] = get_monthly_holidays(year=date.today().year)
    return render(request, "leaves/admin_calendar.html", context)


@login_required
@ensure_csrf_cookie
@require_http_methods(["GET"])
def api_bootstrap(request: HttpRequest):
    _sync_leave_lifecycle_statuses()
    leave_types_qs = LeaveType.objects.filter(name__in=_default_leave_type_names()).order_by("name")
    leave_types = []
    for lt in leave_types_qs:
        meta = _policy_meta_for_leave_name(lt.name)
        leave_types.append(
            {
                "id": lt.id,
                "name": lt.name,
                "code": meta.get("code", "N/A"),
                "category": meta.get("category", "CL"),
                "sub_category": meta.get("sub_category", lt.name),
            }
        )

    balances = []
    if request.user.role == "employee":
        _apply_monthly_accrual(request.user)
        balances = list(
            LeaveBalance.objects.filter(employee=request.user, leave_type__in=leave_types_qs)
            .select_related("leave_type")
            .order_by("leave_type__name")
            .values("leave_type__id", "leave_type__name", "days_available")
        )
    else:
        # Admin dashboard cards/stats.
        User = get_user_model()
        total_employees = User.objects.filter(role="employee").count()
        pending_requests = LeaveRequest.objects.filter(status=LeaveRequest.Status.PENDING).count()

        approved_by_type_qs = (
            LeaveRequest.objects.filter(
                status__in=[LeaveRequest.Status.ACTIVE, LeaveRequest.Status.COMPLETED, LEGACY_STATUS_APPROVED]
            )
            .values("leave_type__name")
            .annotate(count=Count("id"))
            .order_by("-count")
        )
        approved_by_type = [
            {"leave_type_name": row["leave_type__name"], "count": row["count"]}
            for row in approved_by_type_qs
        ]

    return JsonResponse(
        {
            "role": request.user.role,
            "username": request.user.username,
            "leave_types": leave_types,
            "balances": [
                {
                    "leave_type_id": b["leave_type__id"],
                    "leave_type_name": b["leave_type__name"],
                    "days_available": b["days_available"],
                }
                for b in balances
            ],
            "admin_stats": {
                "total_employees": locals().get("total_employees", 0),
                "pending_requests": locals().get("pending_requests", 0),
                "approved_by_type": locals().get("approved_by_type", []),
            }
            if request.user.role != "employee"
            else None,
        }
    )


@login_required
@require_http_methods(["GET"])
def api_balances(request: HttpRequest):
    if request.user.role != "employee":
        return HttpResponseForbidden("Only employees have balances view.")

    _apply_monthly_accrual(request.user)
    balances_qs = (
        LeaveBalance.objects.filter(employee=request.user, leave_type__name__in=_default_leave_type_names())
        .select_related("leave_type")
        .order_by("leave_type__name")
    )
    unique_balances = list(balances_qs)

    return JsonResponse(
        {
            "balances": [
                {
                    "leave_type_id": b.leave_type_id,
                    "leave_type_name": b.leave_type.name,
                    "days_available": str(b.days_available),
                }
                for b in unique_balances
            ]
        }
    )


@login_required
@require_http_methods(["GET"])
def api_requests(request: HttpRequest):
    _sync_leave_lifecycle_statuses()
    if request.user.role == "employee":
        qs = LeaveRequest.objects.filter(employee=request.user)
    else:
        qs = LeaveRequest.objects.all()

    qs = qs.select_related("employee", "leave_type").order_by("-created_at")

    return JsonResponse(
        {
            "requests": [
                {
                    "id": r.id,
                    "employee_id": r.employee_id,
                    "employee_code": getattr(r.employee, "employee_id", None),
                    "employee_username": r.employee.username,
                    "designation": (_extract_designation_and_reason(r.notes)[0] or getattr(r.employee, "designation", "") or ""),
                    "leave_type_id": r.leave_type_id,
                    "leave_type_name": r.leave_type.name,
                    "start_date": _iso_date(r.start_date),
                    "end_date": _iso_date(r.end_date),
                    "requested_days": str(r.requested_days),
                    "duration_type": r.duration_type,
                    "notes": _extract_designation_and_reason(r.notes)[1],
                    # Backwards compatibility for older JS/templates.
                    "reason": _extract_designation_and_reason(r.notes)[1],
                    "status": _normalize_status(r.status),
                    "admin_comment": r.admin_comment,
                    "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else None,
                }
                for r in qs
            ]
        }
    )


@login_required
@require_POST
def api_create_request(request: HttpRequest):
    if request.user.role != "employee":
        return HttpResponseForbidden("Only employees can create leave requests.")

    body = _json_body(request)
    leave_type_id = body.get("leave_type_id")
    start_date_str = body.get("start_date")
    end_date_str = body.get("end_date")
    duration_type = (body.get("duration_type") or LeaveRequest.Duration.LONG).strip().lower()
    designation = (body.get("designation") or "").strip()
    reason = (body.get("reason") or body.get("notes") or "").strip()
    if designation:
        reason = f"[Designation: {designation}] {reason}" if reason else f"[Designation: {designation}]"

    leave_request, error = _create_leave_request_for_employee(
        employee=request.user,
        leave_type_id=leave_type_id,
        from_date_str=start_date_str,
        to_date_str=end_date_str,
        reason=reason,
        duration_type=duration_type,
    )
    if error:
        return JsonResponse({"error": error}, status=400)

    leave_type = leave_request.leave_type
    start_date = leave_request.start_date
    end_date = leave_request.end_date

    # Notifications: notify employee + admins that a request was submitted.
    Notification.objects.create(
        user=request.user,
        message=f"Leave request submitted: {leave_type.name} ({start_date.isoformat()} to {end_date.isoformat()})",
    )
    User = get_user_model()
    admins = User.objects.filter(role="admin")
    for admin_u in admins:
        Notification.objects.create(
            user=admin_u,
            message=f"New leave request from {request.user.username}: {leave_type.name} ({start_date.isoformat()} to {end_date.isoformat()})",
        )

    return JsonResponse({"request": {"id": leave_request.id, "status": leave_request.status}}, status=201)


@login_required
@require_POST
def api_review_request(request: HttpRequest, request_id: int):
    if request.user.role != "admin":
        return HttpResponseForbidden("Only admin (HR) can review leave requests.")

    leave_request = get_object_or_404(
        LeaveRequest.objects.select_related("employee", "leave_type"),
        id=request_id,
    )

    body = _json_body(request)
    action = (body.get("action") or "").strip().lower()
    admin_comment = (body.get("comment") or "").strip()

    if action not in {"approve", "reject"}:
        return JsonResponse({"error": "action must be approve or reject."}, status=400)

    with transaction.atomic():
        _apply_monthly_accrual(leave_request.employee)

        leave_request = LeaveRequest.objects.select_for_update().select_related("employee", "leave_type").get(id=request_id)
        if leave_request.status != LeaveRequest.Status.PENDING:
            return JsonResponse({"error": "This request has already been reviewed."}, status=409)

        if action == "approve":
            overlap_ok, overlap_error = LeaveValidationService.check_overlapping_leaves(
                employee=leave_request.employee,
                start_date=leave_request.start_date,
                end_date=leave_request.end_date,
                exclude_request_id=leave_request.id,
            )
            if not overlap_ok:
                return JsonResponse({"error": overlap_error}, status=400)

            designation_ok, designation_error = LeaveValidationService.check_designation_capacity(
                employee=leave_request.employee,
                start_date=leave_request.start_date,
                end_date=leave_request.end_date,
                exclude_request_id=leave_request.id,
            )
            if not designation_ok:
                return JsonResponse({"error": designation_error}, status=400)

            if leave_request.leave_type.name != "Leave Without Pay":
                balance = (
                    LeaveBalance.objects.select_for_update()
                    .filter(employee=leave_request.employee, leave_type=leave_request.leave_type)
                    .first()
                )
                if balance is None:
                    return JsonResponse({"error": "Leave balance not initialized for this request."}, status=400)
                if leave_request.requested_days > balance.days_available:
                    return JsonResponse({"error": "Insufficient leave balance to approve this request."}, status=400)

                # Approval impact: used_days increases implicitly through remaining decrement.
                balance.days_available -= leave_request.requested_days
                if balance.days_available < 0:
                    return JsonResponse({"error": "Approval would result in negative leave balance."}, status=400)
                balance.save(update_fields=["days_available", "updated_at"])

            leave_request.status = LeaveRequest.Status.ACTIVE
        else:
            leave_request.status = LeaveRequest.Status.REJECTED

        leave_request.admin_comment = admin_comment
        now_ts = timezone.now()
        leave_request.approved_by_id = request.user.id if action == "approve" else None
        leave_request.decision_date = now_ts
        leave_request.reviewed_by_id = request.user.id
        leave_request.reviewed_at = now_ts
        leave_request.save(
            update_fields=[
                "status",
                "admin_comment",
                "approved_by",
                "decision_date",
                "reviewed_by",
                "reviewed_at",
            ]
        )

    # Notifications: notify employee of decision.
    if leave_request.status in {LeaveRequest.Status.ACTIVE, LeaveRequest.Status.COMPLETED}:
        Notification.objects.create(
            user=leave_request.employee,
            message=f"Your leave was approved: {leave_request.leave_type.name} ({leave_request.start_date.isoformat()} to {leave_request.end_date.isoformat()})",
        )
    else:
        Notification.objects.create(
            user=leave_request.employee,
            message=f"Your leave was rejected: {leave_request.leave_type.name} ({leave_request.start_date.isoformat()} to {leave_request.end_date.isoformat()})",
        )

    return JsonResponse(
        {
            "request": {
                "id": leave_request.id,
                "status": leave_request.status,
                "admin_comment": leave_request.admin_comment,
            }
        }
    )


@login_required
@require_http_methods(["GET"])
def api_notifications(request: HttpRequest):
    qs = Notification.objects.filter(user=request.user).order_by("-created_at")[:30]
    unread_count = Notification.objects.filter(user=request.user, is_read=False).count()
    return JsonResponse(
        {
            "unread_count": unread_count,
            "notifications": [
                {
                    "id": n.id,
                    "message": n.message,
                    "is_read": n.is_read,
                    "created_at": n.created_at.isoformat(),
                }
                for n in qs
            ],
        }
    )


@login_required
@require_POST
def api_notifications_mark_read(request: HttpRequest):
    body = _json_body(request)
    notif_id = body.get("notification_id")
    if notif_id:
        Notification.objects.filter(user=request.user, id=notif_id).update(is_read=True)
    else:
        Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
    return JsonResponse({"ok": True})


@login_required
@require_http_methods(["GET"])
def api_calendar(request: HttpRequest):
    _sync_leave_lifecycle_statuses()
    month_str = request.GET.get("month")  # expected: YYYY-MM
    today = date.today()
    if month_str:
        try:
            year_s, month_s = month_str.split("-", 1)
            year = int(year_s)
            month = int(month_s)
        except Exception:
            return JsonResponse({"error": "Invalid month parameter. Use YYYY-MM."}, status=400)
    else:
        year = today.year
        month = today.month

    calendar_data = generate_month_calendar(month=month, year=year)
    scope = (request.GET.get("scope") or "").strip().lower()
    employee_scope_id = None
    if request.user.role == "employee" and scope != "team":
        employee_scope_id = request.user.id

    mapped_days = map_leave_data(
        month=month,
        year=year,
        employee_id=employee_scope_id,
    )
    holiday_map = get_month_holiday_map(year=year, month=month)

    events = []
    for day_events in mapped_days.values():
        events.extend(day_events)

    unique_events: dict[int, dict] = {}
    for ev in events:
        unique_events[ev["id"]] = ev

    return JsonResponse(
        {
            "month": f"{year:04d}-{month:02d}",
            "calendar": calendar_data,
            "days": mapped_days,
            "holidays": holiday_map,
            "events": list(unique_events.values()),
        }
    )


@login_required
@require_http_methods(["GET"])
def api_calendar_compact(request: HttpRequest):
    month_str = (request.GET.get("month") or "").strip()  # YYYY-MM
    today = timezone.localdate()

    if month_str:
        try:
            year_s, month_s = month_str.split("-", 1)
            year = int(year_s)
            month = int(month_s)
        except Exception:
            return JsonResponse({"error": "Invalid month parameter. Use YYYY-MM."}, status=400)
    else:
        year = today.year
        month = today.month

    if request.user.role == "admin":
        payload = get_admin_calendar(month=month, year=year)
    else:
        payload = get_employee_calendar(request.user, month=month, year=year)

    return JsonResponse(payload)


@login_required
@require_http_methods(["GET"])
def api_reports_meta(request: HttpRequest):
    leave_types = list(LeaveType.objects.filter(name__in=_default_leave_type_names()).order_by("name").values("id", "name"))
    users = []
    if request.user.role == "admin":
        User = get_user_model()
        users = list(User.objects.filter(role="employee").order_by("username").values("id", "username"))
    else:
        users = [{"id": request.user.id, "username": request.user.username}]
    return JsonResponse({"leave_types": leave_types, "users": users})


def _weekday_label(d: date) -> str:
    return d.strftime("%a")


@login_required
@require_http_methods(["GET"])
def api_reports_data(request: HttpRequest):
    """
    Returns:
      - summary cards
      - history rows for the Reports table
    """
    _sync_leave_lifecycle_statuses()
    params = request.GET

    qs = LeaveRequest.objects.all()
    if request.user.role == "employee":
        qs = qs.filter(employee=request.user)

    user_id = params.get("user_id")
    if user_id and request.user.role == "admin":
        qs = qs.filter(employee_id=user_id)

    leave_type_id = params.get("leave_type_id")
    if leave_type_id:
        qs = qs.filter(leave_type_id=leave_type_id)

    duration_type = params.get("duration_type")
    if duration_type:
        qs = qs.filter(duration_type=duration_type)

    status = params.get("status")
    if status:
        # Backwards compatibility: older DB uses `approved` instead of `completed`.
        if status == LeaveRequest.Status.COMPLETED:
            qs = qs.filter(status__in=[LeaveRequest.Status.COMPLETED, LEGACY_STATUS_APPROVED])
        else:
            qs = qs.filter(status=status)

    start_date_str = params.get("start_date")
    end_date_str = params.get("end_date")
    try:
        if start_date_str:
            start_date = date.fromisoformat(start_date_str)
            qs = qs.filter(start_date__gte=start_date)
        if end_date_str:
            end_date = date.fromisoformat(end_date_str)
            qs = qs.filter(start_date__lte=end_date)
    except Exception:
        return JsonResponse({"error": "Invalid date range."}, status=400)

    sort_by = params.get("sort_by") or "date"
    order = (params.get("order") or "desc").lower()
    if order not in {"asc", "desc"}:
        order = "desc"
    prefix = "" if order == "asc" else "-"

    if sort_by == "user":
        qs = qs.order_by(f"{prefix}employee__username", f"{prefix}created_at")
    elif sort_by == "leave_type":
        qs = qs.order_by(f"{prefix}leave_type__name", f"{prefix}created_at")
    elif sort_by == "status":
        qs = qs.order_by(f"{prefix}status", f"{prefix}created_at")
    else:
        qs = qs.order_by(f"{prefix}start_date", f"{prefix}created_at")

    qs = qs.select_related("employee", "leave_type")

    # Summary cards based on current filter scope.
    total_leaves = qs.count()
    leave_days = qs.aggregate(total=Sum("requested_days"))["total"] or Decimal("0.0")
    total_users = qs.values("employee_id").distinct().count()

    rows = []
    for r in qs:
        designation, clean_notes = _extract_designation_and_reason(r.notes)
        rows.append(
            {
                "id": r.id,
                "date": _iso_date(r.start_date),
                "day": _weekday_label(r.start_date),
                "user_id": r.employee_id,
                "employee_code": getattr(r.employee, "employee_id", None),
                "designation": designation or getattr(r.employee, "designation", "") or "",
                "user_username": r.employee.username,
                "leave_type_id": r.leave_type_id,
                "leave_type_name": r.leave_type.name,
                "duration_type": r.duration_type,
                "duration_requested_days": str(r.requested_days),
                "status": _normalize_status(r.status),
                "notes": clean_notes,
                "admin_comment": r.admin_comment,
            }
        )

    # Keep old keys and also enrich with advanced analytics-friendly structures.
    status_distribution = {
        "Pending": qs.filter(status=LeaveRequest.Status.PENDING).count(),
        "Approved": qs.filter(_approved_leave_q()).count(),
        "Rejected": qs.filter(status=LeaveRequest.Status.REJECTED).count(),
    }
    type_counts = qs.values("leave_type__name").annotate(count=Count("id"))
    leave_type_distribution = {"CL": 0, "EL": 0, "ML": 0}
    for item in type_counts:
        code = _leave_type_code(item["leave_type__name"])
        if code in leave_type_distribution:
            leave_type_distribution[code] += item["count"]

    return JsonResponse(
        {
            "summary": {
                "total_leaves": total_leaves,
                "leave_days": str(leave_days),
                "total_users": total_users,
            },
            "rows": rows,
            "status_distribution": status_distribution,
            "leave_type_distribution": leave_type_distribution,
        }
    )


@login_required
@_role_required("admin")
@require_http_methods(["GET"])
def api_reports_advanced(request: HttpRequest):
    """
    JSON endpoint for advanced analytics widgets/charts.
    """
    response = reports_advanced_dashboard(request)
    if getattr(response, "status_code", 200) != 200:
        return JsonResponse({"error": "Unable to load advanced analytics."}, status=400)

    # Recompute compact payload for API consumers.
    from_date_str = (request.GET.get("from_date") or "").strip()
    to_date_str = (request.GET.get("to_date") or "").strip()
    today = timezone.localdate()
    qs = LeaveRequest.objects.select_related("employee", "leave_type")
    if from_date_str:
        try:
            qs = qs.filter(created_at__date__gte=date.fromisoformat(from_date_str))
        except Exception:
            pass
    if to_date_str:
        try:
            qs = qs.filter(created_at__date__lte=date.fromisoformat(to_date_str))
        except Exception:
            pass

    heatmap_from = date.fromisoformat(from_date_str) if from_date_str else (today - timedelta(days=30))
    heatmap_to = date.fromisoformat(to_date_str) if to_date_str else (today + timedelta(days=30))
    heatmap_data = _build_heatmap_data(queryset=qs, from_date=heatmap_from, to_date=heatmap_to)

    monthly_trend_qs = (
        qs.annotate(month=TruncMonth("created_at"))
        .values("month")
        .annotate(count=Count("id"))
        .order_by("month")
    )
    monthly_trend = [
        {
            "month": row["month"].strftime("%Y-%m") if row["month"] else "",
            "count": row["count"],
        }
        for row in monthly_trend_qs
    ]

    status_distribution = {
        "Pending": qs.filter(status=LeaveRequest.Status.PENDING).count(),
        "Approved": qs.filter(_approved_leave_q()).count(),
        "Rejected": qs.filter(status=LeaveRequest.Status.REJECTED).count(),
    }

    type_counts = qs.values("leave_type__name").annotate(count=Count("id"))
    leave_type_distribution = {"CL": 0, "EL": 0, "ML": 0}
    for item in type_counts:
        code = _leave_type_code(item["leave_type__name"])
        if code in leave_type_distribution:
            leave_type_distribution[code] += item["count"]

    top_employees_qs = (
        qs.values("employee_id", "employee__first_name", "employee__last_name", "employee__username")
        .annotate(request_count=Count("id"))
        .order_by("-request_count")[:5]
    )
    top_employees = [
        {
            "employee_id": row["employee_id"],
            "name": f"{row['employee__first_name']} {row['employee__last_name']}".strip() or row["employee__username"],
            "count": row["request_count"],
        }
        for row in top_employees_qs
    ]

    return JsonResponse(
        {
            "line_chart": monthly_trend,
            "pie_chart": status_distribution,
            "bar_chart": leave_type_distribution,
            "heatmap": heatmap_data,
            "top_employees": top_employees,
        }
    )


@login_required
@_role_required("admin")
@require_http_methods(["GET"])
def quick_action_approve_queue(request: HttpRequest):
    return redirect("admin_approvals")


@login_required
@_role_required("admin")
@require_http_methods(["GET"])
def quick_action_generate_report(request: HttpRequest):
    return api_reports_export_csv(request)


@login_required
@_role_required("admin")
@require_http_methods(["GET"])
def quick_action_add_employee(request: HttpRequest):
    return redirect("/admin/employees/?add=1#addEmployeeCard")


@login_required
@_role_required("admin")
@require_http_methods(["GET"])
def quick_action_update_policy(request: HttpRequest):
    messages.info(request, "Use policy management API to review and update leave policies.")
    return redirect("admin_reports")


@login_required
@_role_required("admin")
@require_http_methods(["GET"])
def api_policy_list(request: HttpRequest):
    LeavePolicyService.ensure_default_policies()
    policies = []
    leave_types_by_name = {
        lt.name: lt
        for lt in LeaveType.objects.filter(name__in=_default_leave_type_names()).order_by("name")
    }
    for row in _dashboard_leave_policy_rows():
        leave_type = leave_types_by_name.get(row["name"])
        if not leave_type:
            continue
        policy = LeavePolicyService.get_policy(leave_type)
        policies.append(
            {
                "leave_type_id": leave_type.id,
                "leave_type": leave_type.name,
                "category": row.get("category", "CL"),
                "sub_category": row.get("sub_category", leave_type.name),
                "code": row.get("code", "N/A"),
                "max_days": str(policy.max_days),
                "carry_forward": policy.carry_forward,
                "rules": policy.rules,
            }
        )
    return JsonResponse({"policies": policies})


@login_required
@_role_required("admin")
@require_POST
def api_policy_update(request: HttpRequest):
    body = _json_body(request)
    leave_type_id = body.get("leave_type_id")
    if not leave_type_id:
        return JsonResponse({"error": "leave_type_id is required."}, status=400)

    leave_type = get_object_or_404(LeaveType, id=leave_type_id)
    canonical_name_set = {n.lower() for n in _default_leave_type_names()}
    leave_name_key = (leave_type.name or "").strip().lower()
    if leave_name_key not in canonical_name_set:
        return JsonResponse(
            {
                "error": "Only canonical leave types can be updated via this endpoint.",
                "leave_type": leave_type.name,
            },
            status=400,
        )

    canonical_meta = _policy_meta_for_leave_name(leave_type.name)
    requested_category = body.get("category")
    requested_sub_category = body.get("sub_category")
    if requested_category is not None and str(requested_category).strip().upper() != str(canonical_meta["category"]).upper():
        return JsonResponse(
            {
                "error": "category is read-only and must match canonical taxonomy.",
                "expected_category": canonical_meta["category"],
            },
            status=400,
        )
    if requested_sub_category is not None and str(requested_sub_category).strip().lower() != str(canonical_meta["sub_category"]).strip().lower():
        return JsonResponse(
            {
                "error": "sub_category is read-only and must match canonical taxonomy.",
                "expected_sub_category": canonical_meta["sub_category"],
            },
            status=400,
        )

    policy = LeavePolicyService.get_policy(leave_type)

    try:
        max_days_raw = body.get("max_days")
        if max_days_raw is not None:
            max_days_value = Decimal(str(max_days_raw))
            if max_days_value < 0:
                return JsonResponse({"error": "max_days must be non-negative."}, status=400)
            policy.max_days = max_days_value

        if "carry_forward" in body:
            policy.carry_forward = bool(body.get("carry_forward"))

        if "rules" in body:
            policy.rules = str(body.get("rules") or "").strip()

        policy.save(update_fields=["max_days", "carry_forward", "rules", "updated_at"])
        return JsonResponse(
            {
                "ok": True,
                "leave_type": leave_type.name,
                "category": canonical_meta["category"],
                "sub_category": canonical_meta["sub_category"],
            }
        )
    except Exception as exc:
        return JsonResponse({"error": str(exc)}, status=400)


@login_required
@require_http_methods(["GET"])
def api_reports_export_csv(request: HttpRequest):
    """
    Exports the same filtered rows as `api_reports_data` to CSV.
    """
    res = api_reports_data(request)
    if getattr(res, "status_code", 200) != 200:
        return res
    import json

    payload = json.loads(res.content.decode("utf-8"))
    rows = payload.get("rows", [])

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Date", "Day", "User", "Leave Type", "Duration", "Requested Days", "Status", "Notes"])
    for r in rows:
        writer.writerow(
            [
                r.get("date"),
                r.get("day"),
                r.get("user_username"),
                r.get("leave_type_name"),
                r.get("duration_type"),
                r.get("duration_requested_days"),
                r.get("status"),
                r.get("notes"),
            ]
        )
    csv_bytes = output.getvalue()
    output.close()

    response = HttpResponse(csv_bytes, content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="leave_reports.csv"'
    return response


@login_required
@require_POST
def api_delete_request(request: HttpRequest):
    if request.user.role not in {"admin", "employee"}:
        return HttpResponseForbidden("Invalid role.")

    body = _json_body(request)
    request_id = body.get("request_id")
    if not request_id:
        return JsonResponse({"error": "request_id is required."}, status=400)

    leave_request = get_object_or_404(LeaveRequest.objects.select_related("employee", "leave_type"), id=request_id)

    if request.user.role == "employee" and leave_request.employee_id != request.user.id:
        return HttpResponseForbidden("Cannot delete other employees' requests.")

    # Permanent deletion without balance reversal is only safe if it has never been approved.
    if leave_request.status not in {LeaveRequest.Status.PENDING, LeaveRequest.Status.REJECTED}:
        return JsonResponse({"error": "Only pending/rejected requests can be deleted."}, status=400)

    leave_request.delete()
    return JsonResponse({"ok": True})


# ============================================================================
# ENHANCED LEAVE MANAGEMENT ENDPOINTS
# ============================================================================

from .services import (
    LeaveValidationService,
    LeaveFilterService,
    LeaveReportingService,
    LeaveHistoryService
)
from .forms import (
    LeaveRequestFilterForm,
    LeaveHistoryFilterForm,
    LeaveStatisticsFilterForm,
    LeaveValidationQueryForm,
)


@login_required
@require_http_methods(["GET"])
def api_leave_requests_filtered(request: HttpRequest):
    """
    Get leave requests with advanced filtering.
    
    GET /api/leave-requests/filtered/?employee_id=1&status=pending&start_date=2024-01-01&end_date=2024-12-31
    
    Query parameters:
        - employee_id: Filter by employee
        - employee_name: Search employee name
        - leave_type_id: Filter by leave type
        - status: Filter by status (pending, active, completed, rejected)
        - start_date: Filter from date (YYYY-MM-DD)
        - end_date: Filter to date (YYYY-MM-DD)
        - duration_type: full, half, long
        - search_reason: Search in notes/reason
        - order_by: Field to sort by (default: -created_at)
    """
    form = LeaveRequestFilterForm(request.GET)
    if not form.is_valid():
        return JsonResponse({"errors": form.errors}, status=400)

    try:
        _sync_leave_lifecycle_statuses()
        params = form.cleaned_data

        if request.user.role == "employee":
            base_qs = LeaveRequest.objects.filter(employee=request.user)
        else:
            base_qs = LeaveRequest.objects.all()

        order_by = params.get("order_by") or "-created_at"
        qs = LeaveFilterService.filter_requests(
            queryset=base_qs,
            employee_id=params.get("employee_id"),
            employee_name=params.get("employee_name"),
            leave_type_id=params.get("leave_type_id"),
            status=params.get("status"),
            start_date=params.get("start_date"),
            end_date=params.get("end_date"),
            duration_type=params.get("duration_type"),
            search_reason=params.get("search_reason"),
            order_by=order_by,
        )

        total_count = qs.count()
        pending_count = qs.filter(status=LeaveRequest.Status.PENDING).count()
        approved_count = qs.filter(status__in=[LeaveRequest.Status.ACTIVE, LeaveRequest.Status.COMPLETED, LEGACY_STATUS_APPROVED]).count()
        rejected_count = qs.filter(status=LeaveRequest.Status.REJECTED).count()

        page_num = params.get("page") or 1
        page_size = params.get("page_size") or 12
        paginator = Paginator(qs, page_size)
        page_obj = paginator.get_page(page_num)

        today = timezone.localdate()
        high_freq_counts = {
            row["employee_id"]: row["count"]
            for row in LeaveRequest.objects.filter(created_at__date__gte=today - timedelta(days=90))
            .values("employee_id")
            .annotate(count=Count("id"))
        }

        requests_list = []
        page_requests = list(page_obj.object_list)

        balance_map: dict[tuple[int, int], Decimal] = {}
        req_pairs = {
            (r.employee_id, r.leave_type_id)
            for r in page_requests
            if r.status == LeaveRequest.Status.PENDING and (r.leave_type.name or "").strip().lower() != "leave without pay"
        }
        if req_pairs:
            employee_ids = list({emp for emp, _ in req_pairs})
            leave_type_ids = list({lt for _, lt in req_pairs})
            for bal in LeaveBalance.objects.filter(employee_id__in=employee_ids, leave_type_id__in=leave_type_ids).values(
                "employee_id", "leave_type_id", "days_available"
            ):
                balance_map[(bal["employee_id"], bal["leave_type_id"])] = Decimal(str(bal["days_available"]))

        for r in page_requests:
            long_leave = r.requested_days >= Decimal("7.0")
            urgent = r.status == LeaveRequest.Status.PENDING and r.start_date <= (today + timedelta(days=2))
            high_frequency = high_freq_counts.get(r.employee_id, 0) >= 4
            designation, clean_reason = _extract_designation_and_reason(r.notes)

            available_balance = None
            balance_after = None
            if r.status == LeaveRequest.Status.PENDING and (r.leave_type.name or "").strip().lower() != "leave without pay":
                available_balance = balance_map.get((r.employee_id, r.leave_type_id))
                if available_balance is not None:
                    balance_after = available_balance - Decimal(str(r.requested_days))

            requests_list.append(
                {
                    "id": r.id,
                    "employee_id": r.employee_id,
                    "employee_code": getattr(r.employee, "employee_id", None),
                    "employee_name": f"{r.employee.first_name} {r.employee.last_name}".strip() or r.employee.username,
                    "employee_username": r.employee.username,
                    "designation": designation or getattr(r.employee, "designation", "") or "",
                    "leave_type": r.leave_type.name,
                    "start_date": r.start_date.isoformat(),
                    "end_date": r.end_date.isoformat(),
                    "duration": str(r.requested_days),
                    "duration_type": r.duration_type,
                    "reason": clean_reason,
                    "status": _normalize_status(r.status),
                    "status_label": _status_label(r.status),
                    "admin_comment": r.admin_comment,
                    "applied_date": r.created_at.isoformat(),
                    "reviewed_date": r.reviewed_at.isoformat() if r.reviewed_at else None,
                    "available_balance": str(available_balance) if available_balance is not None else None,
                    "balance_after_approval": str(balance_after) if balance_after is not None else None,
                    "priority_score": (3 if urgent else 0) + (2 if long_leave else 0) + (1 if high_frequency else 0),
                    "flags": {
                        "urgent": urgent,
                        "long_leave": long_leave,
                        "high_frequency": high_frequency,
                    },
                }
            )

        return JsonResponse(
            {
                "count": paginator.count,
                "page": page_obj.number,
                "num_pages": paginator.num_pages,
                "has_next": page_obj.has_next(),
                "has_previous": page_obj.has_previous(),
                "summary": {
                    "total_requests": total_count,
                    "pending_requests": pending_count,
                    "approved_requests": approved_count,
                    "rejected_requests": rejected_count,
                },
                "requests": requests_list,
            }
        )
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=400)


@login_required
@require_http_methods(["GET"])
def api_pending_approvals(request: HttpRequest):
    """
    Get pending leave requests for admin approval with filters.
    Only accessible to admins.
    
    GET /api/approvals/pending/?employee_name=john&leave_type_id=1
    """
    if request.user.role != "admin":
        return HttpResponseForbidden("Only admins can view pending approvals.")
    
    try:
        _sync_leave_lifecycle_statuses()
        form = LeaveRequestFilterForm(request.GET)
        if not form.is_valid():
            return JsonResponse({"errors": form.errors}, status=400)

        params = form.cleaned_data
        qs = LeaveFilterService.filter_requests(
            queryset=LeaveRequest.objects.filter(status=LeaveRequest.Status.PENDING),
            employee_id=params.get("employee_id"),
            employee_name=params.get("employee_name"),
            leave_type_id=params.get("leave_type_id"),
            status=LeaveRequest.Status.PENDING,
            start_date=params.get("start_date"),
            end_date=params.get("end_date"),
            duration_type=params.get("duration_type"),
            search_reason=params.get("search_reason"),
            order_by=params.get("order_by") or "start_date",
        )

        # Priority queue: nearest start date first, then latest submitted.
        qs = qs.order_by("start_date", "-created_at")

        page_num = params.get("page") or 1
        page_size = params.get("page_size") or 12
        paginator = Paginator(qs, page_size)
        page_obj = paginator.get_page(page_num)

        pending = [
            {
                "id": r.id,
                "employee_id": r.employee_id,
                "employee_code": getattr(r.employee, "employee_id", None),
                "employee_name": f"{r.employee.first_name} {r.employee.last_name}".strip() or r.employee.username,
                "employee_username": r.employee.username,
                "designation": (_extract_designation_and_reason(r.notes)[0] or getattr(r.employee, "designation", "") or ""),
                "leave_type": r.leave_type.name,
                "start_date": r.start_date.isoformat(),
                "end_date": r.end_date.isoformat(),
                "duration": str(r.requested_days),
                "duration_type": r.duration_type,
                "reason": _extract_designation_and_reason(r.notes)[1],
                "status": r.status,
                "applied_date": r.created_at.isoformat(),
            }
            for r in page_obj.object_list
        ]

        return JsonResponse(
            {
                "count": paginator.count,
                "page": page_obj.number,
                "num_pages": paginator.num_pages,
                "pending_requests": pending,
            }
        )
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=400)


@login_required
@require_http_methods(["GET"])
def api_leave_statistics(request: HttpRequest):
    """
    Get leave statistics for reporting.
    
    GET /api/reports/statistics/?start_date=2024-01-01&end_date=2024-12-31&employee_id=1
    """
    form = LeaveStatisticsFilterForm(request.GET)
    if not form.is_valid():
        return JsonResponse({"errors": form.errors}, status=400)

    try:
        cleaned = form.cleaned_data

        employee_id = None
        if cleaned.get("employee_id") and request.user.role == "admin":
            employee_id = cleaned.get("employee_id")
        elif request.user.role == "employee":
            employee_id = request.user.id
        
        stats = LeaveReportingService.get_leave_statistics(
            start_date=cleaned.get("start_date"),
            end_date=cleaned.get("end_date"),
            employee_id=employee_id,
        )
        
        return JsonResponse(stats)
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=400)


@login_required
@require_http_methods(["GET"])
def api_employee_leave_summary(request: HttpRequest, employee_id: int):
    """
    Get leave summary for a specific employee.
    
    GET /api/employees/{id}/leave-summary/
    """
    if request.user.role != "admin" and request.user.id != employee_id:
        return HttpResponseForbidden("You can only view your own summary.")
    
    try:
        summary = LeaveReportingService.get_employee_leave_summary(employee_id)
        if not summary:
            return JsonResponse({"error": "Employee not found"}, status=404)
        
        return JsonResponse(summary)
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)


@login_required
@require_http_methods(["GET"])
def api_leave_history(request: HttpRequest):
    """
    Get leave history for employee.
    
    GET /api/leave-history/?status=completed&leave_type_id=1&search_reason=vacation
    """
    form = LeaveHistoryFilterForm(request.GET)
    if not form.is_valid():
        return JsonResponse({"errors": form.errors}, status=400)

    cleaned = form.cleaned_data

    employee_id = request.user.id
    if request.user.role == "admin" and cleaned.get("employee_id"):
        employee_id = cleaned.get("employee_id")
    
    try:
        history = LeaveHistoryService.get_employee_history(
            employee_id=employee_id,
            status=cleaned.get("status"),
            leave_type_id=cleaned.get("leave_type_id"),
            search_reason=cleaned.get("search_reason"),
            limit=cleaned.get("limit") or 100,
        )
        
        return JsonResponse({
            "count": len(history),
            "history": history,
        })
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=400)


@login_required
@require_http_methods(["GET"])
def api_validate_leave_request(request: HttpRequest):
    """
    Validate a leave request before submission.
    Checks balance, overlaps, and date validity.
    
    GET /api/validate-leave/?leave_type_id=1&start_date=2024-02-01&end_date=2024-02-05&duration_type=long
    """
    form = LeaveValidationQueryForm(request.GET)
    if not form.is_valid():
        return JsonResponse({"errors": form.errors}, status=400)

    try:
        cleaned = form.cleaned_data
        start_date = cleaned.get("start_date")
        end_date = cleaned.get("end_date")
        duration_type = cleaned.get("duration_type")
        leave_type = LeaveType.objects.get(id=cleaned.get("leave_type_id"))
        
        # Validate dates
        date_valid, date_error = LeaveValidationService.validate_date_range(start_date, end_date)
        if not date_valid:
            return JsonResponse({"valid": False, "error": date_error}, status=400)
        
        # Calculate duration
        requested_days = LeaveRequest.calculate_requested_days(
            duration_type=duration_type,
            start_date=start_date,
            end_date=end_date,
        )

        policy_valid, policy_error = LeavePolicyService.validate_request(leave_type, requested_days)
        
        # Check balance
        balance_valid, balance_error, available = LeaveValidationService.validate_sufficient_balance(
            request.user,
            leave_type,
            requested_days
        )
        
        # Check overlaps
        overlap_valid, overlap_error = LeaveValidationService.check_overlapping_leaves(
            request.user,
            start_date,
            end_date,
        )
        
        return JsonResponse({
            "valid": date_valid and balance_valid and overlap_valid and policy_valid,
            "messages": {
                "date": date_error if not date_valid else None,
                "balance": balance_error if not balance_valid else None,
                "overlap": overlap_error if not overlap_valid else None,
                "policy": policy_error if not policy_valid else None,
            },
            "available_balance": str(available) if available else None,
            "requested_days": str(requested_days),
        })
    except LeaveType.DoesNotExist:
        return JsonResponse({"error": "Invalid leave type"}, status=400)
    except ValueError as e:
        return JsonResponse({"error": str(e)}, status=400)