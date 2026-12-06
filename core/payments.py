"""GP557-34: use the shared database's payment table and procedure."""
from django.db import connection


def get_payment(order_number):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT p.method, p.amount, p.tip_amount, p.paid_at, "
            "CONCAT(e.first_name, ' ', e.last_name) AS recorded_by "
            "FROM payment p JOIN employee e ON e.id = p.recorded_by "
            "WHERE p.order_number = %s", [order_number],
        )
        row = cursor.fetchone()
        return dict(zip([col[0] for col in cursor.description], row)) if row else None


def payment_amounts(order_number):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT subtotal, subtotal + card_fee_for(subtotal, 1) "
            "FROM v_order_totals WHERE number = %s", [order_number],
        )
        cash, card = cursor.fetchone()
        return {"cash": cash, "card": card}


def record_payment(order_number, method, amount, tip, employee_id):
    # This procedure owns its transaction; do not wrap it in transaction.atomic().
    with connection.cursor() as cursor:
        cursor.execute("CALL record_payment(%s, %s, %s, %s, %s)",
                       [order_number, method, amount, tip, employee_id])
        while cursor.nextset():
            pass


def close_paid_order(order_number):
    """GP557-38: the procedure locks the order and verifies full payment."""
    # The procedure commits its own transaction.
    with connection.cursor() as cursor:
        cursor.execute("CALL close_order(%s)", [order_number])
        while cursor.nextset():
            pass
