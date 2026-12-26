"""Routes for Blueprints."""

from django.urls import path

from blueprints.views import (
    _common,
    library,
    manage_blueprints,
    my_requests,
    open_requests,
)

app_name = "blueprints"

urlpatterns = [
    path("", library.index, name="index"),
    path("my_requests", my_requests.my_requests, name="my_requests"),
    path("open_requests", open_requests.open_requests, name="open_requests"),
    path(
        "manage_blueprints",
        manage_blueprints.manage_blueprints,
        name="manage_blueprints",
    ),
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
        manage_blueprints.add_personal_blueprint_owner,
        name="add_personal_blueprint_owner",
    ),
    path(
        "owners/add/corporation",
        manage_blueprints.add_corporation_blueprint_owner,
        name="add_corporate_blueprint_owner",
    ),
    path(
        "owners/user",
        manage_blueprints.list_user_owners,
        name="list_user_owners",
    ),
    path(
        "owners/<int:owner_id>/remove",
        manage_blueprints.remove_owner,
        name="remove_owner",
    ),
    path("blueprints", library.BlueprintListJson.as_view(), name="list_blueprints"),
    path("requests/user", my_requests.list_user_requests, name="list_user_requests"),
    path("requests/open", open_requests.list_open_requests, name="list_open_requests"),
    path("requests/add", library.create_request, name="create_request"),
    path(
        "requests/<int:request_id>/open",
        open_requests.mark_request_open,
        name="request_open",
    ),
    path(
        "requests/<int:request_id>/fulfill",
        open_requests.mark_request_fulfilled,
        name="request_fulfilled",
    ),
    path(
        "requests/<int:request_id>/in_progress",
        open_requests.mark_request_in_progress,
        name="request_in_progress",
    ),
    path(
        "requests/<int:request_id>/cancel",
        my_requests.mark_request_cancelled,
        name="request_cancelled",
    ),
    path(
        "open_requests/<int:request_id>/cancel",
        open_requests.mark_open_request_cancelled,
        name="open_request_cancelled",
    ),
    path(
        "list_blueprints_ffd",
        library.list_blueprints_ffd,
        name="list_blueprints_ffd",
    ),
]
