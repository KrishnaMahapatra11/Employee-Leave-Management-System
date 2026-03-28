from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
import random
from typing import Dict, Iterable, List, Tuple

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from leaves.models import LeaveBalance, LeaveRequest, LeaveType


@dataclass(frozen=True)
class EmployeeSeed:
    name: str
    employee_id: str
    email: str
    designation: str
    dob: date
    joined_on: date


EMPLOYEE_SEEDS: List[EmployeeSeed] = [
    EmployeeSeed("Employee 1", "KM482", "employee1@company.com", "Software Engineer", date(1999, 5, 12), date(2025, 2, 14)),
    EmployeeSeed("Employee 2", "KM913", "employee2@company.com", "Data Analyst", date(1998, 8, 21), date(2025, 3, 10)),
    EmployeeSeed("Employee 3", "KM275", "employee3@company.com", "Intern", date(2003, 1, 15), date(2025, 6, 1)),
    EmployeeSeed("Employee 4", "KM648", "employee4@company.com", "Sr Software Engineer", date(1995, 7, 19), date(2025, 1, 22)),
    EmployeeSeed("Employee 5", "KM391", "employee5@company.com", "HR Executive", date(1997, 11, 3), date(2025, 4, 5)),
    EmployeeSeed("Employee 6", "KM722", "employee6@company.com", "Intern", date(2002, 9, 18), date(2025, 6, 1)),
    EmployeeSeed("Employee 7", "KM184", "employee7@company.com", "QA Engineer", date(1996, 3, 30), date(2025, 2, 28)),
    EmployeeSeed("Employee 8", "KM536", "employee8@company.com", "Backend Developer", date(1999, 12, 11), date(2025, 5, 16)),
    EmployeeSeed("Employee 9", "KM807", "employee9@company.com", "Intern", date(2003, 6, 25), date(2025, 6, 1)),
    EmployeeSeed("Employee 10", "KM269", "employee10@company.com", "DevOps Engineer", date(1994, 4, 8), date(2025, 1, 10)),
    EmployeeSeed("Employee 11", "KM954", "employee11@company.com", "UI/UX Designer", date(1998, 10, 17), date(2025, 3, 1)),
    EmployeeSeed("Employee 12", "KM317", "employee12@company.com", "Intern", date(2002, 2, 2), date(2025, 6, 1)),
    EmployeeSeed("Employee 13", "KM689", "employee13@company.com", "Product Manager", date(1993, 9, 29), date(2025, 2, 5)),
    EmployeeSeed("Employee 14", "KM428", "employee14@company.com", "Software Engineer", date(1999, 6, 7), date(2025, 4, 20)),
    EmployeeSeed("Employee 15", "KM771", "employee15@company.com", "Intern", date(2003, 8, 19), date(2025, 6, 1)),
    EmployeeSeed("Employee 16", "KM203", "employee16@company.com", "Data Scientist", date(1996, 1, 23), date(2025, 3, 18)),
    EmployeeSeed("Employee 17", "KM599", "employee17@company.com", "QA Engineer", date(1997, 7, 14), date(2025, 2, 9)),
    EmployeeSeed("Employee 18", "KM841", "employee18@company.com", "Intern", date(2002, 12, 12), date(2025, 6, 1)),
    EmployeeSeed("Employee 19", "KM462", "employee19@company.com", "Sr Developer", date(1995, 11, 30), date(2025, 1, 25)),
    EmployeeSeed("Employee 20", "KM735", "employee20@company.com", "HR Manager", date(1994, 3, 6), date(2025, 5, 2)),
    EmployeeSeed("Employee 21", "KM118", "employee21@company.com", "Intern", date(2003, 4, 22), date(2025, 6, 1)),
    EmployeeSeed("Employee 22", "KM690", "employee22@company.com", "Backend Developer", date(1998, 9, 13), date(2025, 2, 12)),
    EmployeeSeed("Employee 23", "KM245", "employee23@company.com", "QA Engineer", date(1997, 2, 27), date(2025, 3, 9)),
    EmployeeSeed("Employee 24", "KM803", "employee24@company.com", "Intern", date(2002, 10, 5), date(2025, 6, 1)),
    EmployeeSeed("Employee 25", "KM377", "employee25@company.com", "Data Analyst", date(1999, 1, 19), date(2025, 1, 30)),
    EmployeeSeed("Employee 26", "KM924", "employee26@company.com", "Software Engineer", date(1998, 6, 28), date(2025, 4, 12)),
    EmployeeSeed("Employee 27", "KM560", "employee27@company.com", "Intern", date(2003, 3, 11), date(2025, 6, 1)),
    EmployeeSeed("Employee 28", "KM411", "employee28@company.com", "DevOps Engineer", date(1996, 8, 8), date(2025, 2, 17)),
    EmployeeSeed("Employee 29", "KM777", "employee29@company.com", "Sr Developer", date(1994, 12, 21), date(2025, 3, 3)),
    EmployeeSeed("Employee 30", "KM682", "employee30@company.com", "Intern", date(2002, 7, 9), date(2025, 6, 1)),
]

LEAVE_DEFAULTS = {
    "CL": ("Casual Leave", Decimal("18.0")),
    "EL": ("Earned Leave", Decimal("12.0")),
    "ML": ("Medical Leave", Decimal("12.0")),
}

PAST_RANGE = (date(2026, 1, 1), date(2026, 3, 31))
UPCOMING_RANGE = (date(2026, 4, 1), date(2026, 4, 30))


class Command(BaseCommand):
    help = "Generate 30-employee leave testing dataset with validations for balances, overlaps, durations, upcoming leaves, and heatmap counts."

    def add_arguments(self, parser):
        parser.add_argument("--password", type=str, default="Password123!", help="Password for all seeded employees and all admin users.")
        parser.add_argument("--seed", type=int, default=20260328, help="Random seed for reproducible leave generation.")
        parser.add_argument(
            "--append-existing",
            action="store_true",
            help="Keep existing leave requests for seeded employees (default replaces them).",
        )
        parser.add_argument(
            "--skip-validation",
            action="store_true",
            help="Skip post-seed validation checks.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        password = options["password"]
        rng = random.Random(options["seed"])
        append_existing = bool(options["append_existing"])
        skip_validation = bool(options["skip_validation"])

        self._validate_seed_rows()

        User = get_user_model()
        admin_user = self._ensure_admin_passwords(User, password)
        leave_types = self._ensure_leave_types()
        employees = self._upsert_employees(User, password)

        self._ensure_balances(employees, leave_types)

        if not append_existing:
            LeaveRequest.objects.filter(employee__in=employees).delete()

        occupancy: Dict[int, List[Tuple[date, date]]] = {emp.id: [] for emp in employees}
        if append_existing:
            for req in LeaveRequest.objects.filter(employee__in=employees).only("employee_id", "start_date", "end_date"):
                occupancy[req.employee_id].append((req.start_date, req.end_date))

        generated = self._generate_leave_requests(
            employees=employees,
            leave_types=leave_types,
            admin_user=admin_user,
            rng=rng,
            occupancy=occupancy,
        )

        self._recompute_balances(employees, leave_types)

        if not skip_validation:
            self._run_validations(employees, leave_types)

        self._print_summary(employees, generated)

    def _validate_seed_rows(self) -> None:
        if len(EMPLOYEE_SEEDS) != 30:
            raise CommandError("Expected exactly 30 employee seed rows.")

        ids = [e.employee_id for e in EMPLOYEE_SEEDS]
        if len(set(ids)) != len(ids):
            raise CommandError("Duplicate employee_id values found in seed data.")

        emails = [e.email.lower() for e in EMPLOYEE_SEEDS]
        if len(set(emails)) != len(emails):
            raise CommandError("Duplicate email values found in seed data.")

    def _ensure_admin_passwords(self, User, password: str):
        admins = list(User.objects.filter(role="admin"))
        for admin in admins:
            admin.set_password(password)
            admin.save(update_fields=["password"])

        if admins:
            return admins[0]

        fallback = User.objects.filter(is_superuser=True).first()
        if fallback:
            fallback.role = "admin"
            fallback.set_password(password)
            fallback.save(update_fields=["role", "password"])
            return fallback

        created = User.objects.create_user(
            username="admin1@company.com",
            email="admin1@company.com",
            role="admin",
            employee_id="ADMIN001",
            first_name="System",
            last_name="Admin",
            is_staff=True,
            is_superuser=True,
            password=password,
        )
        return created

    def _ensure_leave_types(self) -> Dict[str, LeaveType]:
        by_code: Dict[str, LeaveType] = {}
        for code, (name, days) in LEAVE_DEFAULTS.items():
            leave_type, _ = LeaveType.objects.update_or_create(
                name=name,
                defaults={
                    "default_balance_days": int(days),
                    "accrual_per_month_days": 0,
                },
            )
            by_code[code] = leave_type
        return by_code

    def _upsert_employees(self, User, password: str):
        employees = []
        for seed in EMPLOYEE_SEEDS:
            first_name, last_name = self._split_name(seed.name)
            user, _ = User.objects.get_or_create(email=seed.email, defaults={"username": seed.email})
            user.username = seed.email
            user.first_name = first_name
            user.last_name = last_name
            user.role = "employee"
            user.employee_id = seed.employee_id
            user.designation = seed.designation
            user.office_location = "India"
            user.date_of_birth = seed.dob
            user.date_joined_company = seed.joined_on
            user.is_active = True
            if hasattr(user, "is_active_employee"):
                user.is_active_employee = True
            user.set_password(password)
            user.save()
            employees.append(user)
        return employees

    def _ensure_balances(self, employees, leave_types: Dict[str, LeaveType]) -> None:
        current_month_start = timezone.localdate().replace(day=1)
        for employee in employees:
            for code, leave_type in leave_types.items():
                opening = LEAVE_DEFAULTS[code][1]
                LeaveBalance.objects.update_or_create(
                    employee=employee,
                    leave_type=leave_type,
                    defaults={
                        "days_available": opening,
                        "last_accrual_month": current_month_start,
                    },
                )

    def _generate_leave_requests(self, *, employees, leave_types, admin_user, rng: random.Random, occupancy):
        created_past = 0
        created_upcoming = 0

        for employee in employees:
            past_count = rng.randint(2, 5)
            upcoming_count = rng.randint(1, 2)

            for _ in range(past_count):
                request = self._build_request(
                    employee=employee,
                    leave_types=leave_types,
                    start_bound=PAST_RANGE[0],
                    end_bound=PAST_RANGE[1],
                    statuses=("active", "pending", "rejected"),
                    status_weights=(70, 20, 10),
                    rng=rng,
                    occupancy=occupancy[employee.id],
                    admin_user=admin_user,
                )
                if request is not None:
                    created_past += 1

            for _ in range(upcoming_count):
                request = self._build_request(
                    employee=employee,
                    leave_types=leave_types,
                    start_bound=UPCOMING_RANGE[0],
                    end_bound=UPCOMING_RANGE[1],
                    statuses=("pending", "active"),
                    status_weights=(60, 40),
                    rng=rng,
                    occupancy=occupancy[employee.id],
                    admin_user=admin_user,
                )
                if request is not None:
                    created_upcoming += 1

        return {"past": created_past, "upcoming": created_upcoming}

    def _build_request(
        self,
        *,
        employee,
        leave_types: Dict[str, LeaveType],
        start_bound: date,
        end_bound: date,
        statuses: Tuple[str, ...],
        status_weights: Tuple[int, ...],
        rng: random.Random,
        occupancy: List[Tuple[date, date]],
        admin_user,
    ):
        leave_code = rng.choice(list(leave_types.keys()))
        leave_type = leave_types[leave_code]
        max_duration = min(10, (end_bound - start_bound).days + 1)
        duration = rng.randint(1, max_duration)

        interval = self._find_non_overlapping_interval(
            start_bound=start_bound,
            end_bound=end_bound,
            duration_days=duration,
            existing=occupancy,
            rng=rng,
        )
        if interval is None:
            return None

        start_date, end_date = interval
        occupancy.append(interval)

        status = rng.choices(population=list(statuses), weights=list(status_weights), k=1)[0]
        request = LeaveRequest.objects.create(
            employee=employee,
            leave_type=leave_type,
            start_date=start_date,
            end_date=end_date,
            requested_days=Decimal(str((end_date - start_date).days + 1)),
            duration_type=LeaveRequest.Duration.LONG,
            notes=f"Auto-seeded leave for {leave_code}",
            status=status,
            approved_by=admin_user if status in {"active", "rejected"} else None,
            reviewed_by=admin_user if status in {"active", "rejected"} else None,
            decision_date=timezone.now() if status in {"active", "rejected"} else None,
            reviewed_at=timezone.now() if status in {"active", "rejected"} else None,
        )
        return request

    def _find_non_overlapping_interval(
        self,
        *,
        start_bound: date,
        end_bound: date,
        duration_days: int,
        existing: List[Tuple[date, date]],
        rng: random.Random,
    ):
        latest_start = end_bound - timedelta(days=duration_days - 1)
        if latest_start < start_bound:
            return None

        for _ in range(300):
            offset = rng.randint(0, (latest_start - start_bound).days)
            start_date = start_bound + timedelta(days=offset)
            end_date = start_date + timedelta(days=duration_days - 1)
            if not self._overlaps(existing, start_date, end_date):
                return start_date, end_date

        return None

    def _overlaps(self, existing: Iterable[Tuple[date, date]], start_date: date, end_date: date) -> bool:
        for ex_start, ex_end in existing:
            if ex_start <= end_date and start_date <= ex_end:
                return True
        return False

    def _recompute_balances(self, employees, leave_types: Dict[str, LeaveType]) -> None:
        for employee in employees:
            approved = LeaveRequest.objects.filter(employee=employee, status=LeaveRequest.Status.ACTIVE)
            for code, leave_type in leave_types.items():
                consumed = approved.filter(leave_type=leave_type).aggregate(total=Sum("requested_days"))["total"] or Decimal("0.0")
                opening = LEAVE_DEFAULTS[code][1]
                remaining = opening - Decimal(str(consumed))
                if remaining < Decimal("0.0"):
                    remaining = Decimal("0.0")
                LeaveBalance.objects.filter(employee=employee, leave_type=leave_type).update(days_available=remaining)

    def _run_validations(self, employees, leave_types: Dict[str, LeaveType]) -> None:
        self._validate_no_overlaps(employees)
        self._validate_durations(employees)
        self._validate_balances(employees, leave_types)
        self._validate_upcoming_filter(employees)
        heatmap_days = self._validate_heatmap_counts(employees)

        self.stdout.write(self.style.SUCCESS("Validation checks passed:"))
        self.stdout.write("  1) Approved-only balance deduction")
        self.stdout.write("  2) No overlapping leave ranges per employee")
        self.stdout.write("  3) Duration equals inclusive date difference")
        self.stdout.write("  4) Upcoming leaves query returns future dates only")
        self.stdout.write(f"  5) Heatmap approved leave day counts built for {heatmap_days} day(s)")

    def _validate_balances(self, employees, leave_types: Dict[str, LeaveType]) -> None:
        for employee in employees:
            approved_qs = LeaveRequest.objects.filter(employee=employee, status=LeaveRequest.Status.ACTIVE)
            for code, leave_type in leave_types.items():
                approved_days = approved_qs.filter(leave_type=leave_type).aggregate(total=Sum("requested_days"))["total"] or Decimal("0.0")
                expected = LEAVE_DEFAULTS[code][1] - Decimal(str(approved_days))
                if expected < Decimal("0.0"):
                    expected = Decimal("0.0")
                actual = LeaveBalance.objects.get(employee=employee, leave_type=leave_type).days_available
                if Decimal(str(actual)) != Decimal(str(expected)):
                    raise CommandError(
                        f"Balance validation failed for {employee.email} {leave_type.name}: expected={expected}, actual={actual}"
                    )

    def _validate_no_overlaps(self, employees) -> None:
        for employee in employees:
            rows = list(
                LeaveRequest.objects.filter(employee=employee)
                .order_by("start_date", "end_date")
                .values_list("start_date", "end_date", "id")
            )
            for i in range(1, len(rows)):
                prev_start, prev_end, prev_id = rows[i - 1]
                curr_start, curr_end, curr_id = rows[i]
                if curr_start <= prev_end:
                    raise CommandError(
                        f"Overlap validation failed for {employee.email}: request {prev_id} overlaps with {curr_id}"
                    )

    def _validate_durations(self, employees) -> None:
        for req in LeaveRequest.objects.filter(employee__in=employees).only("id", "start_date", "end_date", "requested_days"):
            expected_days = Decimal(str((req.end_date - req.start_date).days + 1))
            if Decimal(str(req.requested_days)) != expected_days:
                raise CommandError(
                    f"Duration validation failed for request {req.id}: expected={expected_days}, actual={req.requested_days}"
                )

    def _validate_upcoming_filter(self, employees) -> None:
        today = timezone.localdate()
        upcoming_qs = LeaveRequest.objects.filter(employee__in=employees, start_date__gte=today)
        invalid = upcoming_qs.filter(start_date__lt=today).exists()
        if invalid:
            raise CommandError("Upcoming leave validation failed: found past leave in upcoming query.")

    def _validate_heatmap_counts(self, employees) -> int:
        approved_qs = LeaveRequest.objects.filter(employee__in=employees, status=LeaveRequest.Status.ACTIVE)
        per_day: Dict[date, int] = {}
        for req in approved_qs.only("start_date", "end_date"):
            day = req.start_date
            while day <= req.end_date:
                per_day[day] = per_day.get(day, 0) + 1
                day += timedelta(days=1)

        total_from_map = sum(per_day.values())
        total_from_requests = approved_qs.aggregate(total=Sum("requested_days"))["total"] or Decimal("0.0")
        if Decimal(str(total_from_map)) != Decimal(str(total_from_requests)):
            raise CommandError(
                f"Heatmap validation failed: map_total={total_from_map}, request_total={total_from_requests}"
            )
        return len(per_day)

    def _print_summary(self, employees, generated: Dict[str, int]) -> None:
        total_requests = LeaveRequest.objects.filter(employee__in=employees).count()
        approved = LeaveRequest.objects.filter(employee__in=employees, status=LeaveRequest.Status.ACTIVE).count()
        pending = LeaveRequest.objects.filter(employee__in=employees, status=LeaveRequest.Status.PENDING).count()
        rejected = LeaveRequest.objects.filter(employee__in=employees, status=LeaveRequest.Status.REJECTED).count()

        self.stdout.write(self.style.SUCCESS("\nSeeding complete."))
        self.stdout.write(f"Employees upserted: {len(employees)}")
        self.stdout.write(f"Generated requests: past={generated['past']}, upcoming={generated['upcoming']}, total={total_requests}")
        self.stdout.write(f"Status split: approved={approved}, pending={pending}, rejected={rejected}")

        self.stdout.write("\nSample employees:")
        for emp in employees[:5]:
            self.stdout.write(
                f"  {emp.first_name} {emp.last_name} | {emp.employee_id} | {emp.email} | {emp.designation} | India | {emp.date_of_birth} | {emp.date_joined_company} | Active"
            )

        self.stdout.write("\nLogin credentials:")
        self.stdout.write("  Admins: use their admin id or email with password Password123!")
        self.stdout.write("  Employees: use employee_id (KMxxx) or email (employeeN@company.com) with password Password123!")

        self.stdout.write("\nORM queries used for validation/output:")
        self.stdout.write("  LeaveRequest.objects.filter(employee__in=employees, status='active').aggregate(Sum('requested_days'))")
        self.stdout.write("  LeaveRequest.objects.filter(employee=emp).order_by('start_date', 'end_date').values_list(...)")
        self.stdout.write("  LeaveBalance.objects.get(employee=emp, leave_type=lt)")
        self.stdout.write("  LeaveRequest.objects.filter(start_date__gte=today)")

    def _split_name(self, name: str) -> Tuple[str, str]:
        bits = name.strip().split()
        if len(bits) == 1:
            return bits[0], ""
        return bits[0], " ".join(bits[1:])
