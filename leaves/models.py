from datetime import date
from decimal import Decimal

from django.conf import settings
from django.db import models


class LeaveType(models.Model):
    name = models.CharField(max_length=50, unique=True)
    # Used to initialize an employee's balance in the demo/initialization flow.
    default_balance_days = models.PositiveIntegerField(default=0)
    # How many days to add each month (used for monthly accrual).
    accrual_per_month_days = models.PositiveIntegerField(default=0)

    def __str__(self) -> str:
        return self.name


class LeavePolicy(models.Model):
    leave_type = models.OneToOneField(LeaveType, on_delete=models.CASCADE, related_name="policy")
    max_days = models.DecimalField(max_digits=6, decimal_places=1, default=Decimal("0.0"))
    carry_forward = models.BooleanField(default=False)
    rules = models.TextField(blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"Policy: {self.leave_type.name}"


class Holiday(models.Model):
    class HolidayType(models.TextChoices):
        NATIONAL = "national", "National"
        OPTIONAL = "optional", "Optional"
        COMPANY = "company", "Company"

    name = models.CharField(max_length=120)
    date = models.DateField(db_index=True)
    type = models.CharField(max_length=20, choices=HolidayType.choices, default=HolidayType.OPTIONAL)
    description = models.TextField(blank=True, default="")
    is_optional = models.BooleanField(default=False)

    class Meta:
        ordering = ["date", "name"]
        constraints = [
            models.UniqueConstraint(fields=["name", "date"], name="unique_holiday_name_date"),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.date.isoformat()})"


class LeaveBalance(models.Model):
    # Stores remaining balance for each leave type per employee user.
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="leave_balances")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.CASCADE, related_name="balances")

    # Can be fractional to support Half Day requests (e.g., 0.5).
    days_available = models.DecimalField(max_digits=8, decimal_places=1, default=Decimal("0.0"))
    # First day of the last month we accrued for this balance row.
    last_accrual_month = models.DateField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["employee", "leave_type"], name="unique_employee_leave_type"),
        ]

    def __str__(self) -> str:
        return f"{self.employee.username} - {self.leave_type.name}: {self.days_available}"

    @property
    def total_days(self) -> Decimal:
        return Decimal(str(self.leave_type.default_balance_days))

    @property
    def used_days(self) -> Decimal:
        used = self.total_days - self.days_available
        return used if used > Decimal("0.0") else Decimal("0.0")

    @property
    def remaining_days(self) -> Decimal:
        return self.days_available


class LeaveRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACTIVE = "active", "Approved"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"
        REJECTED = "rejected", "Rejected"

    class Duration(models.TextChoices):
        FULL = "full", "Full Day"
        HALF = "half", "Half Day"
        LONG = "long", "Long Duration"

    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="leave_requests")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.CASCADE, related_name="leave_requests")

    start_date = models.DateField()
    end_date = models.DateField()
    requested_days = models.DecimalField(max_digits=6, decimal_places=1)
    duration_type = models.CharField(max_length=20, choices=Duration.choices, default=Duration.LONG)
    notes = models.TextField(blank=True, default="")

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    admin_comment = models.TextField(blank=True, default="")

    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="approved_leave_requests",
    )
    decision_date = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="leave_reviews",
    )

    def __str__(self) -> str:
        return f"{self.employee.username} {self.leave_type.name} ({self.status})"

    @property
    def from_date(self) -> date:
        return self.start_date

    @property
    def to_date(self) -> date:
        return self.end_date

    @property
    def total_days(self) -> Decimal:
        return self.requested_days

    @property
    def reason(self) -> str:
        return self.notes

    @property
    def applied_date(self):
        return self.created_at

    @property
    def reviewed_admin(self):
        # Backwards compatibility alias for callers that still read reviewed_by.
        return self.reviewed_by or self.approved_by

    @property
    def reviewed_date(self):
        # Backwards compatibility alias for callers that still read reviewed_at.
        return self.reviewed_at or self.decision_date

    @staticmethod
    def calculate_requested_days(*, duration_type: str, start_date: date, end_date: date) -> Decimal:
        """
        Returns requested days as a Decimal to support Half Day (0.5).
        """
        if end_date < start_date:
            raise ValueError("End date must be on or after start date.")

        duration_type = String(duration_type).lower()
        if duration_type == LeaveRequest.Duration.FULL:
            if end_date != start_date:
                raise ValueError("For Full Day, start date must equal end date.")
            return Decimal("1.0")
        if duration_type == LeaveRequest.Duration.HALF:
            if end_date != start_date:
                raise ValueError("For Half Day, start date must equal end date.")
            return Decimal("0.5")
        # Long duration covers inclusive range.
        days = (end_date - start_date).days + 1
        if days < 1:
            raise ValueError("Leave duration must be at least 1 day.")
        return Decimal(str(days))


def String(v: object) -> str:
    # Small helper to avoid importing typing/str repeatedly in this module.
    return "" if v is None else str(v)

