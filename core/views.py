from decimal import Decimal, InvalidOperation
import logging
from django.db import DatabaseError
from .payments import close_paid_order, get_payment, payment_amounts, record_payment
from django.contrib.auth.decorators import login_required
from django.db import transaction, IntegrityError
from django.db.models import Prefetch
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from .models import DiningTable, Employee, TableOrder, MenuItem
from .special_requests import (
    add_line_items, get_menu, get_order_lines, get_order_total, get_removed_items, get_subtotals, insert_order,
    remove_one_item, get_closed_orders, get_today
)
from datetime import date
from django.contrib import messages


def visible_orders(user):
    """Superusers can inspect all orders; other accounts see only their own."""
    orders = TableOrder.objects.all()
    if not user.is_superuser:
        orders = orders.filter(employee__user=user)
    return orders


@login_required
@never_cache
def home(request):
    orders = visible_orders(request.user).filter(status=TableOrder.Status.OPEN)
    tables = DiningTable.objects.filter(orders__in=orders).distinct().prefetch_related(
        Prefetch(
            "orders",
            queryset=orders.select_related("employee").order_by("order_time", "pk"),
            to_attr="active_orders",
        )
    )
    return render(request, "server/active_tables.html", {"active_tables": tables})


@login_required
@never_cache
def available_tables(request):
    occupied_tables = TableOrder.objects.filter(
        status=TableOrder.Status.OPEN
    ).values("table_id")
    tables = DiningTable.objects.exclude(pk__in=occupied_tables)
    context = {"available_tables": tables, "menu": get_menu()}
    if request.user.is_superuser:
        context["assignable_employees"] = Employee.objects.filter(
            active=True, role="server", user__isnull=False
        ).order_by("last_name", "first_name")
        context["my_employee_id"] = (
            Employee.objects.filter(user=request.user)
            .values_list("pk", flat=True).first()
        )
    return render(request, "server/open_tables.html", context)

@login_required
@never_cache
def order_detail(request, pk):
    order = get_object_or_404(
        visible_orders(request.user).select_related("table", "employee"), pk=pk
    )
    payment = get_payment(order.pk)
    can_edit = order.status == TableOrder.Status.OPEN and payment is None
    items_total, removed_total = get_subtotals(order.pk)
    return render(request, "server/order_details.html", {
        "order": order,
        "payment": payment,
        "can_edit": can_edit,
        "payment_amounts": payment_amounts(order.pk) if can_edit else {},
        "line_items": get_order_lines(order.pk),
        "removed_items": get_removed_items(order.pk),
        "subtotal": items_total + removed_total,
        "removed_total": removed_total,
        "items_total": items_total,
        "order_total": get_order_total(order.pk),
        "menu": get_menu() if can_edit else [],
    })


@login_required
@require_POST
def remove_item(request, pk, line_item_id):
    """Take one unit of a line item off an open order."""
    order = get_object_or_404(visible_orders(request.user), pk=pk)
    if order.status != TableOrder.Status.OPEN or get_payment(order.pk):
        return HttpResponseBadRequest("Items cannot be removed after payment.")
    if not any(line["line_item_id"] == line_item_id for line in get_order_lines(order.pk)):
        return HttpResponseBadRequest("That item is not on this order.")
    employee = Employee.objects.filter(user=request.user, active=True).first()
    if employee is None:
        return HttpResponseBadRequest("Your login is not linked to an employee.")
    remove_one_item(line_item_id, employee.pk)
    return redirect("order_detail", pk=order.pk)


def read_items(request):
    """Check the items sent from the order window. Returns (items, error message)."""
    menu_ids = request.POST.getlist("menu_item_id")
    quantities = request.POST.getlist("quantity")
    notes = request.POST.getlist("special_request")
    if not menu_ids or not (len(menu_ids) == len(quantities) == len(notes)):
        return None, "No items to add."
    available_ids = {item["id"] for item in get_menu() if item["available"]}
    items = []
    for menu_id, quantity, note in zip(menu_ids, quantities, notes):
        if not (menu_id.isdigit() and quantity.isdigit()):
            return None, "Invalid item."
        menu_id, quantity, note = int(menu_id), int(quantity), note.strip()
        if menu_id not in available_ids or not 1 <= quantity <= 99:
            return None, "Invalid item."
        if len(note) > 255:
            return None, "Special request must be 255 characters or fewer."
        items.append((menu_id, quantity, note or None))
    return items, None


@login_required
@require_POST
def add_items(request, pk):
    order = get_object_or_404(visible_orders(request.user), pk=pk)
    if order.status != TableOrder.Status.OPEN or get_payment(order.pk):
        return HttpResponseBadRequest("Cannot add items to a closed order.")
    items, error = read_items(request)
    if error:
        return HttpResponseBadRequest(error)
    add_line_items(order.pk, items)
    return redirect("order_detail", pk=order.pk)


@login_required
@require_POST
def create_order(request):
    """Assign a table by opening an empty order on it. A superuser assigns it to a chosen
    employee; a server assigns it to themselves. Items are added later from the order page."""
    table_id = request.POST.get("table_id", "")
    if not table_id.isdigit() or not DiningTable.objects.filter(pk=table_id).exists():
        return HttpResponseBadRequest("Unknown table.")
    if TableOrder.objects.filter(table_id=table_id, status=TableOrder.Status.OPEN).exists():
        return HttpResponseBadRequest("This table already has an open order.")

    if request.user.is_superuser:
        employee_id = request.POST.get("employee_id", "")
        employee = None
        if employee_id.isdigit():
            employee = Employee.objects.filter(
                pk=int(employee_id), active=True, user__isnull=False
            ).first()
        if employee is None:
            return HttpResponseBadRequest("Choose an employee to assign this table to.")
    else:
        employee = Employee.objects.filter(user=request.user).first()
        if employee is None:
            return HttpResponseBadRequest("Your login is not linked to an employee.")

    try:
        number = insert_order(int(table_id), employee.pk)
    except IntegrityError:
        return HttpResponseBadRequest("This table already has an open order.")

    table = DiningTable.objects.get(pk=table_id)
    messages.success(request, f"{table.name} assigned to {employee}.")
    return redirect("available_tables")

@login_required
def full_menu(request):
    items = (MenuItem.objects
             .select_related('category')
             .order_by('category__name', 'name'))
    return render(request, 'server/full_menu.html', {'items': items})

@login_required
@never_cache
def order_history(request):
    """Closed orders for one day (default: today), plus a lookup box by order number."""
    number = request.GET.get("number", "").strip()
    if number:
        if number.isdigit() and visible_orders(request.user).filter(pk=int(number)).exists():
            return redirect("order_detail", pk=int(number))
        messages.error(request, f"Order #{number} was not found.")

    try:
        day = date.fromisoformat(request.GET.get("date", ""))
    except ValueError:
        day = get_today()

    user_id = None if request.user.is_superuser else request.user.pk
    return render(request, "server/order_history.html", {
        "orders": get_closed_orders(user_id, day),
        "selected_date": day,
    })

@login_required
@require_POST
def save_payment(request, pk):
    """Record a settled payment; closing the table is a separate workflow."""
    order = get_object_or_404(visible_orders(request.user), pk=pk)
    employee = Employee.objects.filter(user=request.user, active=True).first()
    if employee is None:
        return HttpResponseBadRequest("Your login must be linked to an active employee to identify who recorded the payment.")
    if not request.user.is_superuser and (employee is None or employee.role not in ("server", "manager", "owner")):
        return HttpResponseBadRequest("An active server, manager, or owner employee account is required.")
    if order.status != TableOrder.Status.OPEN or get_payment(order.pk):
        messages.error(request, "This order is closed or already has a recorded payment.")
        return redirect("order_detail", pk=pk)
    method = request.POST.get("payment_method", "")
    try:
        amount = Decimal(request.POST.get("amount", ""))
        tip = Decimal(request.POST.get("tip", "0"))
        if method not in ("cash", "card") or any(
            not value.is_finite() or value < 0 or value > Decimal("99999999.99")
            or value != value.quantize(Decimal("0.01")) for value in (amount, tip)
        ):
            raise ValueError
        if amount <= 0 or amount != payment_amounts(pk)[method]:
            raise ValueError
    except (InvalidOperation, ValueError):
        messages.error(request, "Choose cash or card and enter the full amount shown, with a nonnegative tip using at most two decimal places.")
        return redirect("order_detail", pk=pk)
    try:
        record_payment(pk, method, amount, tip, employee.pk)
    except DatabaseError:
        logging.getLogger(__name__).exception("Payment could not be recorded for order %s", pk)
        messages.error(request, "Payment could not be recorded. Review the current order and payment details before trying again.")
    else:
        messages.success(request, "Payment recorded. The table remains active until the order is closed.")
    return redirect("order_detail", pk=pk)


@login_required
@require_POST
def close_order(request, pk):
    """Close a paid order within the same access rules as recording payment."""
    order = get_object_or_404(visible_orders(request.user), pk=pk)
    employee = Employee.objects.filter(user=request.user, active=True).first()
    if not request.user.is_superuser and (
        employee is None or employee.role not in ("server", "manager", "owner")
    ):
        return HttpResponseBadRequest("An active server, manager, or owner employee account is required.")
    if order.status == TableOrder.Status.CLOSED:
        messages.info(request, "This order is already closed.")
    elif not get_payment(pk):
        messages.error(request, "Record full payment before closing this order.")
    else:
        try:
            close_paid_order(pk)
        except DatabaseError:
            logging.getLogger(__name__).exception("Order %s could not be closed", pk)
            messages.error(request, "The order could not be closed. Review its current status and payment before trying again.")
        else:
            messages.success(request, "Order closed. The table is available again, and this order is in History under its opening date.")
    return redirect("order_detail", pk=pk)
