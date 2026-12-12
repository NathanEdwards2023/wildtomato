from decimal import Decimal, ROUND_HALF_UP

from django.db import connection


REPORTING_PERIODS = {
    "today": "Today",
    "7_days": "Last 7 days",
    "30_days": "Last 30 days",
    "all": "All time",
}


def get_sales_summary(period="all"):
    """Return sales metrics for paid, closed orders."""

    if period not in REPORTING_PERIODS:
        raise ValueError("Invalid reporting period.")

    query = """
        SELECT
            COUNT(*),
            COALESCE(SUM(v.subtotal), 0),
            COALESCE(SUM(v.card_fee), 0),
            COALESCE(SUM(p.tip_amount), 0),
            COALESCE(SUM(p.amount + p.tip_amount), 0),
            COALESCE(SUM(
                CASE WHEN p.method = 'cash'
                THEN v.subtotal ELSE 0 END
            ), 0),
            COALESCE(SUM(
                CASE WHEN p.method = 'card'
                THEN v.subtotal ELSE 0 END
            ), 0),
            COUNT(CASE WHEN p.method = 'cash' THEN 1 END),
            COUNT(CASE WHEN p.method = 'card' THEN 1 END)
        FROM payment p
        JOIN v_order_totals v
            ON v.number = p.order_number
        WHERE v.status = %s
    """

    params = ["closed"]

    if period == "today":
        query += """
            AND v.order_time >= CURDATE()
            AND v.order_time < CURDATE() + INTERVAL 1 DAY
        """
    elif period in ("7_days", "30_days"):
        days = 6 if period == "7_days" else 29

        query += """
            AND v.order_time >=
                DATE_SUB(CURDATE(), INTERVAL %s DAY)
            AND v.order_time < CURDATE() + INTERVAL 1 DAY
        """

        params.append(days)

    with connection.cursor() as cursor:
        cursor.execute(query, params)
        row = cursor.fetchone()

    (
        completed_orders,
        total_sales,
        total_card_fees,
        total_tips,
        total_collected,
        cash_sales,
        card_sales,
        cash_orders,
        card_orders,
    ) = row

    average_order_value = (
        (total_sales / completed_orders).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP,
        )
        if completed_orders
        else Decimal("0.00")
    )

    return {
        "period": period,
        "period_label": REPORTING_PERIODS[period],
        "completed_orders": completed_orders,
        "total_sales": total_sales,
        "average_order_value": average_order_value,
        "total_card_fees": total_card_fees,
        "total_tips": total_tips,
        "total_collected": total_collected,
        "cash_sales": cash_sales,
        "card_sales": card_sales,
        "cash_orders": cash_orders,
        "card_orders": card_orders,
    }
