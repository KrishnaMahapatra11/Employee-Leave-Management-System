from django.contrib import admin

from .models import Holiday, LeaveBalance, LeaveRequest, LeaveType


@admin.register(LeaveType)
class LeaveTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "default_balance_days")
    search_fields = ("name",)


@admin.register(LeaveBalance)
class LeaveBalanceAdmin(admin.ModelAdmin):
    list_display = ("employee", "leave_type", "days_available", "updated_at")
    list_filter = ("leave_type",)
    search_fields = ("employee__username",)


@admin.register(LeaveRequest)
class LeaveRequestAdmin(admin.ModelAdmin):
    list_display = ("id", "employee", "leave_type", "start_date", "end_date", "requested_days", "status", "created_at", "reviewed_at")
    list_filter = ("status", "leave_type")
    search_fields = ("employee__username", "notes")


@admin.register(Holiday)
class HolidayAdmin(admin.ModelAdmin):
    list_display = ("name", "date", "type", "is_optional")
    list_filter = ("type", "is_optional", "date")
    search_fields = ("name", "description")
    ordering = ("date", "name")
