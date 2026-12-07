from django.core.exceptions import PermissionDenied

from .models import Employee, TableOrder
from .roles import SERVER, MANAGER, OWNER, has_role


def authorize_payment(user, order):
    """Return the authorized employee or deny payment access."""

    if not user.is_authenticated or not user.is_active:
        raise PermissionDenied("Authentication required.")

    employee = Employee.objects.filter(
        user=user,
        active=True,
    ).first()

    if employee is None:
        raise PermissionDenied("An active employee account is required.")

    # Superusers bypass role/group restrictions; the employee identifies the actor.
    if user.is_superuser:
        return employee

    if not user.has_perm("core.take_payments"):
        raise PermissionDenied("Payment permission is required.")

    if employee.role == "owner" and has_role(user, OWNER):
        return employee

    if employee.role == "manager" and has_role(user, MANAGER):
        return employee

    if employee.role == "server" and has_role(user, SERVER):
        if order.employee_id == employee.pk:
            return employee

    raise PermissionDenied("You cannot process payments for this order.")


def checkout_visible_orders(user):
    """Allow authorized managers and owners to view all orders."""

    orders = TableOrder.objects.all()

    if not user.is_authenticated or not user.is_active:
        return orders.none()

    employee = Employee.objects.filter(
        user=user,
        active=True,
    ).first()

    if employee is not None and user.has_perm("core.take_payments"):
        if employee.role == "owner" and has_role(user, OWNER):
            return orders

        if employee.role == "manager" and has_role(user, MANAGER):
            return orders

    if user.is_superuser:
        return orders

    return orders.filter(employee__user=user)