from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods
from django.views.decorators.csrf import ensure_csrf_cookie


def _login_page_context():
    return {
        "heading": "Sign In",
        "quote": "Request leave in seconds. Stay informed instantly.",
        "login_action": "login",
    }


def _redirect_by_role(user):
    """
    Role-based redirect after successful login.
    """
    if getattr(user, "role", None) == "admin":
        return redirect("admin_dashboard")
    return redirect("employee_dashboard")


def _authenticate_by_login_id(request, login_id, password):
    """
    Authenticate using Django's authenticate() with ID-as-username.
    """
    user = authenticate(request, username=login_id, password=password)
    return user


@require_http_methods(["GET", "POST"])
@ensure_csrf_cookie
def login_view(request):
    if request.user.is_authenticated:
        request.session["user_id"] = request.user.id
        request.session["role"] = getattr(request.user, "role", "employee")
        return _redirect_by_role(request.user)

    if request.method == "POST":
        employee_id = (request.POST.get("employee_id") or "").strip()
        password = request.POST.get("password") or ""

        if not employee_id or not password:
            messages.error(request, "Employee ID/Admin ID and password are required.")
            return render(request, "accounts/login.html", _login_page_context())

        user = _authenticate_by_login_id(request, employee_id, password)
        if user is not None:
            login(request, user)
            request.session["user_id"] = user.id
            request.session["role"] = getattr(user, "role", "employee")
            return _redirect_by_role(user)

        messages.error(request, "Invalid credentials")

    return render(request, "accounts/login.html", _login_page_context())

@require_http_methods(["GET", "POST"])
@ensure_csrf_cookie
def login_admin_view(request):
    # Backward-compatible alias route.
    return login_view(request)


@require_http_methods(["GET", "POST"])
def login_employee_view(request):
    # Backward-compatible alias route.
    return login_view(request)


@login_required
def logout_view(request):
    request.session.flush()
    logout(request)
    return redirect("login")


# ============================================================================
# EMPLOYEE MANAGEMENT API ENDPOINTS (Admin Only)
# ============================================================================

import json
from datetime import date
from django.contrib.auth import get_user_model
from django.http import JsonResponse, HttpResponseForbidden
from django.views.decorators.http import require_http_methods
from django.db import transaction
from .services import EmployeeManagementService, AdminDashboardService, EmployeeNotFoundError
from .forms import EmployeeCreateForm, EmployeeUpdateForm

User = get_user_model()


def _require_admin(view_func):
    """Decorator to ensure user is admin"""
    def wrapper(request, *args, **kwargs):
        if (
            not request.user.is_authenticated
            or request.user.role != "admin"
            or request.session.get("role") != "admin"
            or request.session.get("user_id") != request.user.id
        ):
            return JsonResponse({"error": "Admin access required"}, status=403)
        return view_func(request, *args, **kwargs)
    return wrapper


def _json_body(request):
    """Parse JSON request body"""
    if not request.body:
        return {}
    try:
        return json.loads(request.body.decode("utf-8"))
    except json.JSONDecodeError:
        return {}


@login_required
@_require_admin
@require_http_methods(["POST"])
def api_employee_create(request):
    """
    Create new employee.
    
    POST /api/employees/create/
    {
        "email": "emp@company.com",
        "password": "SecurePass123",
        "first_name": "John",
        "last_name": "Doe",
        "employee_id": "EMP001",
        "designation": "Software Engineer",
        "office_location": "New York",
        "date_of_birth": "1995-05-15"
    }
    """
    body = _json_body(request)
    form = EmployeeCreateForm(body)

    if not form.is_valid():
        return JsonResponse({"errors": form.errors}, status=400)

    cleaned = form.cleaned_data
    
    try:
        user = EmployeeManagementService.create_employee(
            email=cleaned.get("email"),
            password=cleaned.get("password"),
            first_name=cleaned.get("first_name") or "",
            last_name=cleaned.get("last_name") or "",
            employee_id=cleaned.get("employee_id"),
            designation=cleaned.get("designation") or "",
            office_location=cleaned.get("office_location") or "",
            date_of_birth=cleaned.get("date_of_birth"),
            date_joined_company=cleaned.get("date_joined_company"),
        )
        
        return JsonResponse({
            "success": True,
            "employee": {
                "id": user.id,
                "employee_id": user.employee_id,
                "name": f"{user.first_name} {user.last_name}",
                "email": user.email,
                "designation": user.designation,
                "office_location": user.office_location,
            }
        }, status=201)
    except ValueError as e:
        return JsonResponse({"error": str(e)}, status=400)
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)


@login_required
@_require_admin
@require_http_methods(["GET"])
def api_employee_list(request):
    """
    List employees with optional filters.
    
    GET /api/employees/?search=john&designation=Manager&office=NYC&is_active=true
    """
    try:
        search = request.GET.get("search")
        designation = request.GET.get("designation")
        office = request.GET.get("office")
        is_active_str = request.GET.get("is_active")
        
        is_active = None
        if is_active_str:
            is_active = is_active_str.lower() in {"true", "1", "yes"}
        
        employees = EmployeeManagementService.list_employees(
            search_query=search,
            designation=designation,
            office_location=office,
            is_active=is_active,
            order_by="username"
        )
        
        return JsonResponse({
            "count": len(employees),
            "employees": [
                {
                    "id": emp.id,
                    "employee_id": emp.employee_id,
                    "name": f"{emp.first_name} {emp.last_name}".strip() or emp.username,
                    "email": emp.email,
                    "designation": emp.designation,
                    "office_location": emp.office_location,
                    "date_of_birth": emp.date_of_birth.isoformat() if emp.date_of_birth else None,
                    "age": emp.get_age(),
                    "join_date": emp.date_joined_company.isoformat() if emp.date_joined_company else None,
                    "is_active": emp.is_active,
                }
                for emp in employees
            ]
        })
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)


@login_required
@_require_admin
@require_http_methods(["GET"])
def api_employee_detail(request, employee_id):
    """
    Get employee details.
    
    GET /api/employees/{id}/
    """
    try:
        emp = EmployeeManagementService.get_employee(employee_id)
        stats = EmployeeManagementService.get_employee_stats(employee_id)
        
        return JsonResponse({
            "employee": {
                "id": emp.id,
                "employee_id": emp.employee_id,
                "name": f"{emp.first_name} {emp.last_name}".strip() or emp.username,
                "email": emp.email,
                "designation": emp.designation,
                "office_location": emp.office_location,
                "date_of_birth": emp.date_of_birth.isoformat() if emp.date_of_birth else None,
                "age": emp.get_age(),
                "join_date": emp.date_joined_company.isoformat() if emp.date_joined_company else None,
                "is_active": emp.is_active,
            },
            "stats": stats
        })
    except EmployeeNotFoundError as e:
        return JsonResponse({"error": str(e)}, status=404)
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)


@login_required
@_require_admin
@require_http_methods(["PUT"])
def api_employee_update(request, employee_id):
    """
    Update employee details.
    
    PUT /api/employees/{id}/
    {
        "email": "newemail@company.com",
        "first_name": "Jane",
        "last_name": "Smith",
        "designation": "Senior Engineer",
        "office_location": "San Francisco"
    }
    """
    body = _json_body(request)
    form = EmployeeUpdateForm(body, user_id=employee_id)

    if not form.is_valid():
        return JsonResponse({"errors": form.errors}, status=400)

    cleaned = form.cleaned_data
    
    try:
        emp = EmployeeManagementService.update_employee(
            user_id=employee_id,
            email=cleaned.get("email") if "email" in body else None,
            first_name=cleaned.get("first_name") if "first_name" in body else None,
            last_name=cleaned.get("last_name") if "last_name" in body else None,
            designation=cleaned.get("designation") if "designation" in body else None,
            office_location=cleaned.get("office_location") if "office_location" in body else None,
            date_of_birth=cleaned.get("date_of_birth") if "date_of_birth" in body else None,
            employee_id=cleaned.get("employee_id") if "employee_id" in body else None,
            is_active=cleaned.get("is_active") if "is_active" in body else None,
        )
        
        return JsonResponse({
            "success": True,
            "employee": {
                "id": emp.id,
                "employee_id": emp.employee_id,
                "name": f"{emp.first_name} {emp.last_name}",
                "email": emp.email,
            }
        })
    except EmployeeNotFoundError as e:
        return JsonResponse({"error": str(e)}, status=404)
    except ValueError as e:
        return JsonResponse({"error": str(e)}, status=400)
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)


@login_required
@_require_admin
@require_http_methods(["DELETE"])
def api_employee_delete(request, employee_id):
    """
    Delete (deactivate or hard-delete) employee.
    
    DELETE /api/employees/{id}/?hard_delete=false
    """
    try:
        hard_delete = request.GET.get("hard_delete", "false").lower() in {"true", "1", "yes"}
        EmployeeManagementService.delete_employee(employee_id, hard_delete=hard_delete)
        
        return JsonResponse({"success": True, "message": "Employee deleted successfully"})
    except EmployeeNotFoundError as e:
        return JsonResponse({"error": str(e)}, status=404)
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)


@login_required
@_require_admin
@require_http_methods(["GET"])
def api_employee_directory(request):
    """
    Get employee directory with filters.
    
    GET /api/employees/directory/?department=NYC&designation=Manager&search=john
    """
    try:
        department = request.GET.get("department")
        designation = request.GET.get("designation")
        search = request.GET.get("search")
        
        employees = AdminDashboardService.get_employee_directory(
            department=department,
            designation=designation,
            search=search
        )
        
        return JsonResponse({
            "count": len(employees),
            "employees": employees
        })
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)


@login_required
@_require_admin
@require_http_methods(["GET"])
def api_dashboard_summary(request):
    """
    Get admin dashboard summary statistics.
    
    GET /api/admin/dashboard/summary/
    """
    try:
        summary = AdminDashboardService.get_dashboard_summary()
        return JsonResponse(summary)
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)


@login_required
@_require_admin
@require_http_methods(["GET"])
def api_admin_filters(request):
    """
    Get available filters for admin dashboard.
    Returns list of departments and designations.
    
    GET /api/admin/filters/
    """
    try:
        departments = AdminDashboardService.get_departments()
        designations = AdminDashboardService.get_designations()
        
        return JsonResponse({
            "departments": departments,
            "designations": designations,
        })
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)