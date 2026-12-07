from django.db import connection
from .models import TableOrder


def get_checkout_quote(order_number):
    """Return the cash and card totals before tip."""

    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT subtotal,
                   card_fee_for(subtotal, 1),
                   subtotal + card_fee_for(subtotal, 1)
            FROM v_order_totals
            WHERE number = %s
            """,
            [order_number],
        )

        row = cursor.fetchone()

    if row is None:
        return None

    return {
        "subtotal": row[0],
        "cash_amount": row[0],
        "card_fee": row[1],
        "card_amount": row[2],
    }

def get_payment(order_number):
    """Return the existing payment receipt, if one exists."""

    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT payment_id,
                   order_number,
                   method,
                   amount,
                   tip_amount,
                   paid_at,
                   recorded_by
            FROM payment
            WHERE order_number = %s
            """,
            [order_number],
        )

        row = cursor.fetchone()

    if row is None:
        return None

    return {
        "payment_id": row[0],
        "order_number": row[1],
        "method": row[2],
        "amount": row[3],
        "tip_amount": row[4],
        "paid_at": row[5],
        "recorded_by": row[6],
    }

def record_payment(order_number, method, amount, tip, employee_id):
    """Record a payment using the V5 stored procedure."""

    if connection.in_atomic_block or not connection.get_autocommit():
        raise RuntimeError(
            "record_payment must run outside a transaction."
        )

    with connection.cursor() as cursor:
        cursor.execute(
            "CALL record_payment(%s, %s, %s, %s, %s)",
            [order_number, method, amount, tip, employee_id],
        )

        row = cursor.fetchone()

        # Consume all remaining result sets.
        while cursor.nextset():
            if cursor.description is not None:
                cursor.fetchall()

    if row is None:
        raise RuntimeError("No payment ID was returned.")

    return row[0]

def close_order(order_number):
    """Close a paid order using the V5 stored procedure."""

    if connection.in_atomic_block or not connection.get_autocommit():
        raise RuntimeError(
            "close_order must run outside a transaction."
        )

    with connection.cursor() as cursor:
        cursor.execute(
            "CALL close_order(%s)",
            [order_number],
        )

        if cursor.description is not None:
            cursor.fetchall()

        while cursor.nextset():
            if cursor.description is not None:
                cursor.fetchall()

def can_edit_order(order):
    """Only open orders without a payment can be edited."""

    if order.status != TableOrder.Status.OPEN:
        return False

    return get_payment(order.pk) is None
