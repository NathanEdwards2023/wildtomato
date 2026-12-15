from django.urls import path
from django.contrib.auth.views import LogoutView
from . import views
from .order_notes import save_order_note
from .checkout import submit_payment, retry_close_order
from .owner_views import owner_dashboard
from .auth_views import RoleLoginView

urlpatterns = [
    path("tables/available/", views.available_tables, name="available_tables"),
    path("orders/<int:pk>/", views.order_detail, name="order_detail"),
    path("orders/<int:pk>/items/add/", views.add_items, name="add_items"),
    path("orders/<int:pk>/items/<int:line_item_id>/remove/", views.remove_item, name="remove_item"),
    path("orders/new/", views.create_order, name="create_order"),
    path("", views.home, name = "home"),
    path("orders/<int:pk>/note/", save_order_note, name="save_order_note"),
    path("login/", RoleLoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("timekeeping/", views.timekeeping, name="timekeeping"),
    path("clock-in/", views.employee_clock_in, name="clock_in"),
    path("clock-out/", views.employee_clock_out, name="clock_out"),
    path('menu/', views.full_menu, name='full_menu'),
    path("orders/history/", views.order_history, name="order_history"),
    path("orders/<int:pk>/payment/", submit_payment, name="submit_payment"),
    path("orders/<int:pk>/close/", retry_close_order, name="retry_close_order"),
    path("owner/dashboard/", owner_dashboard, name="owner_dashboard"),
    path("manager/reporting/", owner_dashboard, {"manager": True}, name="manager_reporting"),
]
