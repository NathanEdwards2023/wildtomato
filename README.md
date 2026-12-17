# Wild Tomato

Wild Tomato is a Django and MySQL restaurant app. Staff can clock in, assign tables, take orders, record payments, and review closed orders.

## Requirements

- Python 3.12 through 3.14
- MySQL 8 with enforced CHECK constraints (8.0.16 or newer)
- MySQL Workbench or another SQL client, plus the team's shared database scripts

Python dependencies, including Django 6.0.10, are pinned in `requirements.txt`.

## Local setup (Windows PowerShell)

Run commands from the folder containing `manage.py`.

### 1. Prepare the virtual environment

Skip the first command if `.venv` already exists.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

If activation is unavailable, use `.\.venv\Scripts\python.exe` instead of `python` in the remaining commands.

### 2. Configure MySQL

If `.env` does not already exist, copy the template:

```powershell
Copy-Item .env.example .env
```

Edit `.env` with your local MySQL login:

```dotenv
MYSQL_DATABASE=WildTomatoDB
MYSQL_USER=root
MYSQL_PASSWORD="your MySQL password"
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
```

Use your actual MySQL username if it differs from `root`. Django reads `.env` automatically. Git ignores `.env`. Keep `.env.example` free of passwords so it can be shared.

### 3. Set up the restaurant database

The team's final `Group_4_Database_Script.sql` includes the restaurant tables, checkout procedures, triggers, totals view, and payroll procedure. No separate checkout upgrade is needed for a fresh install.

**New installation**

1. Connect to a MySQL server that does not already have a `WildTomatoDB` schema. In Workbench, open `Group_4_Database_Script.sql` and execute the entire file. Leave section 6 commented out for now.
2. Open `Group_4_Sample_Data.sql` and execute it the same way. Its dates are based on the day you load it, so today has open orders and clocked-in employees.
3. Confirm `MYSQL_DATABASE=WildTomatoDB` in `.env`. From the folder containing `manage.py`, run `python manage.py migrate` in PowerShell. This creates Django's login, admin, and session tables, sets up role groups, and creates the demo logins in step 4. Run it after the sample data: the logins are only made once their employees exist. If you ran it earlier, run it again; it is safe to repeat.
4. To enforce the employee-to-login link, select `WildTomatoDB` in Workbench and run only the following statement from section 6 after migrations. The script leaves it commented out because `auth_user` must exist first.

   ```sql
   ALTER TABLE employee
     ADD CONSTRAINT fk_employee_auth_user
       FOREIGN KEY (user_id)
       REFERENCES auth_user (id)
       ON DELETE SET NULL
       ON UPDATE NO ACTION;
   ```

**Existing installation**

Do not rerun the full creation script over an existing database. Run `python manage.py migrate` for Django changes and compare your restaurant schema with the final script before applying any missing SQL changes. Django migrations do not update the unmanaged restaurant tables or install stored procedures.

### 4. Accounts and roles

`migrate` creates these logins for employees in the sample data, already linked to their employee records and in the right group:

| Username | Password | Role |
| --- | --- | --- |
| `daniel` | `tomato123` | Manager (also a Django superuser, so it can open [Django admin](http://127.0.0.1:8000/admin/)) |
| `maya` | `tomato123` | Server |

To give another employee a login:

1. Sign in to [Django admin](http://127.0.0.1:8000/admin/) as `daniel` and create the login. The website login is separate from the MySQL connection credentials.
2. In MySQL, link the correct employee record by setting `employee.user_id` to that login's `auth_user.id`. The employee's own `id` can be different. Confirm the employee is active.
3. In Django admin, open **Users**, select the login, assign the group matching the employee role, and save.

| Employee role | Django group | Orders the user can check out |
| --- | --- | --- |
| `server` | Server | Their own orders |
| `manager` | Manager | Any server's orders |
| `owner` | Owner | Any server's orders |

Each group grants `core.take_payments`. Superusers bypass group checks but still need a linked active employee for payment attribution. Accounts, group memberships, and restaurant data belong to each database and are not shared by pushing code.

### 5. Run the website

```powershell
python manage.py runserver
```

Open [Wild Tomato](http://127.0.0.1:8000/) and sign in. The development settings enable `DEBUG`. To try a full order, the database needs a dining table and at least one available menu item with a category and a positive price.

## Using the dashboard

- **Active Tables** (`/`) shows open orders and the employee time clock. Servers see their own tables. Authorized managers, owners, and superusers can see all open orders.
- **Open Tables** (`/tables/available/`) lets a server claim a table. Assigning it creates an empty active order. Superusers can assign tables to other employees.
- **Menu** (`/menu/`) lists menu items by category.
- **Order details** lets the assigned server add or remove items, enter special requests, and edit the order note before payment. Paid and closed orders are read-only for item and note changes.
- **Checkout** records cash or a completed card transaction, including any tip. The app does not charge cards. It attempts to close the order and release the table automatically. If the payment is saved but closure fails, choose **Retry closing order** without collecting payment again.
- **History** (`/orders/history/`) shows closed orders by **opening date**, defaulting to the database's current day. For an order opened yesterday and paid today, select yesterday. Click an order number to see its details.

## Troubleshooting

- **MySQL access denied with `using password: NO`** — Check that `.env` is beside `manage.py`, that `MYSQL_PASSWORD` is populated, and restart the server.
- **Missing checkout button** — Check the employee link, active status, matching group, payment permission, and order ownership. A paid order cannot accept another payment.
- **Missing table or procedure** — Verify the selected database and the objects defined in `Group_4_Database_Script.sql`. A successful Django system check does not verify every SQL routine.

## Project layout

| Location | Responsibility |
| --- | --- |
| [config/settings.py](config/settings.py) | Django settings and MySQL connection |
| [core/urls.py](core/urls.py) and [core/views.py](core/views.py) | Routes, dashboards, order actions, and history |
| [core/models.py](core/models.py) and [core/special_requests.py](core/special_requests.py) | Shared table mappings and order queries |
| [core/roles.py](core/roles.py) and [core/apps.py](core/apps.py) | Role permissions and group setup after migrations |
| [core/payment_permissions.py](core/payment_permissions.py) | Checkout authorization and order visibility |
| [core/checkout.py](core/checkout.py) and [core/payments.py](core/payments.py) | Payment validation, receipts, and closure |
| [core/time_clock.py](core/time_clock.py) | Clock-in and clock-out queries |
| [core/templates/](core/templates/) | Login, server, and management templates |
| [core/static/core/](core/static/core/) | Stylesheets and JavaScript |
