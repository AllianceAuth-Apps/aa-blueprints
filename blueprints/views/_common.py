"""Views and helpers shared by the pages."""

from typing import Any

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db.models import Q
from django.http import HttpRequest
from django.shortcuts import get_object_or_404, render
from django.utils.functional import Promise
from django.utils.html import escape, format_html
from django.utils.safestring import SafeString
from django.utils.translation import gettext_lazy as _

from allianceauth.authentication.decorators import permissions_required

from blueprints import __title__
from blueprints.app_settings import (
    BLUEPRINTS_DEFAULT_PAGE_LENGTH,
    BLUEPRINTS_LIST_ICON_OUTPUT_SIZE,
    BLUEPRINTS_PAGING_ENABLED,
)
from blueprints.models import Blueprint, Request


def page_context(request: HttpRequest, page_title: Promise) -> dict[str, Any]:
    """Return the context which all pages need."""
    if request.user.has_perm("blueprints.manage_requests"):
        request_count = Request.objects.open_requests_total_count(request.user)
    else:
        request_count = None
    if request.user.has_perm("blueprints.request_blueprints"):
        my_request_count = Request.objects.active_requests_from_user(
            request.user
        ).count()
    else:
        my_request_count = None
    return {
        "app_title": _(__title__),
        "page_title": page_title,
        "data_tables_page_length": BLUEPRINTS_DEFAULT_PAGE_LENGTH,
        "data_tables_paging": BLUEPRINTS_PAGING_ENABLED,
        "request_count": request_count,
        "my_request_count": my_request_count,
    }


def blueprint_icon(blueprint: Blueprint) -> SafeString:
    """Return the HTML for the icon of a blueprint."""
    return format_html(
        '<img src="{}" width="{}" height="{}">',
        blueprint.icon_url(),
        BLUEPRINTS_LIST_ICON_OUTPUT_SIZE,
        BLUEPRINTS_LIST_ICON_OUTPUT_SIZE,
    )


def convert_request_for_template(request: Request, user: User) -> dict:
    """Convert a blueprint request for a template."""
    if request.blueprint.owner.corporation:
        owner_type = "corporation"
    else:
        owner_type = "character"

    if user.has_perm("blueprints.view_blueprint_locations"):
        location = request.blueprint.location.full_qualified_name()
    else:
        location = _("(no access)")

    return {
        "request_id": request.pk,
        "type_icon": blueprint_icon(request.blueprint),
        "type_name": request.blueprint.eve_type.name,
        "owner_name": escape(request.blueprint.owner.name),
        "owner_type": owner_type,
        "requestor": escape(request.requesting_character_name()),
        "location": location,
        "material_efficiency": request.blueprint.material_efficiency,
        "time_efficiency": request.blueprint.time_efficiency,
        "runs": request.runs if request.runs else "",
        "status": request.status,
        "status_display": request.get_status_display(),
    }


def get_request_or_404(user: User, request_id: int) -> Request:
    """Return own request or request for a blueprint the user has access to."""
    return get_object_or_404(
        Request.objects.filter(
            Q(requesting_user=user)
            | Q(blueprint__in=Blueprint.objects.user_has_access(user))
        ),
        pk=request_id,
    )


def cancel_request(request: HttpRequest, request_id: int) -> None:
    """Cancel a blueprint request and inform the users about the result."""
    user_request = get_request_or_404(request.user, request_id)
    is_completed = user_request.mark_request(
        user=request.user,
        status=Request.STATUS_CANCELLED,
        closed=True,
        can_requestor_edit=True,
    )
    if is_completed:
        if request.user == user_request.requesting_user:
            user_request.notify_request_canceled_by_requestor()
        else:
            user_request.notify_request_canceled_by_approver(request.user)
        messages.info(
            request,
            _("The request for %(blueprint)s has been closed as cancelled.")
            % {"blueprint": user_request.blueprint.eve_type.name},
        )
    else:
        messages.error(
            request,
            _("Cancelling the request for %(blueprint)s has failed.")
            % {"blueprint": user_request.blueprint.eve_type.name},
        )


@login_required
@permissions_required(("blueprints.request_blueprints", "blueprints.manage_requests"))
def view_request_modal(request: HttpRequest):
    """Render modal view for a blueprint request."""
    user_request = get_object_or_404(
        Request.objects.user_has_access(request.user),
        pk=request.GET.get("request_id"),
    )
    context = {"request": convert_request_for_template(user_request, request.user)}
    return render(request, "blueprints/modals/view_request_content.html", context)
