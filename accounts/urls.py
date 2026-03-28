from django.urls import path
from django.urls import reverse_lazy
from django.contrib.auth import views as auth_views
from . import views

urlpatterns = [
    path('', views.login_view, name='login'),
    path('login/', views.login_view, name='login_page'),
    path('login/admin/', views.login_admin_view, name='login_admin'),
    path('login/employee/', views.login_employee_view, name='login_employee'),
    path('logout/', views.logout_view, name='logout'),

    # Password reset (Forgot password) flow
    path(
        "password-reset/",
        auth_views.PasswordResetView.as_view(
            template_name="accounts/password_reset_form.html",
            email_template_name="accounts/password_reset_email.txt",
            subject_template_name="accounts/password_reset_subject.txt",
            success_url=reverse_lazy("password_reset_done"),
        ),
        name="password_reset",
    ),
    path(
        "password-reset/done/",
        auth_views.PasswordResetDoneView.as_view(
            template_name="accounts/password_reset_done.html",
        ),
        name="password_reset_done",
    ),
    path(
        "reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="accounts/password_reset_confirm.html",
            success_url=reverse_lazy("password_reset_complete"),
        ),
        name="password_reset_confirm",
    ),
    path(
        "reset/done/",
        auth_views.PasswordResetCompleteView.as_view(
            template_name="accounts/password_reset_complete.html",
        ),
        name="password_reset_complete",
    ),
    path(
        "password-change/",
        auth_views.PasswordChangeView.as_view(
            template_name="accounts/password_change_form.html",
            success_url=reverse_lazy("password_change_done"),
        ),
        name="password_change",
    ),
    path(
        "password-change/done/",
        auth_views.PasswordChangeDoneView.as_view(
            template_name="accounts/password_change_done.html",
        ),
        name="password_change_done",
    ),
    
    # ============================================================================
    # EMPLOYEE MANAGEMENT API ENDPOINTS (Admin)
    # ============================================================================
    path('api/employees/create/', views.api_employee_create, name='api_employee_create'),
    path('api/employees/', views.api_employee_list, name='api_employee_list'),
    path('api/employees/<int:employee_id>/', views.api_employee_detail, name='api_employee_detail'),
    path('api/employees/<int:employee_id>/update/', views.api_employee_update, name='api_employee_update'),
    path('api/employees/<int:employee_id>/delete/', views.api_employee_delete, name='api_employee_delete'),
    path('api/employees/directory/', views.api_employee_directory, name='api_employee_directory'),
    
    # Admin Dashboard
    path('api/admin/dashboard/summary/', views.api_dashboard_summary, name='api_dashboard_summary'),
    path('api/admin/filters/', views.api_admin_filters, name='api_admin_filters'),
]