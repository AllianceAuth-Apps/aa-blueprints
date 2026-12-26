"""Views for the library page."""

from typing import Any

from dj_datatables_view.base_datatable_view import BaseDatatableView

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.html import escape, format_html
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_POST
from eveuniverse.models import EveType

from allianceauth.authentication.decorators import permissions_required

from blueprints import __title__
from blueprints.app_settings import (
    BLUEPRINTS_DEFAULT_PAGE_LENGTH,
    BLUEPRINTS_LIST_ICON_OUTPUT_SIZE,
    BLUEPRINTS_PAGING_ENABLED,
)
from blueprints.models import Blueprint, Request


@login_required
@permissions_required("blueprints.basic_access")
def index(request: HttpRequest):
    """Render index view."""
    if request.user.has_perm("blueprints.manage_requests"):
        request_count = Request.objects.open_requests_total_count(request.user)
    else:
        request_count = None
    context = {
        "app_title": _(__title__),
        "page_title": _("Blueprints"),
        "data_tables_page_length": BLUEPRINTS_DEFAULT_PAGE_LENGTH,
        "data_tables_paging": BLUEPRINTS_PAGING_ENABLED,
        "request_count": request_count,
    }
    return render(request, "blueprints/index.html", context)


class BlueprintListJson(LoginRequiredMixin, PermissionRequiredMixin, BaseDatatableView):
    """View for creating a list view of blueprints for datatables."""

    permission_required = "blueprints.basic_access"

    # The model we're going to show
    model = Blueprint

    # define the columns that will be returned
    columns = [
        "eve_type_icon",
        "eve_type",
        "quantity",
        "owner",
        "material_efficiency",
        "time_efficiency",
        "is_original",
        "runs",
        "pk",
        "location",
        "is_in_use",
        "can_be_requested",
    ]

    # define column names that will be used in sorting
    # order is important and should be same as order of columns
    # displayed by datatables. For non sortable columns use empty
    # value like ''
    order_columns = [
        "eve_type_icon",
        ["eve_type__name", "pk"],
        "",
        ["owner_name", "pk"],
        "material_efficiency",
        "time_efficiency",
        ["is_bpo", "pk"],
        "runs",
        "pk",
        ["location_name", "pk"],
        "industryjob",
        "",
    ]

    # set max limit of records returned, this is used to protect our site if someone tries to attack our site
    # and make it return huge amount of data
    max_display_length = 500

    def __init__(self, **kwargs: Any) -> None:
        """Initialize the view."""
        super().__init__(**kwargs)
        self._user_has_location_permission = None
        self._user_has_request_permission = None

    def initialize(self, *args, **kwargs):
        """Remember the permissions of the user."""
        super().initialize(*args, **kwargs)
        self._user_has_location_permission = self.request.user.has_perm(
            "blueprints.view_blueprint_locations"
        )
        self._user_has_request_permission = self.request.user.has_perm(
            "blueprints.request_blueprints"
        )

    def get_initial_queryset(self):
        """Return queryset used as base for further sorting/filtering

        these are simply objects displayed in datatable
        You should not filter data returned here by any filter values entered by user. This is because
        we need some base queryset to count total number of records.
        """
        return Blueprint.objects.user_has_access(
            self.request.user
        ).annotate_location_name()

    def get_order_columns(self):
        """Return the columns used for sorting."""
        if self._user_has_location_permission:
            return self.order_columns
        # The order would show which blueprints are stored together
        by_type, by_location = self.order_columns[1], self.order_columns[9]
        return [
            by_type if column == by_location else column
            for column in self.order_columns
        ]

    def filter_queryset(self, qs):
        """Apply the column filters and the search."""

        def apply_search_filter(qs, column_num, field):
            my_filter = self.request.GET.get(
                f"columns[{column_num}][search][value]", None
            )
            if my_filter:
                if self.request.GET.get(f"columns[{column_num}][search][regex]", False):
                    kwargs = {f"{field}__iregex": my_filter}
                else:
                    kwargs = {f"{field}__istartswith": my_filter}
                return qs.filter(**kwargs)
            return qs

        qs = qs.annotate_is_bpo().annotate_in_use().annotate_owner_name()
        if self._user_has_location_permission:
            qs = apply_search_filter(qs, 9, "location_name")
        if self._user_has_request_permission:
            qs = qs.annotate_can_be_requested()
            qs = apply_search_filter(qs, 11, "can_be_requested")
        qs = apply_search_filter(qs, 3, "owner_name")
        qs = apply_search_filter(qs, 4, "material_efficiency")
        qs = apply_search_filter(qs, 5, "time_efficiency")
        qs = apply_search_filter(qs, 6, "is_bpo")
        qs = apply_search_filter(qs, 10, "in_use")

        search = self.request.GET.get("search[value]", None)
        if search:
            qs = qs.filter(eve_type__name__icontains=search)

        return qs

    def render_column(self, row, column):
        """Return the rendered value of a column."""
        # The browser sends the column names, so others must not be rendered,
        # as they could expose data the user has no permission for
        if column not in self.columns:
            return ""

        if column == "eve_type_icon":
            variant = EveType.IconVariant.BPC if row.runs else EveType.IconVariant.BPO
            return format_html(
                '<img src="{}" width="{}" height="{}">',
                row.eve_type.icon_url(size=64, variant=variant),
                BLUEPRINTS_LIST_ICON_OUTPUT_SIZE,
                BLUEPRINTS_LIST_ICON_OUTPUT_SIZE,
            )

        if column == "location":
            if self._user_has_location_permission:
                return escape(row.location_name)
            return _("(Unknown)")

        if column == "is_in_use":
            return row.has_industryjob()

        if column == "can_be_requested":
            return row.can_be_requested if self._user_has_request_permission else ""

        if column == "is_original":
            return "Yes" if row.is_original else "No"

        if column == "owner":
            if row.owner.corporation:
                return {
                    "display": format_html(
                        "<span class='fas fa-briefcase'></span>&nbsp;{}",
                        row.owner.corporation.corporation_name,
                    ),
                    "sort": row.owner.corporation.corporation_name,
                }
            return {
                "display": format_html(
                    "<span class='fas fa-user'></span>&nbsp;{}",
                    row.owner.character.character.character_name,
                ),
                "sort": row.owner.character.character.character_name,
            }

        return super().render_column(row, column)


def _filter_options(user: User, blueprints: QuerySet[Blueprint], column: str):
    """Return the options for filtering blueprints by the given column."""
    match column:
        case "location" if user.has_perm("blueprints.view_blueprint_locations"):
            return blueprints.annotate_location_name().values_list(
                "location_name", flat=True
            )
        case "can_be_requested" if user.has_perm("blueprints.request_blueprints"):
            return blueprints.annotate_can_be_requested().values_list(
                "can_be_requested", flat=True
            )
        case "location" | "can_be_requested":
            return []
        case "material_efficiency" | "time_efficiency":
            return blueprints.values_list(column, flat=True)
        case "owner":
            return blueprints.annotate_owner_name().values_list("owner_name", flat=True)
        case "is_original":
            return blueprints.annotate_is_bpo().values_list("is_bpo", flat=True)
        case "is_in_use":
            return blueprints.annotate_in_use().values_list("in_use", flat=True)
        case _:
            return [f"** ERROR: Invalid column name '{column}' **"]


@permissions_required("blueprints.basic_access")
def list_blueprints_ffd(request: HttpRequest) -> JsonResponse:
    """Render view for filterDropDown endpoint to enable
    server-side processing for blueprints list.
    """
    columns = request.GET.get("columns")
    if not columns:
        return JsonResponse({}, safe=False)

    blueprints = Blueprint.objects.user_has_access(request.user)
    # filterDropDown inserts the options as HTML
    result = {
        column: [
            escape(option) if isinstance(option, str) else option
            for option in sorted(set(_filter_options(request.user, blueprints, column)))
        ]
        for column in columns.split(",")
    }
    return JsonResponse(result, safe=False)


def _convert_blueprint_for_template(
    blueprint: Blueprint, user: User, include_details: bool = False
) -> dict:
    """Convert a blueprint for use in a template."""
    variant = EveType.IconVariant.BPC if blueprint.runs else EveType.IconVariant.BPO
    icon = format_html(
        '<img src="{}" width="{}" height="{}">',
        blueprint.eve_type.icon_url(size=64, variant=variant),
        BLUEPRINTS_LIST_ICON_OUTPUT_SIZE,
        BLUEPRINTS_LIST_ICON_OUTPUT_SIZE,
    )
    runs = "" if not blueprint.runs or blueprint.runs == -1 else blueprint.runs
    original = "✓" if not blueprint.runs or blueprint.runs == -1 else ""
    filter_is_original = (
        _("Yes") if not blueprint.runs or blueprint.runs == -1 else _("No")
    )
    if blueprint.owner.corporation:
        owner_type = "corporation"
    else:
        owner_type = "character"

    if user.has_perm("blueprints.view_blueprint_locations"):
        location_name = blueprint.location.full_qualified_name()
        location_detail = blueprint.location_flag_obj.label
    else:
        location_name = location_detail = _("(no access)")
    summary = {
        "icn": icon,
        "qty": blueprint.quantity,
        "pk": blueprint.pk,
        "nme": blueprint.eve_type.name,
        "loc": location_name,
        "lfg": location_detail,
        "me": blueprint.material_efficiency,
        "te": blueprint.time_efficiency,
        "og": original,
        "iog": filter_is_original,
        "rns": runs,
        "on": blueprint.owner.name,
        "ot": owner_type,
        "use": blueprint.has_industryjob(),
    }
    if include_details:
        if blueprint.has_industryjob() and user.has_perm(
            "blueprints.view_industry_jobs"
        ):
            job = {
                "activity": blueprint.industryjob.get_activity_display(),
                "installer": blueprint.industryjob.installer.character_name,
                "runs": blueprint.industryjob.runs,
                "start_date": blueprint.industryjob.start_date,
                "end_date": blueprint.industryjob.end_date,
            }
            summary.update({"job": job})
        summary.update({"is_requestable": blueprint.is_requestable})
    return summary


@login_required
@permissions_required("blueprints.basic_access")
def view_blueprint_modal(request: HttpRequest):
    """Render modal view for a blueprint."""
    blueprint = get_object_or_404(
        Blueprint.objects.user_has_access(request.user),
        pk=request.GET.get("blueprint_id"),
    )
    context = {
        "blueprint": _convert_blueprint_for_template(
            blueprint, request.user, include_details=True
        )
    }
    return render(request, "blueprints/modals/view_blueprint_content.html", context)


@login_required
@permissions_required("blueprints.request_blueprints")
@require_POST
def create_request(request: HttpRequest):
    """Render view to create a blueprint request."""
    requested = get_object_or_404(
        Blueprint.objects.user_has_access(request.user), pk=request.POST.get("pk")
    )
    if not requested.is_requestable:
        return HttpResponseBadRequest("Blueprint can not be requested")
    runs_field = forms.IntegerField(
        required=False, min_value=1, max_value=2_147_483_647
    )
    try:
        runs = runs_field.clean(request.POST.get("runs"))
    except ValidationError:
        return HttpResponseBadRequest("Invalid runs")
    user = request.user
    user_request = Request.objects.create(
        blueprint=requested,
        requesting_user=user,
        status=Request.STATUS_OPEN,
        runs=runs,
    )
    user_request.notify_new_request()
    messages.info(
        request,
        _("A copy of %(blueprint)s has been requested.")
        % {"blueprint": requested.eve_type.name},
    )
    return redirect("blueprints:index")
