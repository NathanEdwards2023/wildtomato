from django.db import connection, transaction, IntegrityError


def get_today_clock_record(employee_id):
    """Get this employee's latest clock record for today."""
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT DATE(clock_in), clock_in, clock_out
            FROM clock_time
            WHERE DATE(clock_in) = CURDATE()
              AND employee_id = %s
            ORDER BY clock_in DESC
            LIMIT 1
            """,
            [employee_id],
        )
        row = cursor.fetchone()

    if row is None:
        return None

    return {
        "day": row[0],
        "start": row[1],
        "end": row[2],
    }


def clock_in(employee_id):
    """Start a new shift. Several shifts per day are allowed, but only one can be open."""
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id
                FROM employee
                WHERE id = %s
                FOR UPDATE
                """,
                [employee_id],
            )

            cursor.execute(
                """
                SELECT shift_id
                FROM clock_time
                WHERE employee_id = %s
                  AND DATE(clock_in) = CURDATE()
                  AND clock_out IS NULL
                LIMIT 1
                FOR UPDATE
                """,
                [employee_id],
            )

            if cursor.fetchone() is not None:
                raise IntegrityError("This employee is already clocked in.")

            cursor.execute(
                """
                INSERT INTO clock_time (employee_id, clock_in)
                VALUES (%s, CURRENT_TIMESTAMP)
                """,
                [employee_id],
            )


def clock_out(employee_id):
    """Save the clock-out timestamp for an active clock record."""
    with connection.cursor() as cursor:
        cursor.execute(
            """
            UPDATE clock_time
            SET clock_out = CURRENT_TIMESTAMP
            WHERE DATE(clock_in) = CURDATE()
              AND employee_id = %s
              AND clock_out IS NULL
            ORDER BY clock_in DESC
            LIMIT 1
            """,
            [employee_id],
        )
        return cursor.rowcount == 1


def clocked_in_employee_ids():
    """IDs of employees with a shift started today and not yet clocked out."""
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT DISTINCT employee_id
            FROM clock_time
            WHERE DATE(clock_in) = CURDATE()
              AND clock_out IS NULL
            """
        )
        return {row[0] for row in cursor.fetchall()}


def is_clocked_in(employee_id):
    """True if the employee has a shift started today and not yet clocked out."""
    record = get_today_clock_record(employee_id)
    return record is not None and record["end"] is None


def get_recent_pay(employee_id):
    """Hours and pay for the last 14 days (today included), from the employee_pay procedure."""
    with connection.cursor() as cursor:
        # Take the dates from MySQL so they match the clock records.
        cursor.execute("SELECT CURDATE() - INTERVAL 13 DAY, CURDATE()")
        start, end = cursor.fetchone()
        cursor.callproc("employee_pay", [employee_id, start, end])
        first_name, last_name, hours, pay = cursor.fetchone()

    return {"start": start, "end": end, "hours": hours, "pay": pay}
