from django.contrib.auth.models import AbstractUser
from django.db import models
from django.conf import settings
from datetime import date


class CustomUser(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "admin", "Admin (HR)"
        EMPLOYEE = "employee", "Employee"

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.EMPLOYEE)
    
    # Employee-specific fields
    employee_id = models.CharField(max_length=50, unique=True, null=True, blank=True, help_text="Unique Employee ID")
    date_of_birth = models.DateField(null=True, blank=True)
    designation = models.CharField(max_length=100, blank=True, help_text="Job title/position")
    office_location = models.CharField(max_length=100, blank=True, help_text="Office location/department")
    
    # Metadata
    date_joined_company = models.DateField(null=True, blank=True)
    is_active_employee = models.BooleanField(default=True, help_text="Whether employee is currently active")
    
    class Meta:
        verbose_name = "Custom User"
        verbose_name_plural = "Custom Users"

    def __str__(self) -> str:
        return f"{self.username} ({self.get_role_display()})"
    
    def get_age(self) -> int | None:
        """Calculate employee age from DOB"""
        if not self.date_of_birth:
            return None
        today = date.today()
        return today.year - self.date_of_birth.year - ((today.month, today.day) < (self.date_of_birth.month, self.date_of_birth.day))
    
    def is_employee(self) -> bool:
        return self.role == self.Role.EMPLOYEE
    
    def is_admin(self) -> bool:
        return self.role == self.Role.ADMIN

    @property
    def name(self) -> str:
        full_name = f"{self.first_name} {self.last_name}".strip()
        return full_name or self.username

    @property
    def office(self) -> str:
        return self.office_location


class Notification(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    message = models.CharField(max_length=255)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.user.username}: {self.message[:40]}"

