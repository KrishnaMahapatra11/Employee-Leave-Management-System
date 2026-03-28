from django.urls import path
from . import views

urlpatterns = [
    path('api/bootstrap/', views.api_bootstrap, name='api_bootstrap'),
    path('api/balances/', views.api_balances, name='api_balances'),
    path('api/requests/', views.api_requests, name='api_requests'),
    path('api/requests/create/', views.api_create_request, name='api_create_request'),
    path('api/requests/<int:request_id>/review/', views.api_review_request, name='api_review_request'),
    path('api/requests/delete/', views.api_delete_request, name='api_delete_request'),
    path('api/calendar/', views.api_calendar, name='api_calendar'),
    path('api/calendar/compact/', views.api_calendar_compact, name='api_calendar_compact'),
    path('api/reports/meta/', views.api_reports_meta, name='api_reports_meta'),
    path('api/reports/data/', views.api_reports_data, name='api_reports_data'),
    path('api/reports/export/', views.api_reports_export_csv, name='api_reports_export_csv'),
    path('api/reports/advanced/', views.api_reports_advanced, name='api_reports_advanced'),
    path('api/policies/', views.api_policy_list, name='api_policy_list'),
    path('api/policies/update/', views.api_policy_update, name='api_policy_update'),
    path('api/notifications/', views.api_notifications, name='api_notifications'),
    path('api/notifications/mark-read/', views.api_notifications_mark_read, name='api_notifications_mark_read'),
    
    # ============================================================================
    # ENHANCED LEAVE MANAGEMENT ENDPOINTS
    # ============================================================================
    path('api/leave-requests/filtered/', views.api_leave_requests_filtered, name='api_leave_requests_filtered'),
    path('api/approvals/pending/', views.api_pending_approvals, name='api_pending_approvals'),
    path('api/reports/statistics/', views.api_leave_statistics, name='api_leave_statistics'),
    path('api/employees/<int:employee_id>/leave-summary/', views.api_employee_leave_summary, name='api_employee_leave_summary'),
    path('api/leave-history/', views.api_leave_history, name='api_leave_history'),
    path('api/validate-leave/', views.api_validate_leave_request, name='api_validate_leave'),

    # Quick actions for advanced analytics dashboard
    path('actions/approve-queue/', views.quick_action_approve_queue, name='quick_action_approve_queue'),
    path('actions/generate-report/', views.quick_action_generate_report, name='quick_action_generate_report'),
    path('actions/add-employee/', views.quick_action_add_employee, name='quick_action_add_employee'),
    path('actions/update-policy/', views.quick_action_update_policy, name='quick_action_update_policy'),
]