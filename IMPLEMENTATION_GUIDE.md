# Employee Leave Management System - Implementation Guide

## Overview

This guide explains the structure, architecture, and business logic of the Employee Leave Management System implementation.

---

## SYSTEM ARCHITECTURE

### Architecture Diagram

```
┌─────────────────────────────────────────────────────────────┐
│                    Frontend (Web/Mobile)                    │
│                   HTML + JavaScript + API                   │
└──────────────────────────┬──────────────────────────────────┘
                           │ JSON API Calls
                           ▼
┌─────────────────────────────────────────────────────────────┐
│                    Django REST API Layer                     │
│  ┌────────────────────────────────────────────────────────┐ │
│  │ views.py - HTTP Request Handlers & Response Logic     │ │
│  └────────────────────────────────────────────────────────┘ │
└──────────────────────────┬──────────────────────────────────┘
                           │
┌──────────────────────────┴──────────────────────────────────┐
│              Business Logic & Services Layer                │
│  ┌────────────────────────────────────────────────────────┐ │
│  │ services.py - Core business logic, validations,      │ │
│  │             filtering, reporting                      │ │
│  └────────────────────────────────────────────────────────┘ │
│  ┌────────────────────────────────────────────────────────┐ │
│  │ accounts/services.py - Employee management logic      │ │
│  └────────────────────────────────────────────────────────┘ │
└──────────────────────────┬──────────────────────────────────┘
                           │
┌──────────────────────────┴──────────────────────────────────┐
│                  Data Models & ORM Layer                     │
│  ┌────────────────────────────────────────────────────────┐ │
│  │ models.py - Database Schema                           │ │
│  │  • CustomUser (with employee fields)                  │ │
│  │  • LeaveType, LeaveBalance, LeaveRequest              │ │
│  │  • Notification                                       │ │
│  └────────────────────────────────────────────────────────┘ │
└──────────────────────────┬──────────────────────────────────┘
                           │
┌──────────────────────────┴──────────────────────────────────┐
│                    Database (SQLite/MySQL)                  │
│                       Django ORM                            │
└─────────────────────────────────────────────────────────────┘
```

---

## DATABASE SCHEMA

### CustomUser (extends Django's AbstractUser)
```
id (PK)
├── username (unique, email)
├── email (unique)
├── password (hashed)
├── first_name
├── last_name
├── role [ENUM: admin, employee]
├── employee_id (unique, nullable)
├── date_of_birth (date)
├── designation
├── office_location
├── date_joined_company (date)
├── is_active
├── is_active_employee (boolean)
└── ... (Django AbstractUser fields)
```

### LeaveType
```
id (PK)
├── name (unique)
├── default_balance_days (int)
└── accrual_per_month_days (int)
```

### LeaveBalance
```
id (PK)
├── employee_id (FK → CustomUser)
├── leave_type_id (FK → LeaveType)
├── days_available (Decimal, allows 0.5)
├── last_accrual_month (date)
└── updated_at (timestamp)

Constraint: unique(employee_id, leave_type_id)
```

### LeaveRequest
```
id (PK)
├── employee_id (FK → CustomUser)
├── leave_type_id (FK → LeaveType)
├── start_date (date)
├── end_date (date)
├── requested_days (Decimal, allows 0.5)
├── duration_type [ENUM: full, half, long]
├── notes (text)
├── status [ENUM: pending, active, completed, cancelled, rejected]
├── admin_comment (text)
├── created_at (timestamp)
├── reviewed_at (timestamp, nullable)
├── reviewed_by_id (FK → CustomUser, nullable)
└── is_read (bool)
```

### Notification
```
id (PK)
├── user_id (FK → CustomUser)
├── message
├── is_read (boolean)
└── created_at (timestamp)
```

---

## KEY BUSINESS LOGIC

### 1. Leave Request Lifecycle

```
┌─────────────┐
│             │
│   PENDING   │ ◄─── Employee submits request
│             │      All balance checks pass
└────┬────────┘      No overlap with existing leaves
     │
     ├──── ADMIN APPROVES ────┐
     │                       │
     │                   (Deduct balance)
     │                       │
     ▼                       ▼
┌──────────────┐      ┌──────────────┐
│              │      │              │
│   ACTIVE     │      │   COMPLETED  │
│   (Future)   │      │   (Passed)   │
│              │      │              │
└─────────────┤      └──────────────┘
              │
              └─────► (When date passes,
                      auto-transition to COMPLETED)

     └──── ADMIN REJECTS ───► ┌─────────────┐
                               │             │
                               │  REJECTED   │
                               │             │
                               └─────────────┘
                               (Balance NOT deducted)
```

### 2. Balance Management

**Initialization:**
- When employee is created, all leave types are initialized
- Each balance set to `LeaveType.default_balance_days`
- `last_accrual_month` set to current month start

**Monthly Accrual:**
- Triggered on every API call via `_apply_monthly_accrual(user)`
- Compares `last_accrual_month` with current month
- Adds `LeaveType.accrual_per_month_days × number_of_months` to balance
- Updates `last_accrual_month`

**Deduction (On Approval):**
- Admin approves leave request
- System checks: `request.requested_days <= balance.days_available`
- Deducts: `balance.days_available -= request.requested_days`
- Saves updated balance (transaction-safe)

### 3. Validation Flow

```
Leave Application Submit
    ↓
┌─ Date Validation ──────────────────┐
│ • Start date ≤ End date            │
│ • Both dates in future             │
│ • Range is reasonable (< 1 year)   │
└─ If FAIL → 400 Bad Request ────────┘
    ↓ (PASS)
┌─ Overlap Check ────────────────────┐
│ • Check for PENDING/ACTIVE leaves  │
│ • Date range overlap check         │
│ • Exclude current request ID       │
└─ If FAIL → 400 Bad Request ────────┘
    ↓ (PASS)
┌─ Balance Check ────────────────────┐
│ • Run monthly accrual              │
│ • Load balance for leave type      │
│ • requested_days ≤ available days? │
│ • Exception: "Leave Without Pay"   │
└─ If FAIL → 400 Bad Request ────────┘
    ↓ (PASS)
┌─ Create Request ───────────────────┐
│ • Save to database                 │
│ • Create notifications             │
│ • Return response                  │
└────────────────────────────────────┘
```

### 4. Approval & Balance Deduction

```
Admin Reviews Pending Request
    ↓
┌─ Lock for Update ──────────────────┐
│ • Use select_for_update()          │
│ • Prevent race conditions          │
└────────────────────────────────────┘
    ↓
    ├─ APPROVE ─────────────────────────────┐
    │  ├─ Run accrual                       │
    │  ├─ Check balance still sufficient    │
    │  ├─ Deduct balance                    │
    │  ├─ Set status → ACTIVE or COMPLETED │
    │  └─ Notify employee (approved)        │
    │                                       │
    └─ REJECT ───────────────────────────────┐
       ├─ Set status → REJECTED             │
       ├─ DO NOT deduct balance             │
       └─ Notify employee (rejected)        │
```

---

## SERVICE LAYER EXPLANATION

### EmployeeManagementService (accounts/services.py)

**Purpose:** Encapsulates all employee CRUD and management logic

**Key Methods:**

| Method | Purpose | Returns |
|--------|---------|---------|
| `validate_employee_id()` | Check if ID is unique | (bool, str) |
| `validate_email()` | Check if email is unique | (bool, str) |
| `validate_password()` | Check password requirements | (bool, str) |
| `create_employee()` | Create new employee with auto-balance init | User |
| `update_employee()` | Update employee details | User |
| `delete_employee()` | Soft/hard delete employee | bool |
| `get_employee()` | Get employee by ID | User |
| `list_employees()` | List with filters & search | List[User] |
| `get_employee_stats()` | Get full stats for employee | Dict |

**Example Usage:**
```python
from accounts.services import EmployeeManagementService

# Create employee
emp = EmployeeManagementService.create_employee(
    email="john@company.com",
    password="SecurePass@123",
    first_name="John",
    last_name="Doe",
    employee_id="EMP-001",
    designation="Engineer",
    office_location="NYC"
)

# Update employee
emp = EmployeeManagementService.update_employee(
    user_id=emp.id,
    designation="Senior Engineer"
)

# Get stats
stats = EmployeeManagementService.get_employee_stats(emp.id)
# returns: {
#   'leave_balance': [...],
#   'pending_requests': int,
#   'approved_requests': int,
#   ...
# }
```

---

### AdminDashboardService (accounts/services.py)

**Purpose:** Admin dashboard statistics and reporting

**Key Methods:**

| Method | Purpose | Returns |
|--------|---------|---------|
| `get_dashboard_summary()` | Total stats | Dict with counts |
| `get_departments()` | List all office locations | List[str] |
| `get_designations()` | List all job titles | List[str] |
| `get_employee_directory()` | Directory with filters | List[Dict] |

---

### LeaveValidationService (leaves/services.py)

**Purpose:** Validation logic for leave operations

**Key Methods:**

| Method | Purpose | Returns |
|--------|---------|---------|
| `validate_date_range()` | Check dates are valid | (bool, str) |
| `validate_sufficient_balance()` | Check balance available | (bool, str, Decimal) |
| `check_overlapping_leaves()` | Check for conflicts | (bool, str) |

---

### LeaveFilterService (leaves/services.py)

**Purpose:** Filtering and searching leave requests

**Key Methods:**

| Method | Purpose | Returns |
|--------|---------|---------|
| `filter_requests()` | Multi-criteria filtering | QuerySet |
| `get_pending_approvals()` | Get pending with filters | List[Dict] |

---

### LeaveReportingService (leaves/services.py)

**Purpose:** Reporting, analytics, and summaries

**Key Methods:**

| Method | Purpose | Returns |
|--------|---------|---------|
| `get_leave_statistics()` | Stats by type, employee, etc. | Dict |
| `get_employee_leave_summary()` | Individual employee summary | Dict |

---

### LeaveHistoryService (leaves/services.py)

**Purpose:** Employee leave history with filtering

**Key Methods:**

| Method | Purpose | Returns |
|--------|---------|---------|
| `get_employee_history()` | Leave history with filters | List[Dict] |

---

## ENDPOINTS MAPPING

### Authentication (accounts/views.py)
```
POST   /accounts/                  → login_view
POST   /accounts/login/            → login_view
POST   /accounts/login/admin/      → login_admin_view
POST   /accounts/login/employee/   → login_employee_view
GET    /accounts/logout/           → logout_view
```

### Employee Management (accounts/views.py & accounts/urls.py)
```
POST   /accounts/api/employees/create/              → api_employee_create
GET    /accounts/api/employees/                     → api_employee_list
GET    /accounts/api/employees/{id}/                → api_employee_detail
PUT    /accounts/api/employees/{id}/update/         → api_employee_update
DELETE /accounts/api/employees/{id}/delete/         → api_employee_delete
GET    /accounts/api/employees/directory/           → api_employee_directory
GET    /accounts/api/admin/dashboard/summary/       → api_dashboard_summary
GET    /accounts/api/admin/filters/                 → api_admin_filters
```

### Leave Management (leaves/views.py & leaves/urls.py)
```
GET    /leaves/api/bootstrap/                       → api_bootstrap
GET    /leaves/api/balances/                        → api_balances
GET    /leaves/api/requests/                        → api_requests
POST   /leaves/api/requests/create/                 → api_create_request
POST   /leaves/api/requests/{id}/review/            → api_review_request
DELETE /leaves/api/requests/delete/                 → api_delete_request
GET    /leaves/api/calendar/                        → api_calendar
GET    /leaves/api/leave-requests/filtered/         → api_leave_requests_filtered
GET    /leaves/api/approvals/pending/               → api_pending_approvals
GET    /leaves/api/validate-leave/                  → api_validate_leave_request
GET    /leaves/api/leave-history/                   → api_leave_history
GET    /leaves/api/employees/{id}/leave-summary/    → api_employee_leave_summary
GET    /leaves/api/reports/statistics/              → api_leave_statistics
```

---

## MIGRATION PATH

### Step 1: Prepare Database
```bash
python manage.py makemigrations
python manage.py migrate
```

**New migration 0003_employee_fields.py adds:**
- employee_id
- date_of_birth
- designation
- office_location
- date_joined_company
- is_active_employee

### Step 2: Initialize Existing Employees (if any)
```python
# Management command: python manage.py shell

from accounts.models import CustomUser
from accounts.services import EmployeeManagementService

# For existing employees, initialize leave balances if not done
for emp in CustomUser.objects.filter(role='employee'):
    EmployeeManagementService._initialize_leave_balances(emp)
```

---

## SECURITY CONSIDERATIONS

1. **Authentication:** Email-based with Django's auth system
2. **Authorization:** Role-based (admin vs employee) checks on every endpoint
3. **Data Validation:** Input validation in service layer + models
4. **SQL Injection:** Django ORM prevents via parameterized queries
5. **Race Conditions:** `select_for_update()` used in approval flow
6. **CSRF:** `@ensure_csrf_cookie` on sensitive endpoints
7. **Password:** Django's password hashing

---

## TESTING STRATEGY

### Unit Tests (to add)
```python
# accounts/tests.py
- Test EmployeeManagementService validations
- Test user creation with invalid data
- Test employee stats calculation

# leaves/tests.py
- Test LeaveValidationService
- Test balance deduction logic
- Test filtering services
```

### Integration Tests
```python
# Test complete leave workflow
# Test admin approval + balance update
# Test overflow prevention
```

### API Tests
```python
# Test all endpoints with various roles
# Test permission checks
# Test edge cases (insufficient balance, etc.)
```

---

## PERFORMANCE OPTIMIZATION TIPS

1. **Caching:**
   - Cache leave types (rarely change)
   - Cache dashboard summary (5-min TTL)

2. **Database Queries:**
   - Use `select_related()` for ForeignKeys
   - Use `prefetch_related()` for reverse relations
   - Index on: employee_id, leave_type_id, status, created_at

3. **Pagination:**
   - Implement for large result sets
   - Default limit: 100 records

4. **Bulk Operations:**
   - Use `bulk_create()` for initializing balances

---

## DEPLOYMENT CHECKLIST

- [ ] Run migrations
- [ ] Set DEBUG=False in production
- [ ] Configure ALLOWED_HOSTS
- [ ] Use secure SECRET_KEY
- [ ] Enable SSL/HTTPS
- [ ] Configure email backend (for notifications)
- [ ] Set up database backups
- [ ] Configure static files serving
- [ ] Test all endpoints with production data
- [ ] Set up monitoring/logging

---

## COMMON TASKS & HOW-TO

### Create New Employee via Code
```python
from accounts.services import EmployeeManagementService

emp = EmployeeManagementService.create_employee(
    email="emp@company.com",
    password="SecurePass@123",
    first_name="John",
    last_name="Doe",
    employee_id="EMP-2024-001",
    designation="Engineer",
    office_location="New York"
)
```

### Get Employee Stats
```python
from accounts.services import EmployeeManagementService

stats = EmployeeManagementService.get_employee_stats(employee_id=5)
print(stats['leave_balance'])
print(stats['pending_requests'])
```

### Filter Leave Requests
```python
from leaves.services import LeaveFilterService
from leaves.models import LeaveRequest
from datetime import date

qs = LeaveRequest.objects.filter(employee_id=5)
filtered = LeaveFilterService.filter_requests(
    queryset=qs,
    status='pending',
    start_date=date(2024, 1, 1),
    end_date=date(2024, 12, 31)
)
```

### Get Pending Approvals for Admin
```python
from leaves.services import LeaveFilterService

pending = LeaveFilterService.get_pending_approvals(
    employee_name='john',
    leave_type_id=2
)
```

### Generate Reports
```python
from leaves.services import LeaveReportingService
from datetime import date

stats = LeaveReportingService.get_leave_statistics(
    start_date=date(2024, 1, 1),
    end_date=date(2024, 12, 31)
)
print(f"Total requests: {stats['total_requests']}")
print(f"Pending: {stats['pending']}")
```

---

## TROUBLESHOOTING

### Issue: "Insufficient balance" on approval but balance looked enough
**Cause:** Another request was approved in the meantime (race condition old code)
**Solution:** Using `select_for_update()` now prevents this

### Issue: Notification not sent
**Cause:** EMAIL_BACKEND configured for console only in dev
**Solution:** Configure proper email backend in production

### Issue: Monthly accrual not happening
**Cause:** Accrual only runs when user makes API call
**Solution:** Can configure celery task for automatic accrual (future enhancement)

---

## FUTURE ENHANCEMENTS

1. **Async Tasks:** Use Celery for monthly accrual
2. **Approval Workflows:** Multi-level approval chains
3. **Delegation:** Employees can delegate approvals
4. **Carryover:** Support leave carryover between years
5. **Team Calendar:** Visual calendar overlay
6. **Analytics:** Advanced charts and predictive analytics
7. **Mobile App:** Native iOS/Android apps
8. **Integration:** Sync with HR systems, payroll
9. **Audit Trail:** Log all changes for compliance
10. **Multi-Language:** i18n support

