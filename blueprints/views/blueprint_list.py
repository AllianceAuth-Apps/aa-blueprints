"""Views for rending blueprint lists for Blueprints."""

from typing import Any

from dj_datatables_view.base_datatable_view import BaseDatatableView

from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.http import HttpRequest, JsonResponse
from django.utils.html import escape, format_html
from django.utils.translation import gettext_lazy
from eveuniverse.models import EveType

from allianceauth.authentication.decorators import permissions_required
from allianceauth.services.hooks import get_extension_logger

from blueprints.app_settings import BLUEPRINTS_LIST_ICON_OUTPUT_SIZE
from blueprints.models import Blueprint

logger = get_extension_logger(__name__)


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

        qs = qs.annotate_is_bpo().annotate_owner_name()
        if self._user_has_location_permission:
            qs = apply_search_filter(qs, 9, "location_name")
        if self._user_has_request_permission:
            qs = qs.annotate_can_be_requested()
            qs = apply_search_filter(qs, 11, "can_be_requested")
        qs = apply_search_filter(qs, 3, "owner_name")
        qs = apply_search_filter(qs, 4, "material_efficiency")
        qs = apply_search_filter(qs, 5, "time_efficiency")
        qs = apply_search_filter(qs, 6, "is_bpo")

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
            return gettext_lazy("(Unknown)")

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


@permissions_required("blueprints.basic_access")
def list_blueprints_ffd(request: HttpRequest) -> JsonResponse:
    """Render view for filterDropDown endpoint to enable
    server-side processing for blueprints list.
    """
    columns = request.GET.get("columns")
    if not columns:
        return JsonResponse({}, safe=False)

    blueprint_query = Blueprint.objects.user_has_access(
        request.user
    ).annotate_owner_name()
    result = {}
    for column in columns.split(","):
        match column:
            case "location":
                if request.user.has_perm("blueprints.view_blueprint_locations"):
                    options = blueprint_query.annotate_location_name().values_list(
                        "location_name", flat=True
                    )
                else:
                    options = []
            case "material_efficiency" | "time_efficiency":
                options = blueprint_query.values_list(column, flat=True)
            case "owner":
                options = blueprint_query.values_list("owner_name", flat=True)
            case "is_original":
                options = (
                    "yes" if runs is None else "no"
                    for runs in blueprint_query.values_list("runs", flat=True)
                )
            case "can_be_requested":
                if request.user.has_perm("blueprints.request_blueprints"):
                    options = blueprint_query.annotate_can_be_requested().values_list(
                        "can_be_requested", flat=True
                    )
                else:
                    options = []
            case _:
                options = [f"** ERROR: Invalid column name '{column}' **"]

        # filterDropDown inserts the options as HTML
        result[column] = [
            escape(option) if isinstance(option, str) else option
            for option in sorted(set(options))
        ]

    return JsonResponse(result, safe=False)
