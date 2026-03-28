from django import forms


class LeaveRequestFilterForm(forms.Form):
    employee_id = forms.IntegerField(required=False, min_value=1)
    employee_name = forms.CharField(required=False, max_length=150)
    leave_type_id = forms.IntegerField(required=False, min_value=1)
    status = forms.CharField(required=False, max_length=20)
    start_date = forms.DateField(required=False)
    end_date = forms.DateField(required=False)
    duration_type = forms.CharField(required=False, max_length=20)
    search_reason = forms.CharField(required=False, max_length=255)
    order_by = forms.CharField(required=False, max_length=40)
    page = forms.IntegerField(required=False, min_value=1)
    page_size = forms.IntegerField(required=False, min_value=1, max_value=100)

    def clean(self):
        cleaned = super().clean()
        start_date = cleaned.get("start_date")
        end_date = cleaned.get("end_date")
        if start_date and end_date and start_date > end_date:
            raise forms.ValidationError("start_date must be before or equal to end_date")
        return cleaned


class LeaveHistoryFilterForm(forms.Form):
    employee_id = forms.IntegerField(required=False, min_value=1)
    status = forms.CharField(required=False, max_length=20)
    leave_type_id = forms.IntegerField(required=False, min_value=1)
    search_reason = forms.CharField(required=False, max_length=255)
    limit = forms.IntegerField(required=False, min_value=1, max_value=500)


class LeaveStatisticsFilterForm(forms.Form):
    start_date = forms.DateField(required=False)
    end_date = forms.DateField(required=False)
    employee_id = forms.IntegerField(required=False, min_value=1)

    def clean(self):
        cleaned = super().clean()
        start_date = cleaned.get("start_date")
        end_date = cleaned.get("end_date")
        if start_date and end_date and start_date > end_date:
            raise forms.ValidationError("start_date must be before or equal to end_date")
        return cleaned


class LeaveValidationQueryForm(forms.Form):
    leave_type_id = forms.IntegerField(required=True, min_value=1)
    start_date = forms.DateField(required=True)
    end_date = forms.DateField(required=True)
    duration_type = forms.CharField(required=True, max_length=20)
