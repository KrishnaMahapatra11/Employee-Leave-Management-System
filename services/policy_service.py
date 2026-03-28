from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.db import transaction

from leaves.models import LeaveBalance, LeavePolicy, LeaveType


class LeavePolicyService:
    """Policy orchestration for leave validation and balance rules."""

    @staticmethod
    def ensure_default_policies() -> None:
        for leave_type in LeaveType.objects.all():
            LeavePolicy.objects.get_or_create(
                leave_type=leave_type,
                defaults={
                    "max_days": Decimal(str(leave_type.default_balance_days)),
                    "carry_forward": False,
                    "rules": "",
                },
            )

    @staticmethod
    def get_policy(leave_type: LeaveType) -> LeavePolicy:
        policy, _ = LeavePolicy.objects.get_or_create(
            leave_type=leave_type,
            defaults={
                "max_days": Decimal(str(leave_type.default_balance_days)),
                "carry_forward": False,
                "rules": "",
            },
        )
        return policy

    @staticmethod
    def validate_request(leave_type: LeaveType, requested_days: Decimal) -> tuple[bool, str | None]:
        policy = LeavePolicyService.get_policy(leave_type)
        if policy.max_days and requested_days > policy.max_days:
            return False, f"Requested days exceed policy max ({policy.max_days}) for {leave_type.name}."
        return True, None

    @staticmethod
    def apply_balance_cap(balance: LeaveBalance) -> None:
        """Enforce max_days as hard cap after monthly accrual."""
        policy = LeavePolicyService.get_policy(balance.leave_type)
        if policy.max_days and balance.days_available > policy.max_days:
            balance.days_available = policy.max_days
            balance.save(update_fields=["days_available", "updated_at"])

    @staticmethod
    @transaction.atomic
    def assign_employee_default_policies(employee) -> None:
        """Ensure CL/EL/ML balances + policy-aware initialization for newly added employee."""
        month_start = date.today().replace(day=1)
        leave_types = LeaveType.objects.filter(name__iregex=r"(Casual|Earned|Sick|Medical|\bCL\b|\bEL\b|\bML\b)")
        for leave_type in leave_types:
            policy = LeavePolicyService.get_policy(leave_type)
            LeaveBalance.objects.get_or_create(
                employee=employee,
                leave_type=leave_type,
                defaults={
                    "days_available": policy.max_days if policy.max_days else Decimal(str(leave_type.default_balance_days)),
                    "last_accrual_month": month_start,
                },
            )
