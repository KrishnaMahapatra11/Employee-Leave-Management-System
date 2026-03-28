# Employee Leave Management System - Quick Reference Guide

## 🔍 Quick Code Lookup

### File Structure

```
accounts/
├── models.py         ← Extended CustomUser with employee fields
├── views.py          ← Authentication + 8 employee management endpoints
├── services.py       ← 2 service classes (Employee + Dashboard)
├── urls.py           ← URL routing for 8 API endpoints
└── migrations/
    └── 0003_employee_fields.py  ← New fields migration

leaves/
├── models.py         ← LeaveType, LeaveBalance, LeaveRequest, Notification
├── views.py          ← 20+ endpoints including 6 new ones
├── services.py       ← 4 service classes (Validation, Filter, Report, History)
└── urls.py           ← URL routing for 20+ endpoints
```

---

## 🚀 Commonly Used Code Snippets

### Import Service Classes

```python
# Employee Management
from accounts.services import (
    EmployeeManagementService,
    AdminDashboardService,
    EmployeeNotFoundError
)

# Leave Management
from leaves.services import (
    LeaveValidationService,
    LeaveFilterService,
    LeaveReportingService,
    LeaveHistoryService
)
```

### Employee Operations

```python
# Create employee with auto-balance initialization
emp = EmployeeManagementService.create_employee(
    email="emp@co.com",
    password="Pass123!",
    first_name="John",
    last_name="Doe",
    employee_id="EMP-001",
    designation="Engineer",
    office_location="NYC",
    date_of_birth=date(1995, 5, 15)
)

# Update employee
emp = EmployeeManagementService.update_employee(
    user_id=emp.id,
    designation="Senior Engineer"
)

# Get employee stats
stats = EmployeeManagementService.get_employee_stats(emp.id)
# Returns: {leave_balance, pending_requests, approved_requests, ...}

# Search employees
emps = EmployeeManagementService.list_employees(
    search_query="john",
    designation="Engineer",
    is_active=True
)

# Delete employee (soft delete by default)
EmployeeManagementService.delete_employee(emp.id, hard_delete=False)
```

### Dashboard Operations

```python
# Get dashboard summary
from accounts.services import AdminDashboardService

summary = AdminDashboardService.get_dashboard_summary()
# Returns: {total_employees, pending_requests, requests_by_type, ...}

# Get filter options
depts = AdminDashboardService.get_departments()
designations = AdminDashboardService.get_designations()

# Get employee directory
directory = AdminDashboardService.get_employee_directory(
    department="NYC",
    designation="Engineer",
    search="john"
)
```

### Leave Validation

```python
from leaves.services import LeaveValidationService
from datetime import date

# Validate dates
valid, error = LeaveValidationService.validate_date_range(
    start_date=date(2024, 2, 1),
    end_date=date(2024, 2, 5)
)

# Validate balance
valid, error, available = LeaveValidationService.validate_sufficient_balance(
    employee=user,
    leave_type=leave_type,
    requested_days=Decimal("5.0")
)

# Check overlaps
valid, error = LeaveValidationService.check_overlapping_leaves(
    employee=user,
    start_date=date(2024, 2, 1),
    end_date=date(2024, 2, 5)
)
```

### Leave Filtering

```python
from leaves.services import LeaveFilterService
from leaves.models import LeaveRequest

# Filter requests
qs = LeaveFilterService.filter_requests(
    queryset=LeaveRequest.objects.all(),
    employee_name="john",
    status="pending",
    start_date=date(2024, 1, 1),
    end_date=date(2024, 12, 31)
)

# Get pending approvals
pending = LeaveFilterService.get_pending_approvals(
    employee_name="john",
    leave_type_id=2
)
```

### Leave Reporting

```python
from leaves.services import LeaveReportingService
from datetime import date

# Get statistics
stats = LeaveReportingService.get_leave_statistics(
    start_date=date(2024, 1, 1),
    end_date=date(2024, 12, 31),
    employee_id=5
)
# Returns: {total_requests, pending, approved, rejected, by_type, top_employees}

# Get employee summary
summary = LeaveReportingService.get_employee_leave_summary(employee_id=5)
# Returns: {balance per type, pending/approved/rejected counts}
```

### Leave History

```python
from leaves.services import LeaveHistoryService

# Get leave history
history = LeaveHistoryService.get_employee_history(
    employee_id=5,
    status="completed",
    leave_type_id=2,
    search_reason="vacation",
    limit=50
)
```

---

## 📡 API Endpoint Quick Reference

### Authentication
```
LOGIN          POST   /accounts/login/
LOGIN ADMIN    POST   /accounts/login/admin/
LOGOUT         GET    /accounts/logout/
```

### Employee Management (Admin)
```
CREATE         POST   /accounts/api/employees/create/
LIST           GET    /accounts/api/employees/
GET            GET    /accounts/api/employees/{id}/
UPDATE         PUT    /accounts/api/employees/{id}/update/
DELETE         DELETE /accounts/api/employees/{id}/delete/
DIRECTORY      GET    /accounts/api/employees/directory/
```

### Admin Dashboard
```
SUMMARY        GET    /accounts/api/admin/dashboard/summary/
FILTERS        GET    /accounts/api/admin/filters/
```

### Leave Management
```
BALANCE        GET    /leaves/api/balances/
CREATE         POST   /leaves/api/requests/create/
LIST           GET    /leaves/api/requests/
VALIDATE       GET    /leaves/api/validate-leave/
```

### Leave Approval
```
PENDING        GET    /leaves/api/approvals/pending/
APPROVE        POST   /leaves/api/requests/{id}/review/
```

### Reports
```
FILTERED       GET    /leaves/api/leave-requests/filtered/
HISTORY        GET    /leaves/api/leave-history/
SUMMARY        GET    /leaves/api/employees/{id}/leave-summary/
STATS          GET    /leaves/api/reports/statistics/
```

---

## 🔐 User Authentication Check

```python
# In views.py handlers
def my_view(request):
    # Check if user is authenticated
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Login required"}, status=401)
    
    # Check if user is admin
    if request.user.role != "admin":
        return JsonResponse({"error": "Admin access required"}, status=403)
    
    # Check if user is employee
    if request.user.role != "employee":
        return JsonResponse({"error": "Employee access required"}, status=403)
```

### Using the @_require_admin Decorator

```python
from accounts.views import _require_admin

@login_required
@_require_admin
@require_http_methods(["GET"])
def admin_only_view(request):
    # Your code here
    pass
```

---

## 🗄️ Database Models (Schema)

### CustomUser
```python
id                  # Primary Key
email              # Unique, used for login
first_name         # Employee's first name
last_name          # Employee's last name
role               # 'admin' or 'employee'
employee_id        # Unique employee ID
date_of_birth      # DOB (nullable)
designation        # Job title
office_location    # Office/department
date_joined_company # Hire date
is_active          # Account active?
is_active_employee # Employee active?
```

### LeaveRequest
```python
id                  # Primary Key
employee_id         # FK to CustomUser
leave_type_id       # FK to LeaveType
start_date          # When leave starts
end_date            # When leave ends
requested_days      # Decimal (5.0 or 2.5)
duration_type       # 'full', 'half', 'long'
notes               # Reason
status              # pending/active/completed/rejected
admin_comment       # Approval/rejection comment
created_at          # When requested
reviewed_at         # When reviewed
reviewed_by_id      # Who reviewed (FK to CustomUser)
```

### LeaveBalance
```python
id                  # Primary Key
employee_id         # FK to CustomUser
leave_type_id       # FK to LeaveType
days_available      # Decimal (current balance)
last_accrual_month  # When last accrued
updated_at          # Last update time

# Uniqueness: (employee_id, leave_type_id)
```

---

## 🎯 Common Patterns

### Error Handling Pattern

```python
try:
    result = EmployeeManagementService.create_employee(...)
    return JsonResponse({"success": True, "data": result})
except ValueError as e:
    return JsonResponse({"error": str(e)}, status=400)
except EmployeeNotFoundError as e:
    return JsonResponse({"error": str(e)}, status=404)
except Exception as e:
    return JsonResponse({"error": str(e)}, status=500)
```

### Query Building Pattern

```python
from django.db.models import Q

qs = LeaveRequest.objects.all()

if employee_id:
    qs = qs.filter(employee_id=employee_id)

if status:
    qs = qs.filter(status=status)

if search_term:
    qs = qs.filter(
        Q(notes__icontains=search_term) |
        Q(employee__username__icontains=search_term)
    )

qs = qs.order_by('-created_at').select_related('employee', 'leave_type')
```

### Transaction-Safe Update Pattern

```python
from django.db import transaction

with transaction.atomic():
    balance = LeaveBalance.objects.select_for_update().get(
        employee=user,
        leave_type=leave_type
    )
    
    # Check again after lock
    if balance.days_available < requested_days:
        raise ValueError("Insufficient balance")
    
    # Update safely
    balance.days_available -= requested_days
    balance.save()
```

---

## 🧮 Business Logic Reference

### Leave Duration Calculation

```python
from leaves.models import LeaveRequest

# Auto-calculate requested days from dates
requested_days = LeaveRequest.calculate_requested_days(
    duration_type="long",           # or "full", "half"
    start_date=date(2024, 2, 1),
    end_date=date(2024, 2, 5)
)
# Returns: Decimal("5.0")

# Full day: start_date == end_date → 1.0
# Half day: start_date == end_date → 0.5
# Long: inclusive range → (end - start).days + 1
```

### Status Lifecycle

```python
# Statuses available
LeaveRequest.Status.PENDING      # Initial state
LeaveRequest.Status.ACTIVE       # Approved, currently on leave
LeaveRequest.Status.COMPLETED    # Leave has passed
LeaveRequest.Status.REJECTED     # Admin rejected
LeaveRequest.Status.CANCELLED    # Employee cancelled

# Transitions
# PENDING → ACTIVE (if approved and future)
# PENDING → COMPLETED (if approved and date passed)
# PENDING → REJECTED (if rejected)
```

### Accrual Logic

```python
from leaves.views import _apply_monthly_accrual

# Called from API endpoints
_apply_monthly_accrual(user)

# Logic:
# For each LeaveBalance:
#   months_since_accrual = current_month - last_accrual_month
#   if months > 0:
#       days_available += (accrual_per_month * months)
#       last_accrual_month = current_month
```

---

## 🔄 Data Flow Examples

### Leave Application Flow

```
Frontend Submit
    ↓
validate-leave API (GET)
    ├─ Check dates
    ├─ Check balance
    ├─ Check overlap
    └─ Return: {valid: true, available: "12.5"}
    ↓
Create Request API (POST)
    ├─ Create LeaveRequest
    ├─ Send notifications
    └─ Return: {id: 42, status: "pending"}
    ↓
User sees "Request submitted"
```

### Approval Flow

```
pending-approvals API (GET)
    ├─ Load PENDING requests
    └─ List for admin
    ↓
Admin views request details
    ↓
review API (POST action=approve)
    ├─ Lock request (select_for_update)
    ├─ Check balance again
    ├─ Deduct balance (ATOMIC)
    ├─ Update status
    ├─ Send notification
    └─ Return: {status: "active"}
    ↓
Employee receives notification
Balance updated in real-time
```

---

## 🛠️ Testing Quick Calls

### Using curl

```bash
# Create employee
curl -X POST http://localhost:8000/accounts/api/employees/create/ \
  -H "Content-Type: application/json" \
  -d '{"email":"emp@co.com","password":"Pass123!","first_name":"John","last_name":"Doe","employee_id":"EMP-001"}'

# Get balance
curl -X GET http://localhost:8000/leaves/api/balances/

# Validate leave
curl "http://localhost:8000/leaves/api/validate-leave/?leave_type_id=2&start_date=2024-02-01&end_date=2024-02-05&duration_type=long"

# Get pending approvals
curl -X GET http://localhost:8000/leaves/api/approvals/pending/

# Approve
curl -X POST http://localhost:8000/leaves/api/requests/42/review/ \
  -H "Content-Type: application/json" \
  -d '{"action":"approve","comment":"Approved"}'
```

---

## 📝 Import Statement Cheat Sheet

```python
# Models
from accounts.models import CustomUser, Notification
from leaves.models import LeaveType, LeaveBalance, LeaveRequest

# Services
from accounts.services import EmployeeManagementService, AdminDashboardService
from leaves.services import (
    LeaveValidationService,
    LeaveFilterService,
    LeaveReportingService,
    LeaveHistoryService
)

# Exceptions
from accounts.services import EmployeeNotFoundError

# Django utilities
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q, Count, Sum
from datetime import date
from decimal import Decimal
```

---

## 🎓 Learning Path

1. **Start Here:** `README_IMPLEMENTATION.md` - Overview
2. **Understand API:** `API_DOCUMENTATION.md` - All endpoints
3. **Deep Dive:** `IMPLEMENTATION_GUIDE.md` - Architecture & logic
4. **Code Reference:** This file - Quick lookup

---

## 🚨 Common Mistakes to Avoid

❌ **DON'T:**
- Manually edit LeaveRequest in Django admin
- Call approval without checking balance first
- Deduct balance on request creation (only on approval)
- Skip transaction-safe updates
- Forget to call `_apply_monthly_accrual()` in API endpoints

✅ **DO:**
- Use service layer methods
- Let system auto-deduct on approval
- Always validate before submit
- Use `select_for_update()` for balance updates
- Use the provided validation methods

---

## 📊 Performance Tips

1. **Use select_related() for ForeignKeys**
   ```python
   LeaveRequest.objects.select_related('employee', 'leave_type')
   ```

2. **Use prefetch_related() for reverse relations**
   ```python
   User.objects.prefetch_related('leave_requests')
   ```

3. **Add database indexes**
   ```python
   # On fields: employee_id, leave_type_id, status, created_at
   ```

4. **Cache leave types** (rarely change)
   ```python
   from django.core.cache import cache
   leave_types = cache.get_or_set('leave_types', LeaveType.objects.all())
   ```

---

**Ready to code? Pick any section and jump in! 🚀**
