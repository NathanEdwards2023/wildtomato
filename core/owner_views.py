
from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .roles import OWNER, has_role
from .sales import REPORTING_PERIODS, get_sales_summary


class SalesPeriodForm(forms.Form):
    period = forms.ChoiceField(
        choices=list(REPORTING_PERIODS.items()),
        initial="today",
        label="Reporting period",
    )


@login_required
@never_cache
@require_GET
def owner_dashboard(request):
    """Display sales data to authorized owners."""

    if not (
        has_role(request.user, OWNER)
        and request.user.has_perm("core.access_owner_dashboard")
        and request.user.has_perm("core.view_sales_data")
    ):
        raise PermissionDenied(
            "You do not have permission to access the owner dashboard."
        )

    form = SalesPeriodForm(
        request.GET if request.GET else None
    )

    period = "today"

    if form.is_bound:
        if not form.is_valid():
            return render(
                request,
                "owner/dashboard.html",
                {
                    "form": form,
                    "sales": None,
                },
                status=400,
            )

        period = form.cleaned_data["period"]

    sales = get_sales_summary(period)

    return render(
        request,
        "owner/dashboard.html",
        {
            "form": form,
            "sales": sales,
        },
    )
