from __future__ import annotations

from collections import OrderedDict
from datetime import date
from typing import Any

from django.core.cache import cache

from leaves.models import Holiday


CACHE_TIMEOUT_SECONDS = 60 * 30


def _serialize_holiday(holiday: Holiday, today: date) -> dict[str, Any]:
    days_remaining = (holiday.date - today).days
    return {
        "id": holiday.id,
        "name": holiday.name,
        "date": holiday.date.isoformat(),
        "formatted_date": holiday.date.strftime("%b %d, %Y"),
        "day_name": holiday.date.strftime("%A"),
        "year": holiday.date.year,
        "month": holiday.date.month,
        "type": holiday.type,
        "description": holiday.description,
        "is_optional": holiday.is_optional,
        "days_remaining": days_remaining,
        # Backward-compatible alias used by existing templates/widgets.
        "days_until": days_remaining,
    }


def _month_name(month_num: int) -> str:
    return date(2000, month_num, 1).strftime("%B")


def _add_months(base: date, months: int) -> date:
    month_index = (base.month - 1) + months
    year = base.year + month_index // 12
    month = (month_index % 12) + 1
    # Clamp to avoid invalid dates (e.g. Feb 30)
    day = min(base.day, 28)
    return date(year, month, day)


def get_upcoming_holidays(*, limit: int = 10, from_date: date | None = None) -> list[dict[str, Any]]:
    today = from_date or date.today()
    cache_key = f"holidays:upcoming:{today.isoformat()}:{limit}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    holidays = list(Holiday.objects.filter(date__gte=today).order_by("date")[:limit])
    payload = [_serialize_holiday(h, today) for h in holidays]
    cache.set(cache_key, payload, CACHE_TIMEOUT_SECONDS)
    return payload


def get_upcoming_holidays_within_months(
    *,
    months_ahead: int = 2,
    limit: int | None = None,
    from_date: date | None = None,
) -> list[dict[str, Any]]:
    today = from_date or date.today()
    end_date = _add_months(today, max(0, months_ahead))
    cache_key = f"holidays:upcoming-window:{today.isoformat()}:{end_date.isoformat()}:{limit}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    qs = Holiday.objects.filter(date__gte=today, date__lte=end_date).order_by("date")
    if limit is not None:
        qs = qs[:limit]
    holidays = list(qs)
    payload = [_serialize_holiday(h, today) for h in holidays]
    cache.set(cache_key, payload, CACHE_TIMEOUT_SECONDS)
    return payload


def get_dashboard_holiday_window(*, from_date: date | None = None) -> dict[str, Any]:
    """
    Returns a sliding-window payload for dashboards:
    - current month holidays (from today onward)
    - next month holidays
    - immediate next holiday
    """
    today = from_date or date.today()
    current_month = today.month
    current_year = today.year

    if current_month == 12:
        next_month = 1
        next_year = current_year + 1
    else:
        next_month = current_month + 1
        next_year = current_year

    cache_key = (
        f"holidays:dashboard-window:{today.isoformat()}:"
        f"{current_year:04d}-{current_month:02d}:{next_year:04d}-{next_month:02d}"
    )
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    current_month_items = list(
        Holiday.objects.filter(
            date__year=current_year,
            date__month=current_month,
            date__gte=today,
        ).order_by("date", "name")
    )
    next_month_items = list(
        Holiday.objects.filter(
            date__year=next_year,
            date__month=next_month,
        ).order_by("date", "name")
    )

    payload = {
        "current_month": {
            "name": _month_name(current_month),
            "year": current_year,
            "holidays": [_serialize_holiday(item, today) for item in current_month_items],
        },
        "next_month": {
            "name": _month_name(next_month),
            "year": next_year,
            "holidays": [_serialize_holiday(item, today) for item in next_month_items],
        },
        "next_holiday": get_next_holiday_by_month_rollover(from_date=today),
    }

    cache.set(cache_key, payload, CACHE_TIMEOUT_SECONDS)
    return payload


def get_monthly_holidays(*, year: int = 2026) -> OrderedDict[str, list[dict[str, Any]]]:
    cache_key = f"holidays:monthly:{year}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    holidays = list(Holiday.objects.filter(date__year=year).order_by("date"))
    grouped: OrderedDict[str, list[dict[str, Any]]] = OrderedDict()
    for holiday in holidays:
        month_name = _month_name(holiday.date.month)
        grouped.setdefault(month_name, []).append(_serialize_holiday(holiday, date.today()))

    cache.set(cache_key, grouped, CACHE_TIMEOUT_SECONDS)
    return grouped


def get_next_holiday(*, from_date: date | None = None) -> dict[str, Any] | None:
    today = from_date or date.today()
    cache_key = f"holidays:next:{today.isoformat()}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    holiday = Holiday.objects.filter(date__gte=today).order_by("date").first()
    payload = _serialize_holiday(holiday, today) if holiday else None
    cache.set(cache_key, payload, CACHE_TIMEOUT_SECONDS)
    return payload


def get_next_holiday_by_month_rollover(*, from_date: date | None = None) -> dict[str, Any] | None:
    """
    Finds the nearest upcoming holiday using month-by-month rollover logic.
    1) Try current month from today onwards
    2) If empty, check next month, and so on
    """
    today = from_date or date.today()
    cache_key = f"holidays:next-month-rollover:{today.isoformat()}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    # Search up to 24 months ahead to remain future-year ready.
    year = today.year
    month = today.month

    for _ in range(24):
        month_qs = Holiday.objects.filter(date__year=year, date__month=month)
        if year == today.year and month == today.month:
            month_qs = month_qs.filter(date__gte=today)

        holiday = month_qs.order_by("date").first()
        if holiday:
            payload = _serialize_holiday(holiday, today)
            cache.set(cache_key, payload, CACHE_TIMEOUT_SECONDS)
            return payload

        month += 1
        if month > 12:
            month = 1
            year += 1

    payload = get_next_holiday(from_date=today)
    cache.set(cache_key, payload, CACHE_TIMEOUT_SECONDS)
    return payload


def get_month_holiday_map(*, year: int, month: int) -> dict[str, list[dict[str, Any]]]:
    cache_key = f"holidays:month-map:{year:04d}-{month:02d}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    items = Holiday.objects.filter(date__year=year, date__month=month).order_by("date", "name")
    today = date.today()
    mapping: dict[str, list[dict[str, Any]]] = {}
    for holiday in items:
        key = holiday.date.isoformat()
        mapping.setdefault(key, []).append(_serialize_holiday(holiday, today))

    cache.set(cache_key, mapping, CACHE_TIMEOUT_SECONDS)
    return mapping
