from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend


class EmailBackend(ModelBackend):
    """
    Authenticate users by login ID using Django's standard `authenticate()`.

    This backend expects the `username` argument to contain a login ID.
    Lookup priority:
      1) admin_id (for admin users)
      2) employee_id (for employee users)
      3) email (backward compatibility)
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        login_id = (username or "").strip()
        if not login_id or password is None:
            return None

        UserModel = get_user_model()
        user = UserModel.objects.filter(role="admin", employee_id__iexact=login_id).first()
        if user is None:
            user = UserModel.objects.filter(role="employee", employee_id__iexact=login_id).first()
        if user is None:
            # Keep email login compatibility for existing accounts with no employee_id.
            user = UserModel.objects.filter(email__iexact=login_id).first()
        if user is None:
            return None

        if user.check_password(password) and self.user_can_authenticate(user):
            return user

        return None

