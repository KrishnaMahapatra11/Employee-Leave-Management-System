import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django

django.setup()

from django.contrib.auth import get_user_model

User = get_user_model()

admins = list(
    User.objects.filter(role="admin")
    .order_by("id")
    .values_list("first_name", "last_name", "email", "employee_id")
)
employees = list(
    User.objects.filter(role="employee")
    .order_by("id")
    .values_list("first_name", "last_name", "email", "employee_id")[:20]
)

print("admins=", admins)
print("employees=", employees)
