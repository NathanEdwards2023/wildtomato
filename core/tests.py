"""Story acceptance checks. Run: python manage.py test core.

Keep each story in its own labeled TestCase section. Within each section,
group setup/helpers, numbered acceptance criteria, and supporting checks.
"""
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import Group
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone
from .models import DiningTable, Employee, TableOrder


# ============================================================================
# GP557-22 / S2: Unique server login
# As a server, I want a unique login so I only see my own data.
# Verification subtask: GP557-53
# ============================================================================
# These tests check who can see which pages, not pay or bills, so the
# helpers that read SQL-only tables, views and procedures return empty answers.
@patch.multiple(
    "core.views",
    get_recent_pay=lambda employee_id: None,
    get_payment=lambda order_number: None,
    get_order_lines=lambda order_number: [],
    get_removed_items=lambda order_number: [],
    get_subtotals=lambda order_number: (0, 0),
    get_order_total=lambda order_number: 0,
)
class ServerLoginTests(TestCase):
    # --- Setup and helpers: isolated tables, two servers, and their orders ---
    password = "Test-only-Login-578!"

    @classmethod
    def setUpClass(cls):
        # SQL owns these unmanaged models in production. Create only the
        # mappings required by these tests in Django's separate test database.
        with connection.schema_editor() as editor:
            for model in (Employee, DiningTable, TableOrder):
                editor.create_model(model)
        # The pages check whether the server is clocked in, which reads clock_time.
        with connection.cursor() as cursor:
            cursor.execute(
                "CREATE TABLE clock_time (shift_id INT AUTO_INCREMENT PRIMARY KEY,"
                " employee_id INT NOT NULL, clock_in DATETIME NOT NULL, clock_out DATETIME NULL)"
            )
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        with connection.cursor() as cursor:
            cursor.execute("DROP TABLE clock_time")
        with connection.schema_editor() as editor:
            for model in (TableOrder, DiningTable, Employee):
                editor.delete_model(model)

    @classmethod
    def setUpTestData(cls):
        cls.server = get_user_model().objects.create_user(username="server_a", password=cls.password)
        cls.other = get_user_model().objects.create_user(username="server_b", password=cls.password)
        cls.orders = []
        for i, user in enumerate((cls.server, cls.other)):
            employee = Employee.objects.create(id=101+i, user=user, first_name=user.username,
                last_name="Example", hourly_rate=15, role="server")
            table = DiningTable.objects.create(name=f"Private table {i}", seats=4)
            cls.orders.append(TableOrder.objects.create(employee=employee, table=table,
                order_time=timezone.now()))

    def login(self, username="server_a", password=None, **extra):
        return self.client.post(reverse("login"), {"username": username,
            "password": self.password if password is None else password, **extra})

    # --- Acceptance criterion 1: servers see only their assigned orders ---
    # Check both dashboard results and direct access to another server's URL.
    def test_valid_login_and_order_isolation_for_both_servers(self):
        for i, user in enumerate((self.server, self.other)):
            self.client.logout()
            self.assertRedirects(self.login(username=user.username), reverse("timekeeping"))
            response = self.client.get(reverse("home"))
            self.assertContains(response, f"Private table {i}")
            self.assertNotContains(response, f"Private table {1-i}")
            self.assertEqual(self.client.get(reverse("order_detail", args=[self.orders[i].pk])).status_code, 200)
            self.assertEqual(self.client.get(reverse("order_detail", args=[self.orders[1-i].pk])).status_code, 404)

    # --- Acceptance criterion 2: wrong credentials show an error and no data ---
    def test_wrong_or_missing_credentials_show_error_without_data(self):
        for username, password in [("server_a", "wrong"), ("unknown", self.password), ("", ""), ("server_a", "")]:
            response = self.login(username=username, password=password)
            self.assertContains(response, "Your username or password is incorrect")
            self.assertNotContains(response, "Private table")
            self.assertNotIn("_auth_user_id", self.client.session)
            self.assertEqual(self.client.get(reverse("home")).status_code, 302)

    # --- Acceptance criterion 3: SQL-like input cannot expose or change data ---
    # Try each visible login field and compare application records afterward.
    def test_sql_injection_is_plain_input_and_changes_no_application_data(self):
        models = (get_user_model(), Employee, DiningTable, TableOrder)
        before = [list(model.objects.order_by("pk").values()) for model in models]
        for payload in ["' OR '1'='1", "'; DROP TABLE orders; --", "'; DROP TABLE orders; ?"]:
            for field in ("username", "password"):
                credentials = {"username": "server_a", "password": self.password}
                credentials[field] = payload
                response = self.client.post(reverse("login"), credentials)
                self.assertContains(response, "Your username or password is incorrect")
                self.assertNotContains(response, "Private table")
                self.assertNotContains(response, "Traceback")
                self.assertNotContains(response, "ProgrammingError")
                self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(before, [list(model.objects.order_by("pk").values()) for model in models])

    # --- Supporting security checks for GP557-22 ---

    # Redirects must stay local and cannot grant access to another server's order.
    def test_next_parameter_is_safe_and_cannot_bypass_ownership(self):
        self.assertRedirects(self.login(next="https://example.org/"), reverse("timekeeping"))
        self.client.logout()
        target = reverse("order_detail", args=[self.orders[1].pk])
        response = self.login(next=target)
        self.assertEqual(response.url, target)
        self.assertEqual(self.client.get(target).status_code, 404)

    # A login without an employee mapping must not inherit anyone else's orders.
    def test_unlinked_user_has_no_orders(self):
        user = get_user_model().objects.create_user(username="unlinked")
        self.client.force_login(user)
        self.assertContains(self.client.get(reverse("home")), "No active tables")
        self.assertEqual(self.client.get(reverse("order_detail", args=[self.orders[0].pk])).status_code, 404)

    # Login submissions require the CSRF token supplied by the form.
    def test_login_requires_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post(reverse("login"), {"username": "server_a", "password": self.password}).status_code, 403)
        client.get(reverse("login"))
        response = client.post(reverse("login"), {"username": "server_a", "password": self.password,
            "csrfmiddlewaretoken": client.cookies["csrftoken"].value})
        self.assertEqual(response.status_code, 302)

    # Disabled accounts cannot log in; logging out removes protected access.
    def test_inactive_login_and_logout(self):
        self.server.is_active = False
        self.server.save()
        self.assertContains(self.login(), "Your username or password is incorrect")
        self.server.is_active = True
        self.server.save()
        self.login()
        self.assertRedirects(self.client.get(reverse("login")), reverse("timekeeping"))
        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)
        self.assertRedirects(self.client.post(reverse("logout")), reverse("login"))
        for target in (reverse("home"), reverse("order_detail", args=[self.orders[0].pk])):
            self.assertEqual(self.client.get(target).status_code, 302)
# ============================================================================
# GP557-21 / S1: Owner login and sales dashboard
# As an owner, I want to log in so that I can see sales data.
# ============================================================

class OwnerLoginTests(TestCase):
    # --- Setup and helpers ---
    password = "Test-only-Owner-578!"

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        cls.owner = User.objects.create_user(
            username="test_owner",
            password=cls.password,
        )

        cls.server = User.objects.create_user(
            username="test_server",
            password=cls.password,
        )

        cls.manager = User.objects.create_user(
            username="test_manager",
            password=cls.password,
        )

        cls.owner.groups.add(Group.objects.get(name="Owner"))
        cls.server.groups.add(Group.objects.get(name="Server"))
        cls.manager.groups.add(Group.objects.get(name="Manager"))

    def login(self, username="test_owner", password=None, **extra):
        return self.client.post(
            reverse("login"),
            {
                "username": username,
                "password": self.password if password is None else password,
                **extra,
            },
        )

    def sample_sales(self, period="today"):
        from .sales import REPORTING_PERIODS

        return {
            "period": period,
            "period_label": REPORTING_PERIODS[period],
            "completed_orders": 2,
            "total_sales": Decimal("140.00"),
            "average_order_value": Decimal("70.00"),
            "total_card_fees": Decimal("4.20"),
            "total_tips": Decimal("25.00"),
            "total_collected": Decimal("169.20"),
            "cash_sales": Decimal("0.00"),
            "card_sales": Decimal("140.00"),
            "cash_orders": 0,
            "card_orders": 2,
        }

    # --- Acceptance criterion 1: owner login displays sales data ---

    @patch("core.owner_views.get_sales_summary")
    def test_owner_login_redirects_to_sales_dashboard(self, mock_sales):
        mock_sales.return_value = self.sample_sales()

        response = self.login()

        self.assertRedirects(
            response,
            reverse("owner_dashboard"),
            fetch_redirect_response=False,
        )

        response = self.client.get(reverse("owner_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "owner/dashboard.html")
        self.assertContains(response, "140.00")
        self.assertContains(response, "70.00")
        self.assertContains(response, "25.00")

        self.assertEqual(
            response.context["sales"]["completed_orders"],
            2,
        )

        mock_sales.assert_called_once_with("today")

    # --- Acceptance criterion 2: servers cannot access owner sales ---

    @patch("core.owner_views.get_sales_summary")
    def test_server_cannot_access_owner_dashboard(self, mock_sales):
        response = self.login(username="test_server")

        self.assertRedirects(
            response,
            reverse("timekeeping"),
            fetch_redirect_response=False,
        )

        response = self.client.get(reverse("owner_dashboard"))

        self.assertEqual(response.status_code, 403)
        mock_sales.assert_not_called()

    # --- Acceptance criterion 3: SQL-like input is safely rejected ---

    @patch("core.owner_views.get_sales_summary")
    def test_sql_injection_in_login_fields(self, mock_sales):
        User = get_user_model()

        before = list(User.objects.order_by("pk").values())

        payloads = [
            "' OR '1'='1",
            "'; DROP TABLE orders; --",
        ]

        for payload in payloads:
            for field in ("username", "password"):
                with self.subTest(payload=payload, field=field):
                    credentials = {
                        "username": "test_owner",
                        "password": self.password,
                    }

                    credentials[field] = payload

                    response = self.client.post(
                        reverse("login"),
                        credentials,
                    )

                    self.assertContains(
                        response,
                        "Your username or password is incorrect",
                    )

                    self.assertNotContains(response, "Traceback")
                    self.assertNotContains(response, "ProgrammingError")

                    self.assertNotIn(
                        "_auth_user_id",
                        self.client.session,
                    )

        self.assertEqual(
            before,
            list(User.objects.order_by("pk").values()),
        )

        mock_sales.assert_not_called()

    @patch("core.owner_views.get_sales_summary")
    def test_sql_injection_in_reporting_period(self, mock_sales):
        self.client.force_login(self.owner)

        payloads = [
            "' OR '1'='1",
            "'; DROP TABLE orders; --",
        ]

        for payload in payloads:
            with self.subTest(payload=payload):
                response = self.client.get(
                    reverse("owner_dashboard"),
                    {"period": payload},
                )

                self.assertContains(
                    response,
                    "Please select a valid reporting period.",
                    status_code=400,
                )

                self.assertIsNone(response.context["sales"])

                self.assertNotContains(
                    response,
                    "Traceback",
                    status_code=400,
                )

                self.assertNotContains(
                    response,
                    "ProgrammingError",
                    status_code=400,
                )

        mock_sales.assert_not_called()

    # --- Supporting security checks for GP557-21 ---

    @patch("core.owner_views.get_sales_summary")
    def test_manager_cannot_access_owner_dashboard(self, mock_sales):
        self.client.force_login(self.manager)

        response = self.client.get(reverse("owner_dashboard"))

        self.assertEqual(response.status_code, 403)
        mock_sales.assert_not_called()

    @patch("core.owner_views.get_sales_summary")
    def test_manager_can_access_reporting(self, mock_sales):
        mock_sales.return_value = {}
        self.client.force_login(self.manager)

        response = self.client.get(reverse("manager_reporting"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "MANAGER REPORTING")
        mock_sales.assert_called_once_with("today")

    @patch("core.owner_views.get_sales_summary")
    def test_manager_can_filter_reporting_period(self, mock_sales):
        mock_sales.return_value = {}
        self.client.force_login(self.manager)

        response = self.client.get(
            reverse("manager_reporting"),
            {"period": "7_days"},
        )

        self.assertEqual(response.status_code, 200)
        mock_sales.assert_called_once_with("7_days")

    @patch("core.owner_views.get_sales_summary")
    def test_server_cannot_access_manager_reporting(self, mock_sales):
        self.client.force_login(self.server)

        response = self.client.get(reverse("manager_reporting"))

        self.assertEqual(response.status_code, 403)
        mock_sales.assert_not_called()

    @patch("core.owner_views.get_sales_summary")
    def test_unauthenticated_access_requires_login(self, mock_sales):
        target = reverse("owner_dashboard")

        response = self.client.get(target)

        self.assertRedirects(
            response,
            f"{reverse('login')}?next={target}",
        )

        mock_sales.assert_not_called()

    @patch("core.owner_views.get_sales_summary")
    def test_owner_without_required_permission_is_denied(self, mock_sales):
        group = Group.objects.get(name="Owner")

        permission = group.permissions.get(
            codename="view_sales_data",
        )

        group.permissions.remove(permission)

        self.client.force_login(self.owner)

        response = self.client.get(reverse("owner_dashboard"))

        self.assertEqual(response.status_code, 403)
        mock_sales.assert_not_called()

    @patch("core.owner_views.get_sales_summary")
    def test_valid_reporting_periods(self, mock_sales):
        self.client.force_login(self.owner)

        for period in ("today", "7_days", "30_days", "all"):
            with self.subTest(period=period):
                mock_sales.reset_mock()
                mock_sales.return_value = self.sample_sales(period)

                response = self.client.get(
                    reverse("owner_dashboard"),
                    {"period": period},
                )

                self.assertEqual(response.status_code, 200)

                self.assertEqual(
                    response.context["sales"]["period"],
                    period,
                )

                self.assertEqual(
                    response.context["form"]["period"].value(),
                    period,
                )

                mock_sales.assert_called_once_with(period)

    @patch("core.owner_views.get_sales_summary")
    def test_next_parameter_cannot_bypass_authorization(self, mock_sales):
        target = reverse("owner_dashboard")

        response = self.login(
            username="test_server",
            next=target,
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, target)

        response = self.client.get(target)

        self.assertEqual(response.status_code, 403)
        mock_sales.assert_not_called()

    def test_external_redirect_is_rejected(self):
        response = self.login(next="https://example.org/")

        self.assertRedirects(
            response,
            reverse("owner_dashboard"),
            fetch_redirect_response=False,
        )

    @patch("core.owner_views.get_sales_summary")
    def test_logout_removes_owner_dashboard_access(self, mock_sales):
        self.client.force_login(self.owner)

        self.assertRedirects(
            self.client.post(reverse("logout")),
            reverse("login"),
        )

        response = self.client.get(reverse("owner_dashboard"))

        self.assertEqual(response.status_code, 302)
        mock_sales.assert_not_called()