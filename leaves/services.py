"""
Leave management services and business logic.
Handles validation, filtering, and complex operations.
"""

from datetime import date, timedelta
from decimal import Decimal
from math import floor
from typing import Optional, Dict, Any, List

from django.contrib.auth import get_user_model
from django.db.models import Q, Count, Sum, QuerySet
from django.utils import timezone

from .models import LeaveBalance, LeaveRequest, LeaveType

User = get_user_model()

# Legacy status for backward compatibility
LEGACY_STATUS_APPROVED = "approved"


class LeaveValidationService:
    """Service for validating leave requests"""
    
    @staticmethod
    def validate_date_range(start_date: date, end_date: date) -> tuple[bool, Optional[str]]:
        """Validate date range is valid"""
        if start_date > end_date:
            return False, "Start date must be before or equal to end date"
        
        if start_date < date.today():
            return False, "Cannot apply for leave in the past"
        
        return True, None
    
    @staticmethod
    def validate_sufficient_balance(
        employee: User,
        leave_type: LeaveType,
        requested_days: Decimal
    ) -> tuple[bool, Optional[str], Optional[Decimal]]:
        """
        Validate employee has sufficient leave balance.
        
        Returns: (is_valid, error_message, available_balance)
        """
        if leave_type.name == "Leave Without Pay":
            return True, None, Decimal("9999")
        
        try:
            balance = LeaveBalance.objects.get(employee=employee, leave_type=leave_type)
            available = balance.days_available
        except LeaveBalance.DoesNotExist:
            return False, f"Leave balance not initialized for {leave_type.name}", None
        
        if requested_days > available:
            return False, f"Insufficient balance. Available: {available}", available
        
        return True, None, available
    
    @staticmethod
    def check_overlapping_leaves(
        employee: User,
        start_date: date,
        end_date: date,
        exclude_request_id: Optional[int] = None
    ) -> tuple[bool, Optional[str]]:
        """Check if leave request overlaps with existing approved leaves"""
        qs = LeaveRequest.objects.filter(
            employee=employee,
            status__in=[LeaveRequest.Status.PENDING, LeaveRequest.Status.ACTIVE, LEGACY_STATUS_APPROVED],
            start_date__lte=end_date,
            end_date__gte=start_date,
        )
        
        if exclude_request_id:
            qs = qs.exclude(id=exclude_request_id)
        
        if qs.exists():
            conflicting = qs.first()
            return False, f"Overlapping leave found: {conflicting.leave_type.name} ({conflicting.start_date} to {conflicting.end_date})"
        
        return True, None

    @staticmethod
    def check_designation_capacity(
        employee: User,
        start_date: date,
        end_date: date,
        exclude_request_id: Optional[int] = None,
    ) -> tuple[bool, Optional[str]]:
        """
        Enforce rule: at most 50% of employees in the same designation
        can be on leave for overlapping dates.
        """
        designation = (getattr(employee, "designation", "") or "").strip()
        if not designation:
            return True, None

        total_in_designation = User.objects.filter(
            role=User.Role.EMPLOYEE,
            is_active=True,
            designation=designation,
        ).count()

        if total_in_designation <= 0:
            return True, None

        max_allowed = max(1, floor(total_in_designation * 0.5))

        on_leave_qs = LeaveRequest.objects.filter(
            employee__role=User.Role.EMPLOYEE,
            employee__is_active=True,
            employee__designation=designation,
            status__in=[LeaveRequest.Status.ACTIVE, LeaveRequest.Status.COMPLETED, LEGACY_STATUS_APPROVED],
            start_date__lte=end_date,
            end_date__gte=start_date,
        )

        if exclude_request_id:
            on_leave_qs = on_leave_qs.exclude(id=exclude_request_id)

        currently_on_leave = on_leave_qs.values("employee_id").distinct().count()

        if currently_on_leave + 1 > max_allowed:
            return (
                False,
                f"Designation capacity exceeded for {designation}. "
                f"Allowed on leave: {max_allowed}, currently overlapping: {currently_on_leave}.",
            )

        return True, None


class LeaveFilterService:
    """Service for filtering and searching leave requests"""
    
    @staticmethod
    def filter_requests(
        queryset: QuerySet = None,
        employee_id: Optional[int] = None,
        employee_name: Optional[str] = None,
        leave_type_id: Optional[int] = None,
        status: Optional[str] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        duration_type: Optional[str] = None,
        search_reason: Optional[str] = None,
        order_by: str = "-created_at",
    ) -> QuerySet:
        """
        Filter leave requests with multiple criteria.
        
        Args:
            queryset: Starting queryset (default: all LeaveRequest)
            employee_id: Filter by employee ID
            employee_name: Search in employee username/email/name
            leave_type_id: Filter by leave type
            status: Filter by request status
            start_date: Filter from date
            end_date: Filter to date
            duration_type: Filter by duration type (full, half, long)
            search_reason: Search in request notes/reason
            order_by: Order by field (default: -created_at)
        
        Returns: Filtered QuerySet
        """
        if queryset is None:
            queryset = LeaveRequest.objects.all()
        
        if employee_id:
            queryset = queryset.filter(employee_id=employee_id)
        
        if employee_name:
            queryset = queryset.filter(
                Q(employee__username__icontains=employee_name) |
                Q(employee__email__icontains=employee_name) |
                Q(employee__first_name__icontains=employee_name) |
                Q(employee__last_name__icontains=employee_name) |
                Q(employee__employee_id__icontains=employee_name)
            )
        
        if leave_type_id:
            queryset = queryset.filter(leave_type_id=leave_type_id)
        
        if status:
            if status == "approved":
                queryset = queryset.filter(status__in=[LeaveRequest.Status.ACTIVE, LeaveRequest.Status.COMPLETED, LEGACY_STATUS_APPROVED])
            elif status == LeaveRequest.Status.COMPLETED:
                queryset = queryset.filter(status__in=[LeaveRequest.Status.COMPLETED, LEGACY_STATUS_APPROVED])
            else:
                queryset = queryset.filter(status=status)
        
        if start_date:
            queryset = queryset.filter(start_date__gte=start_date)
        
        if end_date:
            queryset = queryset.filter(end_date__lte=end_date)
        
        if duration_type:
            queryset = queryset.filter(duration_type=duration_type)
        
        if search_reason:
            queryset = queryset.filter(notes__icontains=search_reason)
        
        queryset = queryset.order_by(order_by).select_related("employee", "leave_type")
        
        return queryset
    
    @staticmethod
    def get_pending_approvals(
        employee_name: Optional[str] = None,
        leave_type_id: Optional[int] = None,
        order_by: str = "-created_at"
    ) -> List[Dict[str, Any]]:
        """Get pending leave requests for admin approval"""
        qs = LeaveRequest.objects.filter(status=LeaveRequest.Status.PENDING)
        
        if employee_name:
            qs = qs.filter(
                Q(employee__username__icontains=employee_name) |
                Q(employee__email__icontains=employee_name) |
                Q(employee__first_name__icontains=employee_name) |
                Q(employee__last_name__icontains=employee_name)
            )
        
        if leave_type_id:
            qs = qs.filter(leave_type_id=leave_type_id)
        
        qs = qs.order_by(order_by).select_related("employee", "leave_type")
        
        requests = []
        for req in qs:
            requests.append({
                "id": req.id,
                "employee_id": req.employee_id,
                "employee_name": f"{req.employee.first_name} {req.employee.last_name}".strip() or req.employee.username,
                "employee_email": req.employee.email,
                "leave_type": req.leave_type.name,
                "start_date": req.start_date.isoformat(),
                "end_date": req.end_date.isoformat(),
                "duration": req.requested_days,
                "duration_type": req.duration_type,
                "reason": req.notes,
                "status": req.status,
                "applied_date": req.created_at.isoformat(),
            })
        
        return requests


class LeaveReportingService:
    """Service for leave reporting and analytics"""
    
    @staticmethod
    def get_leave_statistics(
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        employee_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Get leave statistics for reports.
        
        Returns:
            {
                'total_requests': int,
                'pending': int,
                'approved': int,
                'rejected': int,
                'total_days_approved': Decimal,
                'by_leave_type': [...],
                'top_employees': [...],
            }
        """
        qs = LeaveRequest.objects.all()
        
        if start_date:
            qs = qs.filter(start_date__gte=start_date)
        
        if end_date:
            qs = qs.filter(end_date__lte=end_date)
        
        if employee_id:
            qs = qs.filter(employee_id=employee_id)
        
        total = qs.count()
        pending = qs.filter(status=LeaveRequest.Status.PENDING).count()
        approved = qs.filter(status__in=[LeaveRequest.Status.ACTIVE, LeaveRequest.Status.COMPLETED, LEGACY_STATUS_APPROVED]).count()
        rejected = qs.filter(status=LeaveRequest.Status.REJECTED).count()
        
        total_days = qs.filter(
            status__in=[LeaveRequest.Status.ACTIVE, LeaveRequest.Status.COMPLETED, LEGACY_STATUS_APPROVED]
        ).aggregate(total=Sum('requested_days'))['total'] or Decimal('0.0')
        
        # By leave type
        by_type = qs.values('leave_type__name').annotate(count=Count('id')).order_by('-count')
        by_type_data = [
            {'leave_type': item['leave_type__name'], 'count': item['count']}
            for item in by_type
        ]
        
        # Top employees (by number of requests)
        top_emps = qs.values('employee_id', 'employee__username', 'employee__first_name', 'employee__last_name').annotate(
            count=Count('id')
        ).order_by('-count')[:10]
        
        top_employees = [
            {
                'employee_id': emp['employee_id'],
                'name': f"{emp['employee__first_name']} {emp['employee__last_name']}".strip() or emp['employee__username'],
                'requests': emp['count'],
            }
            for emp in top_emps
        ]
        
        return {
            'total_requests': total,
            'pending': pending,
            'approved': approved,
            'rejected': rejected,
            'total_days_approved': str(total_days),
            'by_leave_type': by_type_data,
            'top_employees': top_employees,
        }
    
    @staticmethod
    def get_employee_leave_summary(employee_id: int) -> Dict[str, Any]:
        """Get leave summary for a specific employee"""
        try:
            employee = User.objects.get(id=employee_id, role=User.Role.EMPLOYEE)
        except User.DoesNotExist:
            return {}
        
        balances = LeaveBalance.objects.filter(employee=employee).select_related('leave_type')
        balance_data = [
            {
                'leave_type': b.leave_type.name,
                'available': str(b.days_available),
                'total_allotted': b.leave_type.default_balance_days,
                'used': str(b.leave_type.default_balance_days - float(b.days_available)),
            }
            for b in balances
        ]
        
        requests = LeaveRequest.objects.filter(employee=employee)
        
        return {
            'employee_name': f"{employee.first_name} {employee.last_name}".strip() or employee.username,
            'employee_id': employee.employee_id,
            'total_requests': requests.count(),
            'pending': requests.filter(status=LeaveRequest.Status.PENDING).count(),
            'approved': requests.filter(status__in=[LeaveRequest.Status.ACTIVE, LeaveRequest.Status.COMPLETED, LEGACY_STATUS_APPROVED]).count(),
            'rejected': requests.filter(status=LeaveRequest.Status.REJECTED).count(),
            'balance': balance_data,
        }


class LeaveHistoryService:
    """Service for viewing employee leave history"""
    
    @staticmethod
    def get_employee_history(
        employee_id: int,
        status: Optional[str] = None,
        leave_type_id: Optional[int] = None,
        search_reason: Optional[str] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """
        Get leave history for employee.
        
        Returns list of leave requests with details
        """
        qs = LeaveRequest.objects.filter(employee_id=employee_id).select_related('leave_type', 'reviewed_by')
        
        if status:
            if status == LeaveRequest.Status.COMPLETED:
                qs = qs.filter(status__in=[LeaveRequest.Status.COMPLETED, LEGACY_STATUS_APPROVED])
            else:
                qs = qs.filter(status=status)
        
        if leave_type_id:
            qs = qs.filter(leave_type_id=leave_type_id)
        
        if search_reason:
            qs = qs.filter(notes__icontains=search_reason)
        
        qs = qs.order_by('-created_at')[:limit]
        
        history = []
        for req in qs:
            history.append({
                'id': req.id,
                'leave_type': req.leave_type.name,
                'start_date': req.start_date.isoformat(),
                'end_date': req.end_date.isoformat(),
                'duration': str(req.requested_days),
                'duration_type': req.duration_type,
                'reason': req.notes,
                'status': req.status,
                'applied_date': req.created_at.isoformat(),
                'reviewed_by': req.reviewed_by.username if req.reviewed_by else None,
                'reviewed_date': req.reviewed_at.isoformat() if req.reviewed_at else None,
                'admin_comment': req.admin_comment,
            })
        
        return history
