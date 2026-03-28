from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError


User = get_user_model()


class EmployeeCreateForm(forms.Form):
    email = forms.EmailField(required=True)
    password = forms.CharField(required=True, min_length=8)
    first_name = forms.CharField(required=False, max_length=150)
    last_name = forms.CharField(required=False, max_length=150)
    employee_id = forms.CharField(required=True, max_length=50)
    designation = forms.CharField(required=False, max_length=100)
    office_location = forms.CharField(required=False, max_length=100)
    date_of_birth = forms.DateField(required=False)
    date_joined_company = forms.DateField(required=False)

    def clean_email(self):
        email = (self.cleaned_data.get("email") or "").strip()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("Email is already registered")
        return email

    def clean_employee_id(self):
        employee_id = (self.cleaned_data.get("employee_id") or "").strip()
        if not employee_id:
            raise ValidationError("Employee ID is required")
        if User.objects.filter(employee_id__iexact=employee_id).exists():
            raise ValidationError("Employee ID already exists")
        return employee_id

    def clean_password(self):
        password = self.cleaned_data.get("password")
        try:
            validate_password(password)
        except ValidationError as exc:
            raise ValidationError(exc.messages)
        return password


class EmployeeUpdateForm(forms.Form):
    email = forms.EmailField(required=False)
    first_name = forms.CharField(required=False, max_length=150)
    last_name = forms.CharField(required=False, max_length=150)
    employee_id = forms.CharField(required=False, max_length=50)
    designation = forms.CharField(required=False, max_length=100)
    office_location = forms.CharField(required=False, max_length=100)
    date_of_birth = forms.DateField(required=False)
    date_joined_company = forms.DateField(required=False)
    is_active = forms.BooleanField(required=False)

    def __init__(self, *args, **kwargs):
        self.user_id = kwargs.pop("user_id", None)
        super().__init__(*args, **kwargs)

    def clean_email(self):
        email = (self.cleaned_data.get("email") or "").strip()
        if not email:
            return email
        qs = User.objects.filter(email__iexact=email)
        if self.user_id is not None:
            qs = qs.exclude(id=self.user_id)
        if qs.exists():
            raise ValidationError("Email is already registered")
        return email

    def clean_employee_id(self):
        employee_id = (self.cleaned_data.get("employee_id") or "").strip()
        if not employee_id:
            return employee_id
        qs = User.objects.filter(employee_id__iexact=employee_id)
        if self.user_id is not None:
            qs = qs.exclude(id=self.user_id)
        if qs.exists():
            raise ValidationError("Employee ID already exists")
        return employee_id
