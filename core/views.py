from .time_clock import get_today_clock_record, get_recent_pay, clock_in, clock_out, clocked_in_employee_ids, is_clocked_in
from django.contrib.auth.decorators import login_required
from django.db import transaction, IntegrityError
from django.db.models import Prefetch
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from .models import DiningTable, Employee, TableOrder, MenuItem
from .payment_permissions import checkout_visible_orders, authorize_payment
from .payments import can_edit_order, get_payment, get_checkout_quote
from django.core.exceptions import PermissionDenied
from .special_requests import (
    add_line_items, get_menu, get_order_lines, get_order_total, get_removed_items, get_subtotals, insert_order,
    remove_one_item, get_closed_orders, get_today
)
from datetime import date
from django.contrib import messages


NOT_CLOCKED_IN = "Clock in on the Timekeeping page before opening or changing a table."


def user_is_clocked_in(user):
    """True if this login belongs to an employee who is clocked in right now."""
    employee = Employee.objects.filter(user=user).first()
    return employee is not None and is_clocked_in(employee.pk)


def open_tables_for(employee):
    """Open orders assigned to this employee, with their tables."""
    return TableOrder.objects.filter(
        employee=employee, status=TableOrder.Status.OPEN
    ).select_related("table").order_by("order_time", "pk")


def visible_orders(user):
    """Superusers can inspect all orders; other accounts see only their own."""
    orders = TableOrder.objects.all()
    if not user.is_superuser:
        orders = orders.filter(employee__user=user)
    return orders


@login_required
@never_cache
def home(request):
    orders = checkout_visible_orders(request.user).filter(status=TableOrder.Status.OPEN)
    tables = DiningTable.objects.filter(orders__in=orders).distinct().prefetch_related(
        Prefetch(
            "orders",
            queryset=orders.select_related("employee").order_by("order_time", "pk"),
            to_attr="active_orders",
        )
    )

    return render(request, "server/active_tables.html", {
        "active_tables": tables,
        "clocked_in": user_is_clocked_in(request.user),
    })


@login_required
@never_cache
def timekeeping(request):
    """Today's clock-in/clock-out status for the logged-in employee."""
    employee = Employee.objects.filter(user=request.user).first()
    clock_record = (
        get_today_clock_record(employee.pk)
        if employee else None
    )

    return render(request, "server/timekeeping.html", {
        "clock_record": clock_record,
        "clock_employee_exists": employee is not None,
        # Open tables only block clocking out, so list them only while clocked in.
        "open_orders": open_tables_for(employee) if clock_record and not clock_record["end"] else [],
        "recent_pay": get_recent_pay(employee.pk) if employee else None,
    })


@login_required
@never_cache
def available_tables(request):
    occupied_tables = TableOrder.objects.filter(
        status=TableOrder.Status.OPEN
    ).values("table_id")
    tables = DiningTable.objects.exclude(pk__in=occupied_tables)
    context = {
        "available_tables": tables,
        "menu": get_menu(),
        "clocked_in": user_is_clocked_in(request.user),
    }
    if request.user.is_superuser:
        # Only employees who are on shift can be given a table.
        context["assignable_employees"] = Employee.objects.filter(
            active=True, role="server", user__isnull=False,
            pk__in=clocked_in_employee_ids(),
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
        checkout_visible_orders(request.user).select_related(
            "table", "employee"
        ),
        pk=pk,
    )

    payment = get_payment(order.pk)
    is_open = order.status == TableOrder.Status.OPEN

    can_edit = (
        is_open
        and payment is None
        and visible_orders(request.user).filter(pk=pk).exists()
    )

    can_pay = False

    try:
        authorize_payment(request.user, order)
        can_pay = is_open
    except PermissionDenied:
        pass

    # Editing and taking payment both need the user to be on shift.
    clock_in_required = (can_edit or can_pay) and payment is None and not user_is_clocked_in(request.user)
    if clock_in_required:
        can_edit = can_pay = False

    quote = (
        get_checkout_quote(order.pk)
        if can_pay and payment is None
        else None
    )

    items_total, removed_total = get_subtotals(order.pk)

    return render(request, "server/order_details.html", {
        "order": order,
        "line_items": get_order_lines(order.pk),
        "removed_items": get_removed_items(order.pk),
        "subtotal": items_total + removed_total,
        "removed_total": removed_total,
        "items_total": items_total,
        "order_total": get_order_total(order.pk),
        "menu": get_menu() if can_edit else [],
        "payment": payment,
        "checkout_quote": quote,
        "can_edit": can_edit,
        "can_pay": can_pay and payment is None,
        # Nothing to charge: no items, or every item was removed.
        "order_is_empty": quote is None or quote["subtotal"] <= 0,
        "can_retry_close": can_pay and payment is not None,
        "clock_in_required": clock_in_required,
    })


@login_required
@require_POST
def remove_item(request, pk, line_item_id):
    """Take one unit of a line item off an open order."""
    order = get_object_or_404(visible_orders(request.user), pk=pk)
    if not can_edit_order(order):
        return HttpResponseBadRequest(
            "Items cannot be removed from paid or closed orders."
        )
    if not user_is_clocked_in(request.user):
        messages.error(request, NOT_CLOCKED_IN)
        return redirect("order_detail", pk=order.pk)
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
    if not can_edit_order(order):
        return HttpResponseBadRequest(
            "Items cannot be added to paid or closed orders."
        )
    if not user_is_clocked_in(request.user):
        messages.error(request, NOT_CLOCKED_IN)
        return redirect("order_detail", pk=order.pk)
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
    if not user_is_clocked_in(request.user):
        messages.error(request, NOT_CLOCKED_IN)
        return redirect("available_tables")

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

    if not is_clocked_in(employee.pk):
        messages.error(request, f"{employee} is not clocked in, so they cannot be assigned a table.")
        return redirect("available_tables")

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
def employee_clock_in(request):
    employee = Employee.objects.filter(user=request.user).first()

    if employee is None:
        messages.error(request, "Your login is not linked to an employee.")
        return redirect("timekeeping")

    try:
        new_shift = get_today_clock_record(employee.pk) is not None
        clock_in(employee.pk)
        messages.success(
            request,
            "You have started a new shift." if new_shift
            else "You have successfully clocked in.",
        )
    except IntegrityError:
        messages.error(request, "You are already clocked in.")

    return redirect("timekeeping")


@login_required
@require_POST
def employee_clock_out(request):
    employee = Employee.objects.filter(user=request.user).first()

    if employee is None:
        messages.error(request, "Your login is not linked to an employee.")
        return redirect("timekeeping")

    if open_tables_for(employee).exists():
        # Timekeeping shows the open tables in an error banner.
        return redirect("timekeeping")

    if clock_out(employee.pk):
        messages.success(request, "You have successfully clocked out.")
    else:
        messages.error(request, "You are not currently clocked in.")

    return redirect("timekeeping")
