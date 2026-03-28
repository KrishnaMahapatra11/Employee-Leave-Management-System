"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from leaves import views as leaves_views

urlpatterns = [
    path('employee/dashboard/', leaves_views.employee_dashboard, name="employee_dashboard"),
    path('employee/my-leave/', leaves_views.employee_my_leave, name="employee_my_leave"),
    path('employee/apply-leave/', leaves_views.employee_apply_leave, name="employee_apply_leave"),
    path('employee/requests/', leaves_views.employee_requests, name="employee_requests"),
    path('employee/calendar/', leaves_views.employee_calendar, name="employee_calendar"),
    path('employee/reports/', leaves_views.employee_reports, name="employee_reports"),
    path('employee/profile/', leaves_views.employee_profile, name="employee_profile"),
    path('admin/dashboard/', leaves_views.admin_dashboard, name="admin_dashboard"),
    path('admin/employees/', leaves_views.admin_employees, name="admin_employees"),
    path('admin/approvals/', leaves_views.admin_approvals, name="admin_approvals"),
    path('admin/calendar/', leaves_views.admin_calendar, name="admin_calendar"),
    path('admin/reports/', leaves_views.admin_reports, name="admin_reports"),
    path('reports/summary/', leaves_views.reports_summary_api, name="reports_summary_api"),
    path('reports/charts/', leaves_views.reports_charts_api, name="reports_charts_api"),
    path('reports/top-employees/', leaves_views.reports_top_employees_api, name="reports_top_employees_api"),
    path('reports/trends/', leaves_views.reports_trends_api, name="reports_trends_api"),
    path('admin/profile/', leaves_views.admin_profile, name="admin_profile"),
    # Keep Django admin, but ensure it doesn't swallow portal routes above.
    path('admin/', admin.site.urls),
    path('setup/', leaves_views.setup_required, name="setup_required"),
    path('', include('accounts.urls')),
    path('leaves/', include('leaves.urls')),
]
