# Employee Leave Management System - Complete API Documentation

This document provides comprehensive API reference for the Employee Leave Management System.

---

## TABLE OF CONTENTS

1. [Authentication Endpoints](#authentication-endpoints)
2. [Employee Management (Admin)](#employee-management-admin)
3. [Leave Management](#leave-management)
4. [Leave Approval Workflow](#leave-approval-workflow)
5. [Reports & Analytics](#reports--analytics)
6. [Notifications](#notifications)
7. [Data Models](#data-models)
8. [Error Handling](#error-handling)

---

## AUTHENTICATION ENDPOINTS

### Login - Employee
```
POST /accounts/login/
Content-Type: application/x-www-form-urlencoded

email=employee@company.com
password=SecurePass123
```

**Response:**
```json
{
  "redirect_url": "/employee/dashboard/"
}
```

### Login - Admin
```
POST /accounts/login/admin/
Content-Type: application/x-www-form-urlencoded

email=admin@company.com
password=AdminPass123
```

**Response:**
```json
{
  "redirect_url": "/admin/dashboard/"
}
```

### Logout
```
GET /accounts/logout/
```

---

## EMPLOYEE MANAGEMENT (ADMIN)

### 1. Create Employee
```
POST /accounts/api/employees/create/
Content-Type: application/json
Authorization: Bearer <token> (or Use session)

{
  "email": "john.doe@company.com",
  "password": "SecurePass@123",
  "first_name": "John",
  "last_name": "Doe",
  "employee_id": "EMP-2024-001",
  "designation": "Software Engineer",
  "office_location": "New York",
  "date_of_birth": "1995-05-15"
}
```

**Response (201 Created):**
```json
{
  "success": true,
  "employee": {
    "id": 5,
    "employee_id": "EMP-2024-001",
    "name": "John Doe",
    "email": "john.doe@company.com",
    "designation": "Software Engineer",
    "office_location": "New York"
  }
}
```

**Errors:**
- `400` - Validation error (email exists, weak password, etc.)
- `403` - Not admin

---

### 2. List Employees
```
GET /accounts/api/employees/?search=john&designation=Manager&office=NYC&is_active=true

Query Parameters:
- search: Search in name, email, employee_id
- designation: Filter by designation
- office: Filter by office location
- is_active: Filter by active status (true/false)
```

**Response:**
```json
{
  "count": 1,
  "employees": [
    {
      "id": 5,
      "employee_id": "EMP-2024-001",
      "name": "John Doe",
      "email": "john.doe@company.com",
      "designation": "Software Engineer",
      "office_location": "New York",
      "date_of_birth": "1995-05-15",
      "age": 28,
      "join_date": "2024-01-15",
      "is_active": true
    }
  ]
}
```

---

### 3. Get Employee Details
```
GET /accounts/api/employees/{id}/
```

**Response:**
```json
{
  "employee": {
    "id": 5,
    "employee_id": "EMP-2024-001",
    "name": "John Doe",
    "email": "john.doe@company.com",
    "designation": "Software Engineer",
    "office_location": "New York",
    "date_of_birth": "1995-05-15",
    "age": 28,
    "join_date": "2024-01-15",
    "is_active": true
  },
  "stats": {
    "leave_balance": [
      {
        "leave_type": "Earned Leave",
        "days_available": "12.5",
        "total_days": 15
      },
      {
        "leave_type": "Casual Leave",
        "days_available": "3.0",
        "total_days": 5
      }
    ],
    "pending_requests": 1,
    "approved_requests": 2,
    "rejected_requests": 0,
    "total_days_used": "2.0"
  }
}
```

---

### 4. Update Employee
```
PUT /accounts/api/employees/{id}/update/
Content-Type: application/json

{
  "email": "newemail@company.com",
  "first_name": "Jane",
  "last_name": "Smith",
  "designation": "Senior Engineer",
  "office_location": "San Francisco",
  "is_active": true
}
```

**Response:**
```json
{
  "success": true,
  "employee": {
    "id": 5,
    "employee_id": "EMP-2024-001",
    "name": "Jane Smith",
    "email": "newemail@company.com"
  }
}
```

---

### 5. Delete Employee
```
DELETE /accounts/api/employees/{id}/delete/?hard_delete=false

Query Parameters:
- hard_delete: true (permanent delete) or false (deactivate)
```

**Response:**
```json
{
  "success": true,
  "message": "Employee deleted successfully"
}
```

---

### 6. Employee Directory
```
GET /accounts/api/employees/directory/?department=NYC&designation=Manager&search=john

Query Parameters:
- department: Filter by office location
- designation: Filter by designation
- search: Search in name or email
```

**Response:**
```json
{
  "count": 1,
  "employees": [
    {
      "id": 5,
      "employee_id": "EMP-2024-001",
      "name": "John Doe",
      "email": "john.doe@company.com",
      "designation": "Software Engineer",
      "office_location": "New York",
      "date_of_birth": "1995-05-15",
      "age": 28,
      "join_date": "2024-01-15"
    }
  ]
}
```

---

## LEAVE MANAGEMENT

### 1. Get Leave Balance (Employee)
```
GET /leaves/api/balances/
```

**Response:**
```json
{
  "balances": [
    {
      "leave_type_id": 2,
      "leave_type_name": "Earned Leave",
      "days_available": "12.5"
    },
    {
      "leave_type_id": 3,
      "leave_type_name": "Casual Leave",
      "days_available": "3.0"
    },
    {
      "leave_type_id": 1,
      "leave_type_name": "Sick Leave",
      "days_available": "9.5"
    }
  ]
}
```

---

### 2. Apply for Leave
```
POST /leaves/api/requests/create/
Content-Type: application/json

{
  "leave_type_id": 2,
  "start_date": "2024-02-01",
  "end_date": "2024-02-05",
  "duration_type": "long",
  "notes": "Vacation to Europe"
}
```

**Response (201 Created):**
```json
{
  "request": {
    "id": 42,
    "status": "pending"
  }
}
```

**Errors:**
- `400` - Invalid leave type, overlapping request, insufficient balance
- `403` - Only employees can create requests

---

### 3. Validate Leave Request Before Submission
```
GET /leaves/api/validate-leave/?leave_type_id=1&start_date=2024-02-01&end_date=2024-02-05&duration_type=long

Query Parameters:
- leave_type_id: (required)
- start_date: ISO format YYYY-MM-DD (required)
- end_date: ISO format YYYY-MM-DD (required)
- duration_type: "full", "half", or "long" (required)
```

**Response:**
```json
{
  "valid": true,
  "messages": {
    "date": null,
    "balance": null,
    "overlap": null
  },
  "available_balance": "12.5",
  "requested_days": "5.0"
}
```

**Invalid Response:**
```json
{
  "valid": false,
  "messages": {
    "date": null,
    "balance": "Insufficient balance. Available: 3.0",
    "overlap": null
  },
  "available_balance": "3.0",
  "requested_days": "5.0"
}
```

---

### 4. Get Leave Requests
```
GET /leaves/api/requests/

Response (for employees): own requests
Response (for admins): all requests
```

**Response:**
```json
{
  "requests": [
    {
      "id": 42,
      "employee_id": 5,
      "employee_username": "johndoe",
      "leave_type_id": 2,
      "leave_type_name": "Earned Leave",
      "start_date": "2024-02-01",
      "end_date": "2024-02-05",
      "requested_days": "5.0",
      "duration_type": "long",
      "notes": "Vacation to Europe",
      "reason": "Vacation to Europe",
      "status": "pending",
      "admin_comment": "",
      "reviewed_at": null
    }
  ]
}
```

---

### 5. Advanced Leave Request Filtering
```
GET /leaves/api/leave-requests/filtered/?status=pending&employee_name=john&start_date=2024-01-01&end_date=2024-12-31

Query Parameters:
- employee_id: Filter by employee ID
- employee_name: Search employee name
- leave_type_id: Filter by leave type
- status: "pending", "active", "completed", "rejected"
- start_date: ISO format (YYYY-MM-DD)
- end_date: ISO format (YYYY-MM-DD)
- duration_type: "full", "half", "long"
- search_reason: Search in notes
- order_by: Field to sort by (default: -created_at)
```

**Response:**
```json
{
  "count": 5,
  "requests": [
    {
      "id": 42,
      "employee_id": 5,
      "employee_name": "John Doe",
      "leave_type": "Earned Leave",
      "start_date": "2024-02-01",
      "end_date": "2024-02-05",
      "duration": "5.0",
      "duration_type": "long",
      "reason": "Vacation",
      "status": "pending",
      "applied_date": "2024-01-20T10:30:00",
      "reviewed_date": null
    }
  ]
}
```

---

### 6. Get Leave History
```
GET /leaves/api/leave-history/?status=completed&leave_type_id=2

Query Parameters:
- status: Filter by status
- leave_type_id: Filter by leave type
- search_reason: Search in notes
- limit: Max results (default: 100)
- employee_id: (admin only) Get other employee's history
```

**Response:**
```json
{
  "count": 2,
  "history": [
    {
      "id": 40,
      "leave_type": "Earned Leave",
      "start_date": "2024-01-15",
      "end_date": "2024-01-17",
      "duration": "3.0",
      "duration_type": "long",
      "reason": "Personal",
      "status": "completed",
      "applied_date": "2024-01-10T14:20:00",
      "reviewed_by": "admin_user",
      "reviewed_date": "2024-01-10T15:00:00",
      "admin_comment": "Approved"
    }
  ]
}
```

---

## LEAVE APPROVAL WORKFLOW

### 1. Get Pending Approvals (Admin)
```
GET /leaves/api/approvals/pending/?employee_name=john&leave_type_id=2

Query Parameters:
- employee_name: Search employee name
- leave_type_id: Filter by leave type
- order_by: Sort field (default: -created_at)
```

**Response:**
```json
{
  "count": 3,
  "pending_requests": [
    {
      "id": 42,
      "employee_id": 5,
      "employee_name": "John Doe",
      "employee_email": "john@company.com",
      "leave_type": "Earned Leave",
      "start_date": "2024-02-01",
      "end_date": "2024-02-05",
      "duration": "5.0",
      "duration_type": "long",
      "reason": "Vacation",
      "status": "pending",
      "applied_date": "2024-01-20T10:30:00"
    }
  ]
}
```

---

### 2. Approve/Reject Leave
```
POST /leaves/api/requests/{request_id}/review/
Content-Type: application/json

{
  "action": "approve",
  "comment": "Approved - enjoy your holiday"
}
```

**Parameters:**
- `action`: "approve" or "reject"
- `comment`: Optional admin comment

**Response:**
```json
{
  "request": {
    "id": 42,
    "status": "active",
    "admin_comment": "Approved - enjoy your holiday"
  }
}
```

**Balance Deduction Logic:**
- Approval triggers automatic balance deduction
- Only happens once per request
- If balance insufficient after approval → error 400
- Status transitions: pending → active (if future) or completed (if past)

---

## REPORTS & ANALYTICS

### 1. Leave Statistics
```
GET /leaves/api/reports/statistics/?start_date=2024-01-01&end_date=2024-12-31&employee_id=5

Query Parameters:
- start_date: ISO format (YYYY-MM-DD)
- end_date: ISO format (YYYY-MM-DD)
- employee_id: (admin only) Specific employee
```

**Response:**
```json
{
  "total_requests": 12,
  "pending": 2,
  "approved": 8,
  "rejected": 2,
  "total_days_approved": "18.5",
  "by_leave_type": [
    {
      "leave_type": "Earned Leave",
      "count": 7
    },
    {
      "leave_type": "Casual Leave",
      "count": 3
    },
    {
      "leave_type": "Sick Leave",
      "count": 2
    }
  ],
  "top_employees": [
    {
      "employee_id": 5,
      "name": "John Doe",
      "requests": 5
    },
    {
      "employee_id": 6,
      "name": "Jane Smith",
      "requests": 4
    }
  ]
}
```

---

### 2. Employee Leave Summary
```
GET /leaves/api/employees/{employee_id}/leave-summary/

Access Control:
- Employees: Can view only their own summary
- Admins: Can view any employee's summary
```

**Response:**
```json
{
  "employee_name": "John Doe",
  "employee_id": "EMP-2024-001",
  "total_requests": 8,
  "pending": 1,
  "approved": 6,
  "rejected": 1,
  "balance": [
    {
      "leave_type": "Earned Leave",
      "available": "10.5",
      "total_allotted": 15,
      "used": "4.5"
    },
    {
      "leave_type": "Casual Leave",
      "available": "2.0",
      "total_allotted": 5,
      "used": "3.0"
    },
    {
      "leave_type": "Sick Leave",
      "available": "8.5",
      "total_allotted": 10,
      "used": "1.5"
    }
  ]
}
```

---

### 3. Export Reports to CSV
```
GET /leaves/api/reports/export/?status=completed&start_date=2024-01-01&end_date=2024-12-31

Supports all filters from api_reports_data endpoint
```

**Response:** CSV file download

---

## ADMIN DASHBOARD

### 1. Dashboard Summary
```
GET /accounts/api/admin/dashboard/summary/
```

**Response:**
```json
{
  "total_employees": 25,
  "active_employees": 23,
  "total_leave_requests": 47,
  "pending_requests": 3,
  "approved_requests": 40,
  "rejected_requests": 4,
  "requests_by_leave_type": [
    {
      "leave_type": "Earned Leave",
      "count": 28
    },
    {
      "leave_type": "Casual Leave",
      "count": 12
    },
    {
      "leave_type": "Sick Leave",
      "count": 7
    }
  ],
  "requests_by_status": {
    "pending": 3,
    "approved": 40,
    "rejected": 4
  }
}
```

---

### 2. Filter Options
```
GET /accounts/api/admin/filters/
```

**Response:**
```json
{
  "departments": ["New York", "San Francisco", "London", "Tokyo"],
  "designations": [
    "Software Engineer",
    "Senior Engineer",
    "Manager",
    "HR Manager",
    "Intern"
  ]
}
```

---

## NOTIFICATIONS

### Get Notifications
```
GET /leaves/api/notifications/
```

**Response:**
```json
{
  "unread_count": 2,
  "notifications": [
    {
      "id": 15,
      "message": "Your leave was approved: Earned Leave (2024-02-01 to 2024-02-05)",
      "is_read": false,
      "created_at": "2024-01-25T14:30:00"
    },
    {
      "id": 14,
      "message": "New leave request from John Doe: Casual Leave (2024-02-10 to 2024-02-10)",
      "is_read": false,
      "created_at": "2024-01-25T10:15:00"
    }
  ]
}
```

---

### Mark Notifications as Read
```
POST /leaves/api/notifications/mark-read/
Content-Type: application/json

{
  "notification_id": 15
}
```

**Mark All as Read:**
```json
{
  "notification_id": null
}
```

---

## DATA MODELS

### CustomUser (Employee)
```json
{
  "id": 5,
  "email": "john@company.com",
  "first_name": "John",
  "last_name": "Doe",
  "username": "john@company.com",
  "role": "employee",
  "employee_id": "EMP-2024-001",
  "date_of_birth": "1995-05-15",
  "designation": "Software Engineer",
  "office_location": "New York",
  "date_joined_company": "2024-01-15",
  "is_active": true,
  "is_active_employee": true
}
```

### LeaveRequest
```json
{
  "id": 42,
  "employee_id": 5,
  "leave_type_id": 2,
  "start_date": "2024-02-01",
  "end_date": "2024-02-05",
  "requested_days": "5.0",
  "duration_type": "long",
  "notes": "Vacation to Europe",
  "status": "pending",
  "admin_comment": "",
  "created_at": "2024-01-20T10:30:00",
  "reviewed_at": null,
  "reviewed_by_id": null
}
```

### LeaveBalance
```json
{
  "id": 15,
  "employee_id": 5,
  "leave_type_id": 2,
  "days_available": "10.5",
  "last_accrual_month": "2024-01-01",
  "updated_at": "2024-01-25T14:30:00"
}
```

### LeaveType
```json
{
  "id": 2,
  "name": "Earned Leave",
  "default_balance_days": 15,
  "accrual_per_month_days": 1.25
}
```

---

## ERROR HANDLING

### Standard Error Response
```json
{
  "error": "Error description here"
}
```

### HTTP Status Codes
- `200` - Success
- `201` - Created
- `400` - Bad request / Validation error
- `403` - Forbidden (unauthorized role/access)
- `404` - Not found
- `409` - Conflict (e.g., already reviewed)
- `500` - Server error

### Common Errors

| Error | Status | Cause |
|-------|--------|-------|
| "Invalid email or password" | 401 | Wrong credentials |
| "Admin access required" | 403 | Non-admin user |
| "Only employees have balances view" | 403 | Admin accessing employee-only API |
| "Insufficient leave balance" | 400 | Not enough days available |
| "Overlapping leave request exists" | 400 | Conflict with existing request |
| "Employee not found" | 404 | Invalid employee ID |
| "This request has already been reviewed" | 409 | Already approved/rejected |

---

## BUSINESS RULES

### Leave Application
1. Can only apply for future dates
2. Must have sufficient balance (except "Leave Without Pay")
3. Cannot overlap with existing pending/approved leaves
4. Auto-calculates duration based on date range

### Leave Approval
1. Admin reviews pending requests
2. Takes action: Approve or Reject
3. Approval instantly deducts balance
4. Status auto-transitions: active (if future) → completed (if date passed)
5. Rejection doesn't affect balance

### Leave Balance
1. Initialized when employee is created
2. Monthly accrual added automatically via API calls
3. Deducted only after approval
4. Cannot go negative
5. Supports fractional days (0.5 for half-day)

### Cascade Delete
- Deleting employee deactivates (soft delete by default)
- Leave requests remain in history
- Hard delete removes all related data

---

## INTEGRATION EXAMPLES

### Complete Leave Application Flow (Frontend)
1. Fetch leave types and balances: `GET /leaves/api/bootstrap/`
2. Validate request: `GET /leaves/api/validate-leave/?...`
3. If valid, submit: `POST /leaves/api/requests/create/`
4. Show notification: Employee receives confirmation

### Admin Approval Workflow
1. Load pending list: `GET /leaves/api/approvals/pending/`
2. View details of request
3. Make decision: `POST /leaves/api/requests/{id}/review/`
4. System auto-notifies employee

### Employee Self-Service
1. View balance: `GET /leaves/api/balances/`
2. View history: `GET /leaves/api/leave-history/`
3. Apply for leave (with validation)
4. Track status
5. Receive notifications

