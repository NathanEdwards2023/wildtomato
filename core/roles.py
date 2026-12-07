
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError

from .models import Employee


# The three application roles
SERVER = "Server"
MANAGER = "Manager"
OWNER = "Owner"


# Permissions assigned to each role
ROLE_PERMISSIONS = {
    SERVER: [
        "access_server_dashboard",
        "take_payments",
    ],
    MANAGER: [
        "access_server_dashboard",
        "access_manager_dashboard",
        "view_sales_data",
        "view_inventory_data",
        "manage_employees",
        "take_payments",
    ],
    OWNER: [
        "access_server_dashboard",
        "access_manager_dashboard",
        "access_owner_dashboard",
        "view_sales_data",
        "view_inventory_data",
        "manage_employees",
        "manage_restaurant_settings",
        "take_payments",
    ],
}


PERMISSION_NAMES = {
    "access_server_dashboard": "Can access server dashboard",
    "access_manager_dashboard": "Can access manager dashboard",
    "access_owner_dashboard": "Can access owner dashboard",
    "view_sales_data": "Can view sales data",
    "view_inventory_data": "Can view inventory data",
    "manage_employees": "Can manage employees",
    "manage_restaurant_settings": "Can manage restaurant settings",
    "take_payments": "Can record and close order payments",
}


def create_role_groups(sender, **kwargs):
    """Create or update application groups and their permissions."""

    content_type = ContentType.objects.get_for_model(Employee)

    for role, permission_codes in ROLE_PERMISSIONS.items():
        group, _ = Group.objects.get_or_create(name=role)

        permissions = []

        for codename in permission_codes:
            permission, _ = Permission.objects.get_or_create(
                content_type=content_type,
                codename=codename,
                defaults={
                    "name": PERMISSION_NAMES[codename],
                },
            )

            permissions.append(permission)

        group.permissions.set(permissions)


def assign_user_role(user, role):
    """Assign a user to one of the three application roles."""

    if role not in ROLE_PERMISSIONS:
        raise ValidationError("Invalid application role.")

    group = Group.objects.get(name=role)

    role_groups = Group.objects.filter(
        name__in=ROLE_PERMISSIONS.keys()
    )

    user.groups.remove(*role_groups)
    user.groups.add(group)


def has_role(user, role):
    """Check whether a user belongs to a particular application role."""

    if not user.is_authenticated:
        return False

    return user.groups.filter(name=role).exists()
