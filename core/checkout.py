import logging
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import DatabaseError, transaction
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from .models import TableOrder
from .payment_permissions import authorize_payment
from .time_clock import is_clocked_in
from .views import NOT_CLOCKED_IN
from .payments import (
    get_checkout_quote,
    get_payment,
    record_payment,
    close_order,
)


logger = logging.getLogger(__name__)


def validate_payment_input(request):
    """Validate the submitted payment method and tip."""

    method = request.POST.get("payment_method", "")

    if method not in ("cash", "card"):
        raise ValueError("Select a valid payment method.")

    try:
        tip = Decimal(request.POST.get("tip_amount", "0") or "0")
    except InvalidOperation:
        raise ValueError("Enter a valid tip amount.")

    if not tip.is_finite():
        raise ValueError("Enter a valid tip amount.")

    if tip < 0:
        raise ValueError("Tip cannot be negative.")

    if tip > Decimal("99999999.99"):
        raise ValueError("Tip amount is too large.")

    if tip != tip.quantize(Decimal("0.01")):
        raise ValueError("Tip cannot contain fractions of a cent.")

    return method, tip.quantize(Decimal("0.01"))


def finish_paid_order(request, order):
    """Attempt to close an order that has already been paid."""

    try:
        close_order(order.pk)

    except (DatabaseError, RuntimeError):
        logger.exception(
            "Failed to close paid order %s", order.pk
        )

        try:
            order.refresh_from_db()
        except DatabaseError:
            logger.exception(
                "Could not verify order %s status", order.pk
            )
            messages.warning(
                request,
                "Payment is saved, but the order status could not "
                "be verified. Do not record another payment."
            )
            return redirect("order_detail", pk=order.pk)

        if order.status == TableOrder.Status.CLOSED:
            messages.success(request, "Order closed successfully.")
        else:
            messages.warning(
                request,
                "Payment is saved, but the order could not be closed. "
                "Retry closing the order. Do not record another payment."
            )

        return redirect("order_detail", pk=order.pk)

    messages.success(
        request,
        "Payment recorded and order closed successfully."
    )

    return redirect("order_detail", pk=order.pk)


@transaction.non_atomic_requests
@login_required
@require_POST
def submit_payment(request, pk):
    order = get_object_or_404(TableOrder, pk=pk)
    employee = authorize_payment(request.user, order)

    if order.status == TableOrder.Status.CLOSED:
        messages.info(request, "This order is already closed.")
        return redirect("order_detail", pk=pk)

    if not is_clocked_in(employee.pk):
        messages.error(request, NOT_CLOCKED_IN)
        return redirect("order_detail", pk=pk)

    try:
        if get_payment(pk) is not None:
            messages.info(
                request,
                "Payment already exists. Retry closing the order."
            )
            return redirect("order_detail", pk=pk)

        method, tip = validate_payment_input(request)
        quote = get_checkout_quote(pk)

        if quote is None or quote["subtotal"] <= 0:
            raise ValueError("Order must have a positive subtotal.")

        amount = quote[f"{method}_amount"]
        try:
            expected_amount = Decimal(
                request.POST.get(f"expected_{method}_amount", "")
            )
        except InvalidOperation:
            raise ValueError("Invalid payment total. Reopen checkout.")

        if not expected_amount.is_finite() or expected_amount != amount:
            raise ValueError(
                "The order total has changed. Review the updated total before recording payment."
            )

    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("order_detail", pk=pk)

    except DatabaseError:
        logger.exception("Checkout lookup failed for order %s", pk)
        messages.error(request, "Unable to verify checkout details.")
        return redirect("order_detail", pk=pk)

    try:
        record_payment(pk, method, amount, tip, employee.pk)

    except (DatabaseError, RuntimeError):
        logger.exception("Payment recording failed for order %s", pk)

        try:
            payment = get_payment(pk)
        except DatabaseError:
            messages.warning(
                request,
                "Payment status is unknown. Verify the payment "
                "before attempting another payment."
            )
            return redirect("order_detail", pk=pk)

        if payment is not None:
            messages.warning(
                request,
                "A payment exists. Verify the receipt and retry "
                "closing the order only."
            )
        else:
            messages.error(
                request,
                "No payment receipt was found. Review checkout details."
            )

        return redirect("order_detail", pk=pk)

    return finish_paid_order(request, order)


@transaction.non_atomic_requests
@login_required
@require_POST
def retry_close_order(request, pk):
    order = get_object_or_404(TableOrder, pk=pk)
    authorize_payment(request.user, order)

    if order.status == TableOrder.Status.CLOSED:
        messages.info(request, "This order is already closed.")
        return redirect("order_detail", pk=pk)

    try:
        payment = get_payment(pk)

    except DatabaseError:
        logger.exception(
            "Payment verification failed for order %s", pk
        )
        messages.error(
            request,
            "Unable to verify the payment. Please try again later."
        )
        return redirect("order_detail", pk=pk)

    if payment is None:
        messages.error(
            request,
            "An order cannot be closed without payment."
        )
        return redirect("order_detail", pk=pk)

    return finish_paid_order(request, order)