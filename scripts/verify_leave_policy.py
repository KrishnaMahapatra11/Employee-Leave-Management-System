import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django

django.setup()

from leaves.models import LeaveType

rows = list(
    LeaveType.objects.order_by("name").values_list(
        "name", "default_balance_days", "accrual_per_month_days"
    )
)
print(rows)
