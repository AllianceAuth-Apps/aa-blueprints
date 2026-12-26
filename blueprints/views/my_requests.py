"""Views for the page with the user's own requests."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, JsonResponse
from django.shortcuts import redirect, render
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_POST

from allianceauth.authentication.decorators import permissions_required

from blueprints.models import Request
from blueprints.views._common import (
    convert_request_for_template,
    get_request_or_404,
    page_context,
)


@login_required
@permissions_required("blueprints.basic_access")
@permissions_required("blueprints.request_blueprints")
def my_requests(request: HttpRequest):
    """Render the page with the requests of the current user."""
    context = page_context(request, _("My Requests"))
    return render(request, "blueprints/my_requests.html", context)


@login_required
@permissions_required("blueprints.request_blueprints")
def list_user_requests(request: HttpRequest):
    """Render view to list the blueprint requests of the current user."""

    request_query = Request.objects.select_related_default().filter(
        requesting_user=request.user, closed_at=None
    )
    request_rows = [
        convert_request_for_template(req, request.user) for req in request_query
    ]

    return JsonResponse(request_rows, safe=False)


@login_required
@permissions_required(["blueprints.basic_access", "blueprints.manage_requests"])
@require_POST
def mark_request_cancelled(request: HttpRequest, request_id: int):
    """Render view to mark a blueprint request a canceled."""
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
    return redirect("blueprints:index")
