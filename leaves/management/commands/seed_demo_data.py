from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from leaves.models import LeaveBalance, LeaveType


class Command(BaseCommand):
    help = "Seed demo data: default leave types, sample manager/employees, and initial leave balances."

    def add_arguments(self, parser):
        parser.add_argument("--employees", type=int, default=10, help="Number of demo employee accounts to create.")
        parser.add_argument("--reset-balances", action="store_true", help="Reset balances to default values for demo users.")

        parser.add_argument("--admin-username", type=str, default="admin1")
        parser.add_argument("--admin-password", type=str, default="Password123!")
        parser.add_argument("--employee-prefix", type=str, default="emp")
        parser.add_argument("--employee-password", type=str, default="Password123!")

    @transaction.atomic
    def handle(self, *args, **options):
        User = get_user_model()

        # Create or update leave types (defaults aligned with requirement).
        defaults = [
            ("Sick Leave", 10, 10),
            ("Earned Leave", 15, 15),
            ("Casual Leave", 5, 5),
            ("Maternity Leave", 90, 0),
            ("Paternity Leave", 10, 0),
            ("Bereavement Leave", 3, 0),
            ("Compensatory Off", 5, 5),
            # Unlimited balance (we model as a very large number; no accrual).
            ("Leave Without Pay", 9999, 0),
        ]

        for name, default_days, accrual_days in defaults:
            LeaveType.objects.update_or_create(
                name=name,
                defaults={"default_balance_days": default_days, "accrual_per_month_days": accrual_days},
            )

        leave_types = list(LeaveType.objects.order_by("name"))

        from datetime import date

        # Create/update admin + employee demo accounts.
        admin_username = options["admin_username"]
        admin_password = options["admin_password"]
        admin_user, _ = User.objects.get_or_create(username=admin_username)
        admin_user.role = "admin"
        admin_user.email = f"{admin_username}@company.com"
        if not admin_user.check_password(admin_password):
            admin_user.set_password(admin_password)
        admin_user.save()

        for i in range(1, options["employees"] + 1):
            emp_username = f"{options['employee_prefix']}{i}"
            emp_password = options["employee_password"]
            emp_user, _ = User.objects.get_or_create(username=emp_username)
            emp_user.role = "employee"
            emp_user.email = f"{emp_username}@company.com"
            if not emp_user.check_password(emp_password):
                emp_user.set_password(emp_password)
            emp_user.save()

        # Initialize balances for employees.
        employees_qs = User.objects.filter(role="employee")

        current_month_start = date.today().replace(day=1)
        for profile in employees_qs:
            for lt in leave_types:
                bal, created = LeaveBalance.objects.get_or_create(
                    employee=profile,
                    leave_type=lt,
                    defaults={
                        "days_available": lt.default_balance_days,
                        "last_accrual_month": current_month_start,
                    },
                )
                if not created and options["reset_balances"]:
                    bal.days_available = lt.default_balance_days
                    bal.last_accrual_month = current_month_start
                    bal.save(update_fields=["days_available", "updated_at"])

        self.stdout.write(self.style.SUCCESS("Done seeding leave types and balances."))

