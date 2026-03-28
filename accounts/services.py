"""
Admin services for employee management operations.
Handles CRUD, validation, and business logic.
"""

from datetime import date
from typing import Optional, Dict, Any, List, Tuple
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q, Count, Sum, QuerySet
from django.utils import timezone

from leaves.models import LeaveBalance, LeaveRequest, LeaveType
from services.policy_service import LeavePolicyService

User = get_user_model()


class EmployeeNotFoundError(Exception):
    """Raised when employee is not found"""
    pass


class EmployeeManagementService:
    """Service for managing employee CRUD operations"""
    
    @staticmethod
    def validate_employee_id(employee_id: str, exclude_user_id: Optional[int] = None) -> Tuple[bool, Optional[str]]:
        """
        Validate employee ID is unique.
        Returns: (is_valid, error_message)
        """
        if not employee_id or not employee_id.strip():
            return False, "Employee ID is required"
        
        qs = User.objects.filter(employee_id=employee_id.strip())
        if exclude_user_id:
            qs = qs.exclude(id=exclude_user_id)
        
        if qs.exists():
            return False, f"Employee ID '{employee_id}' already exists"
        
        return True, None
    
    @staticmethod
    def validate_email(email: str, exclude_user_id: Optional[int] = None) -> Tuple[bool, Optional[str]]:
        """Validate email is unique and valid"""
        if not email or not email.strip():
            return False, "Email is required"
        
        qs = User.objects.filter(email=email.strip())
        if exclude_user_id:
            qs = qs.exclude(id=exclude_user_id)
        
        if qs.exists():
            return False, f"Email '{email}' already registered"
        
        return True, None
    
    @staticmethod
    def validate_password(password: str) -> Tuple[bool, Optional[str]]:
        """Validate password meets requirements"""
        if not password:
            return False, "Password is required"
        if len(password) < 8:
            return False, "Password must be at least 8 characters"
        return True, None
    
    @staticmethod
    def create_employee(
        email: str,
        password: str,
        first_name: str,
        last_name: str,
        employee_id: str,
        designation: str = "",
        office_location: str = "",
        date_of_birth: Optional[date] = None,
        date_joined_company: Optional[date] = None,
    ) -> User:
        """
        Create a new employee with all required fields.
        Automatically initializes leave balances.
        
        Raises: ValueError if validation fails
        """
        # Validate inputs
        is_valid, error = EmployeeManagementService.validate_email(email)
        if not is_valid:
            raise ValueError(error)
        
        is_valid, error = EmployeeManagementService.validate_employee_id(employee_id)
        if not is_valid:
            raise ValueError(error)
        
        is_valid, error = EmployeeManagementService.validate_password(password)
        if not is_valid:
            raise ValueError(error)
        
        with transaction.atomic():
            # Create user
            user = User.objects.create_user(
                username=email,
                email=email,
                password=password,
                first_name=first_name,
                last_name=last_name,
                role=User.Role.EMPLOYEE,
                employee_id=employee_id.strip(),
                designation=designation.strip(),
                office_location=office_location.strip(),
                date_of_birth=date_of_birth,
                date_joined_company=date_joined_company or date.today(),
                is_active=True,
                is_active_employee=True,
            )
            
            # Initialize leave balances
            EmployeeManagementService._initialize_leave_balances(user)
        
        return user
    
    @staticmethod
    def _initialize_leave_balances(user: User) -> None:
        """Initialize leave balances for new employee"""
        current_month_start = date.today().replace(day=1)

        LeavePolicyService.ensure_default_policies()
        leave_types = LeaveType.objects.all()
        for lt in leave_types:
            policy = LeavePolicyService.get_policy(lt)
            LeaveBalance.objects.get_or_create(
                employee=user,
                leave_type=lt,
                defaults={
                    'days_available': policy.max_days if policy.max_days else Decimal(str(lt.default_balance_days)),
                    'last_accrual_month': current_month_start,
                }
            )

        LeavePolicyService.assign_employee_default_policies(user)
    
    @staticmethod
    def update_employee(
        user_id: int,
        email: Optional[str] = None,
        first_name: Optional[str] = None,
        last_name: Optional[str] = None,
        designation: Optional[str] = None,
        office_location: Optional[str] = None,
        date_of_birth: Optional[date] = None,
        employee_id: Optional[str] = None,
        is_active: Optional[bool] = None,
    ) -> User:
        """
        Update employee details.
        Returns updated user.
        """
        try:
            user = User.objects.get(id=user_id, role=User.Role.EMPLOYEE)
        except User.DoesNotExist:
            raise EmployeeNotFoundError(f"Employee with ID {user_id} not found")
        
        # Validate unique fields if being changed
        if email and email != user.email:
            is_valid, error = EmployeeManagementService.validate_email(email, exclude_user_id=user_id)
            if not is_valid:
                raise ValueError(error)
            user.email = email
            user.username = email  # Keep username in sync with email
        
        if employee_id and employee_id != user.employee_id:
            is_valid, error = EmployeeManagementService.validate_employee_id(employee_id, exclude_user_id=user_id)
            if not is_valid:
                raise ValueError(error)
            user.employee_id = employee_id.strip()
        
        # Update other fields if provided
        if first_name is not None:
            user.first_name = first_name.strip()
        if last_name is not None:
            user.last_name = last_name.strip()
        if designation is not None:
            user.designation = designation.strip()
        if office_location is not None:
            user.office_location = office_location.strip()
        if date_of_birth is not None:
            user.date_of_birth = date_of_birth
        if is_active is not None:
            user.is_active = is_active
            user.is_active_employee = is_active
        
        user.save()
        return user
    
    @staticmethod
    def delete_employee(user_id: int, hard_delete: bool = False) -> bool:
        """
        Delete/deactivate employee.
        - hard_delete=False: Deactivate (soft delete)
        - hard_delete=True: Permanently delete from database
        
        Returns: True if successful
        """
        try:
            user = User.objects.get(id=user_id, role=User.Role.EMPLOYEE)
        except User.DoesNotExist:
            raise EmployeeNotFoundError(f"Employee with ID {user_id} not found")
        
        if hard_delete:
            user.delete()
        else:
            user.is_active = False
            user.is_active_employee = False
            user.save()
        
        return True
    
    @staticmethod
    def get_employee(user_id: int) -> User:
        """Get employee by ID"""
        try:
            return User.objects.get(id=user_id, role=User.Role.EMPLOYEE)
        except User.DoesNotExist:
            raise EmployeeNotFoundError(f"Employee with ID {user_id} not found")
    
    @staticmethod
    def list_employees(
        search_query: Optional[str] = None,
        designation: Optional[str] = None,
        office_location: Optional[str] = None,
        is_active: Optional[bool] = None,
        order_by: str = "username",
        limit: Optional[int] = None,
    ) -> List[User]:
        """
        List employees with optional filtering.
        
        Args:
            search_query: Search in username, email, first_name, last_name, employee_id
            designation: Filter by designation
            office_location: Filter by office
            is_active: Filter by active status
            order_by: Field to order by (default: username)
            limit: Limit results (None = no limit)
        
        Returns: QuerySet of employees
        """
        qs = User.objects.filter(role=User.Role.EMPLOYEE)
        
        if search_query:
            search_query = search_query.strip()
            qs = qs.filter(
                Q(username__icontains=search_query) |
                Q(email__icontains=search_query) |
                Q(first_name__icontains=search_query) |
                Q(last_name__icontains=search_query) |
                Q(employee_id__icontains=search_query)
            )
        
        if designation:
            qs = qs.filter(designation=designation)
        
        if office_location:
            qs = qs.filter(office_location=office_location)
        
        if is_active is not None:
            qs = qs.filter(is_active=is_active)
        
        qs = qs.order_by(order_by)
        
        if limit:
            qs = qs[:limit]
        
        return list(qs)
    
    @staticmethod
    def get_employee_stats(user_id: int) -> Dict[str, Any]:
        """
        Get comprehensive statistics for an employee.
        
        Returns:
            {
                'leave_balance': {...},
                'leave_requests': {...},
                'pending_requests': int,
                'approved_requests': int,
                'rejected_requests': int,
                'total_days_used': Decimal,
            }
        """
        try:
            employee = User.objects.get(id=user_id, role=User.Role.EMPLOYEE)
        except User.DoesNotExist:
            raise EmployeeNotFoundError(f"Employee with ID {user_id} not found")
        
        # Leave balance
        balances = LeaveBalance.objects.filter(employee=employee).select_related('leave_type')
        balance_data = [
            {
                'leave_type': b.leave_type.name,
                'days_available': str(b.days_available),
                'total_days': b.leave_type.default_balance_days,
            }
            for b in balances
        ]
        
        # Leave requests stats
        pending = LeaveRequest.objects.filter(
            employee=employee,
            status=LeaveRequest.Status.PENDING
        ).count()
        
        approved = LeaveRequest.objects.filter(
            employee=employee,
            status__in=[LeaveRequest.Status.ACTIVE, LeaveRequest.Status.COMPLETED, 'approved']
        ).count()
        
        rejected = LeaveRequest.objects.filter(
            employee=employee,
            status=LeaveRequest.Status.REJECTED
        ).count()
        
        total_used = LeaveRequest.objects.filter(
            employee=employee,
            status__in=[LeaveRequest.Status.ACTIVE, LeaveRequest.Status.COMPLETED, 'approved']
        ).aggregate(total=Sum('requested_days'))['total'] or Decimal('0.0')
        
        return {
            'leave_balance': balance_data,
            'pending_requests': pending,
            'approved_requests': approved,
            'rejected_requests': rejected,
            'total_days_used': str(total_used),
        }


class AdminDashboardService:
    """Service for admin dashboard statistics and reporting"""
    
    @staticmethod
    def get_dashboard_summary() -> Dict[str, Any]:
        """
        Get dashboard summary statistics.
        
        Returns:
            {
                'total_employees': int,
                'active_employees': int,
                'total_leave_requests': int,
                'pending_requests': int,
                'approved_requests': int,
                'rejected_requests': int,
                'requests_by_leave_type': [...],
                'requests_by_status': {...},
            }
        """
        total_employees = User.objects.filter(role=User.Role.EMPLOYEE).count()
        active_employees = User.objects.filter(role=User.Role.EMPLOYEE, is_active=True).count()
        
        total_requests = LeaveRequest.objects.count()
        pending = LeaveRequest.objects.filter(status=LeaveRequest.Status.PENDING).count()
        
        approved = LeaveRequest.objects.filter(
            status__in=[LeaveRequest.Status.ACTIVE, LeaveRequest.Status.COMPLETED, 'approved']
        ).count()
        
        rejected = LeaveRequest.objects.filter(status=LeaveRequest.Status.REJECTED).count()
        
        # By leave type
        by_type = LeaveRequest.objects.values('leave_type__name').annotate(
            count=Count('id')
        ).order_by('-count')
        
        by_type_data = [
            {'leave_type': item['leave_type__name'], 'count': item['count']}
            for item in by_type
        ]
        
        return {
            'total_employees': total_employees,
            'active_employees': active_employees,
            'total_leave_requests': total_requests,
            'pending_requests': pending,
            'approved_requests': approved,
            'rejected_requests': rejected,
            'requests_by_leave_type': by_type_data,
            'requests_by_status': {
                'pending': pending,
                'approved': approved,
                'rejected': rejected,
            }
        }
    
    @staticmethod
    def get_departments() -> List[str]:
        """Get list of all office locations (departments)"""
        locations = User.objects.filter(
            role=User.Role.EMPLOYEE,
            is_active=True
        ).values_list('office_location', flat=True).distinct().exclude(office_location='')
        return sorted(list(locations))
    
    @staticmethod
    def get_designations() -> List[str]:
        """Get list of all designations"""
        designations = User.objects.filter(
            role=User.Role.EMPLOYEE,
            is_active=True
        ).values_list('designation', flat=True).distinct().exclude(designation='')
        return sorted(list(designations))
    
    @staticmethod
    def get_employee_directory(
        department: Optional[str] = None,
        designation: Optional[str] = None,
        search: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Get employee directory with optional filters.
        
        Returns list of employee info:
            {
                'id': int,
                'employee_id': str,
                'name': str,
                'email': str,
                'designation': str,
                'office_location': str,
                'date_of_birth': str,
                'age': int,
                'join_date': str,
            }
        """
        qs = User.objects.filter(role=User.Role.EMPLOYEE, is_active=True)
        
        if department:
            qs = qs.filter(office_location=department)
        
        if designation:
            qs = qs.filter(designation=designation)
        
        if search:
            search = search.strip()
            qs = qs.filter(
                Q(first_name__icontains=search) |
                Q(last_name__icontains=search) |
                Q(email__icontains=search) |
                Q(employee_id__icontains=search)
            )
        
        qs = qs.order_by('username')
        
        employees = []
        for emp in qs:
            employees.append({
                'id': emp.id,
                'employee_id': emp.employee_id or '-',
                'name': f"{emp.first_name} {emp.last_name}".strip() or emp.username,
                'email': emp.email,
                'designation': emp.designation or '-',
                'office_location': emp.office_location or '-',
                'date_of_birth': emp.date_of_birth.isoformat() if emp.date_of_birth else None,
                'age': emp.get_age(),
                'join_date': emp.date_joined_company.isoformat() if emp.date_joined_company else None,
            })
        
        return employees
