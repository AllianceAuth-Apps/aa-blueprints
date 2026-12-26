"""Routes for Blueprints."""

from django.urls import path

from blueprints.views import (
    _common,
    library,
    manage_requests,
    my_requests,
    owners,
)

app_name = "blueprints"

urlpatterns = [
    path("", library.index, name="index"),
    path("my_requests", my_requests.my_requests, name="my_requests"),
    path("manage_requests", manage_requests.manage_requests, name="manage_requests"),
    path("owners", owners.owners, name="owners"),
    path(
        "modals/view_blueprint",
        library.view_blueprint_modal,
        name="view_blueprint_modal",
    ),
    path(
        "modals/view_request",
        _common.view_request_modal,
        name="view_request_modal",
    ),
    path(
        "owners/add/character",
        owners.add_personal_blueprint_owner,
        name="add_personal_blueprint_owner",
    ),
    path(
        "owners/add/corporation",
        owners.add_corporation_blueprint_owner,
        name="add_corporate_blueprint_owner",
    ),
    path(
        "owners/user",
        owners.list_user_owners,
        name="list_user_owners",
    ),
    path(
        "owners/<int:owner_id>/remove",
        owners.remove_owner,
        name="remove_owner",
    ),
    path("blueprints", library.BlueprintListJson.as_view(), name="list_blueprints"),
    path("requests/user", my_requests.list_user_requests, name="list_user_requests"),
    path(
        "requests/open", manage_requests.list_open_requests, name="list_open_requests"
    ),
    path("requests/add", library.create_request, name="create_request"),
    path(
        "requests/<int:request_id>/open",
        manage_requests.mark_request_open,
        name="request_open",
    ),
    path(
        "requests/<int:request_id>/fulfill",
        manage_requests.mark_request_fulfilled,
        name="request_fulfilled",
    ),
    path(
        "requests/<int:request_id>/in_progress",
        manage_requests.mark_request_in_progress,
        name="request_in_progress",
    ),
    path(
        "requests/<int:request_id>/cancel",
        my_requests.mark_request_cancelled,
        name="request_cancelled",
    ),
    path(
        "manage_requests/<int:request_id>/cancel",
        manage_requests.cancel_managed_request,
        name="managed_request_cancelled",
    ),
    path(
        "list_blueprints_ffd",
        library.list_blueprints_ffd,
        name="list_blueprints_ffd",
    ),
]
