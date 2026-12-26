"""Views for the page to manage requests."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, JsonResponse
from django.shortcuts import redirect, render
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_POST

from allianceauth.authentication.decorators import permissions_required

from blueprints.models import Request
from blueprints.views._common import (
    cancel_request,
    convert_request_for_template,
    get_request_or_404,
    page_context,
)


@login_required
@permissions_required("blueprints.basic_access")
@permissions_required("blueprints.manage_requests")
def manage_requests(request: HttpRequest):
    """Render the page with the requests the user can work on."""
    context = page_context(request, _("Manage Requests"))
    return render(request, "blueprints/manage_requests.html", context)


@login_required
@permissions_required("blueprints.manage_requests")
def list_open_requests(request: HttpRequest):
    """Render view to list the open blueprint requests."""

    requests = Request.objects.select_related_default().requests_fulfillable_by_user(
        request.user
    ) | Request.objects.select_related_default().requests_being_fulfilled_by_user(
        request.user
    )
    request_rows = [convert_request_for_template(req, request.user) for req in requests]

    return JsonResponse(request_rows, safe=False)


@login_required
@permissions_required("blueprints.manage_requests")
@require_POST
def mark_request_fulfilled(request: HttpRequest, request_id: int):
    """Render view to mark a blueprint request as fulfilled."""
    user_request = get_request_or_404(request.user, request_id)
    is_completed = user_request.mark_request(
        user=request.user, status=Request.STATUS_FULFILLED, closed=True
    )
    if is_completed:
        user_request.notify_request_fulfilled()
        messages.info(
            request,
            _("The request for %(blueprint)s has been closed as fulfilled.")
            % {"blueprint": user_request.blueprint.eve_type.name},
        )
    else:
        messages.error(
            request,
            _("Fulfilling the request for %(blueprint)s has failed.")
            % {"blueprint": user_request.blueprint.eve_type.name},
        )
    return redirect("blueprints:manage_requests")


@login_required
@permissions_required("blueprints.manage_requests")
@require_POST
def mark_request_in_progress(request: HttpRequest, request_id: int):
    """Render view to mark a blueprint request as in progress."""
    user_request = get_request_or_404(request.user, request_id)
    is_completed = user_request.mark_request(
        user=request.user, status=Request.STATUS_IN_PROGRESS, closed=False
    )
    if is_completed:
        user_request.notify_request_in_progress()
        messages.info(
            request,
            _("The request for %(blueprint)s has been marked as in progress.")
            % {"blueprint": user_request.blueprint.eve_type.name},
        )
    else:
        messages.error(
            request,
            _("Marking the request for %(blueprint)s as in progress has failed.")
            % {"blueprint": user_request.blueprint.eve_type.name},
        )
    return redirect("blueprints:manage_requests")


@login_required
@permissions_required("blueprints.manage_requests")
@require_POST
def mark_request_open(request: HttpRequest, request_id: int):
    """Render view to mark a blueprint request as open."""
    user_request = get_request_or_404(request.user, request_id)
    is_completed = user_request.mark_request(
        user=request.user, status=Request.STATUS_OPEN, closed=False
    )
    if is_completed:
        user_request.notify_request_reopened(request.user)
        messages.info(
            request,
            _("The request for %(blueprint)s has been re-opened.")
            % {"blueprint": user_request.blueprint.eve_type.name},
        )
    else:
        messages.error(
            request,
            _("Re-opening the request for %(blueprint)s has failed.")
            % {"blueprint": user_request.blueprint.eve_type.name},
        )
    return redirect("blueprints:manage_requests")


@login_required
@permissions_required("blueprints.manage_requests")
@require_POST
def cancel_managed_request(request: HttpRequest, request_id: int):
    """Cancel a request from the page for managing requests."""
    cancel_request(request, request_id)
    return redirect("blueprints:manage_requests")
