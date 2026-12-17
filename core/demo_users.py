from django.contrib.auth.models import Group, User
from django.db import connection

from .models import Employee
from .roles import MANAGER, SERVER


PASSWORD = "tomato123"

# username, employee first and last name from the sample data, role, superuser
DEMO_USERS = [
    ("daniel", "Daniel", "Kowalski", MANAGER, True),
    ("maya", "Maya", "Thompson", SERVER, False),
]


def create_demo_users(sender, **kwargs):
    """Give the sample data's Daniel and Maya a login, once their employee rows exist."""

    if "employee" not in connection.introspection.table_names():
        return

    for username, first_name, last_name, role, superuser in DEMO_USERS:
        employee = Employee.objects.filter(
            first_name=first_name, last_name=last_name, user__isnull=True
        ).first()
        if employee is None:
            continue

        user = User.objects.filter(username=username).first()
        if user is None:
            user = User.objects.create_user(
                username,
                password=PASSWORD,
                first_name=first_name,
                last_name=last_name,
                is_superuser=superuser,
                is_staff=superuser,
            )
        user.groups.add(Group.objects.get(name=role))

        employee.user = user
        employee.save(update_fields=["user"])
