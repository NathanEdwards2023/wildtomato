from django.contrib.auth.views import LoginView
from django.urls import reverse

from .roles import OWNER, has_role


class RoleLoginView(LoginView):
    """Redirect authenticated users to their appropriate dashboard."""

    template_name = "accounts/login.html"
    redirect_authenticated_user = True

    def get_default_redirect_url(self):
        user = self.request.user

        if (
            has_role(user, OWNER)
            and user.has_perm("core.access_owner_dashboard")
            and user.has_perm("core.view_sales_data")
        ):
            return reverse("owner_dashboard")

        return super().get_default_redirect_url()
