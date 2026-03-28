from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from leaves.models import LeaveBalance, LeavePolicy, LeaveType


INDIAN_POLICY_DEFAULTS = {
    "Sick Leave": {"days": Decimal("12.0"), "accrual": 0},
    "Earned Leave": {"days": Decimal("18.0"), "accrual": 0},
    "Casual Leave": {"days": Decimal("12.0"), "accrual": 0},
    "Maternity Leave": {"days": Decimal("182.0"), "accrual": 0},
    "Paternity Leave": {"days": Decimal("15.0"), "accrual": 0},
    "Bereavement Leave": {"days": Decimal("3.0"), "accrual": 0},
    "Compensatory Off": {"days": Decimal("2.0"), "accrual": 0},
    "Leave Without Pay": {"days": Decimal("0.0"), "accrual": 0},
}


class Command(BaseCommand):
    help = (
        "Apply Indian leave baseline defaults to leave types and policies, "
        "and optionally reset employee balances."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset-balances",
            action="store_true",
            help="Reset days_available to baseline values for all employee leave balances.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        reset_balances = bool(options.get("reset_balances"))
        current_month_start = date.today().replace(day=1)

        updated_types = 0
        updated_policies = 0
        updated_balances = 0

        for name, cfg in INDIAN_POLICY_DEFAULTS.items():
            default_days = int(cfg["days"])
            accrual = int(cfg["accrual"])

            leave_type, _ = LeaveType.objects.update_or_create(
                name=name,
                defaults={
                    "default_balance_days": default_days,
                    "accrual_per_month_days": accrual,
                },
            )
            updated_types += 1

            LeavePolicy.objects.update_or_create(
                leave_type=leave_type,
                defaults={
                    "max_days": cfg["days"],
                    "carry_forward": False,
                },
            )
            updated_policies += 1

            if reset_balances:
                updated_balances += LeaveBalance.objects.filter(leave_type=leave_type).update(
                    days_available=cfg["days"],
                    last_accrual_month=current_month_start,
                )

        self.stdout.write(
            self.style.SUCCESS(
                f"Applied Indian policy defaults: leave_types={updated_types}, policies={updated_policies}, "
                f"balances_reset={updated_balances if reset_balances else 0}."
            )
        )
