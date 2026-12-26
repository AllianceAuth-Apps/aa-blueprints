"""Views for the page to manage blueprint owners."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import QuerySet
from django.http import HttpRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.html import escape
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_POST
from esi.decorators import token_required
from esi.models import Token

from allianceauth.authentication.decorators import permissions_required
from allianceauth.authentication.models import CharacterOwnership
from allianceauth.eveonline.models import EveCharacter, EveCorporationInfo
from app_utils.allianceauth import notify_admins

from blueprints import __title__, tasks
from blueprints.app_settings import BLUEPRINTS_ADMIN_NOTIFICATIONS_ENABLED
from blueprints.models import Owner
from blueprints.views._common import page_context


@login_required
@permissions_required("blueprints.basic_access")
@permissions_required(
    (
        "blueprints.add_personal_blueprint_owner",
        "blueprints.add_corporate_blueprint_owner",
    )
)
def manage_blueprints(request: HttpRequest):
    """Render the page for adding and removing blueprint owners."""
    context = page_context(request, _("Manage Blueprints"))
    return render(request, "blueprints/manage_blueprints.html", context)


@login_required
@permissions_required(
    (
        "blueprints.add_personal_blueprint_owner",
        "blueprints.add_corporate_blueprint_owner",
    )
)
def list_user_owners(request: HttpRequest) -> JsonResponse:
    """Return list of owners"""
    owners: QuerySet[Owner] = Owner.objects.filter(
        character__user=request.user
    ).annotate_blueprint_count()
    results = []
    for owner in owners:
        if owner.corporation:
            owner_type = "corporate"
            owner_type_display = _("Corporate")
            owner_name = owner.corporation.corporation_name
        else:
            owner_type = "personal"
            owner_type_display = _("Personal")
            owner_name = owner.eve_character_strict.character_name
        results.append(
            {
                "id": owner.pk,
                "type": owner_type,
                "type_display": owner_type_display,
                "name": escape(owner_name),
                "quantity": owner.blueprint_count,
            }
        )
    return JsonResponse(results, safe=False)


@login_required
@permissions_required("blueprints.add_corporate_blueprint_owner")
@token_required(
    scopes=[
        "esi-universe.read_structures.v1",
        "esi-corporations.read_blueprints.v1",
        "esi-assets.read_corporation_assets.v1",
        "esi-industry.read_corporation_jobs.v1",
    ]
)
def add_corporation_blueprint_owner(request: HttpRequest, token: Token):
    """Render view for adding an owner for corporation blueprints."""
    token_char = get_object_or_404(EveCharacter, character_id=token.character_id)
    success = True
    try:
        owned_char = CharacterOwnership.objects.get(
            user=request.user, character=token_char
        )
    except CharacterOwnership.DoesNotExist:
        messages.error(
            request,
            _(
                "You can only use your main or alt characters "
                "to add corporations. "
                "However, character %s is neither. "
            )
            % token_char.character_name,
        )
        success = False
        owned_char = None

    if success:
        try:
            corporation = EveCorporationInfo.objects.get(
                corporation_id=token_char.corporation_id
            )
        except EveCorporationInfo.DoesNotExist:
            corporation = EveCorporationInfo.objects.create_corporation(
                token_char.corporation_id
            )

        with transaction.atomic():
            owner = Owner.objects.update_or_create(
                corporation=corporation, defaults={"character": owned_char}
            )[0]

        tasks.update_blueprints_for_owner.delay(owner_pk=owner.pk)
        tasks.update_locations_for_owner.delay(owner_pk=owner.pk)
        messages.info(
            request,
            _(
                "%(corporation)s has been added with %(character)s "
                "as sync character. We have started fetching blueprints "
                "for this corporation."
            )
            % {
                "corporation": owner,
                "character": owner.eve_character_strict.character_name,
            },
        )
        if BLUEPRINTS_ADMIN_NOTIFICATIONS_ENABLED:
            corporation_name = owner.corporation_strict.corporation_name
            notify_admins(
                message=(
                    f"{corporation_name} was added as new corporation, "
                    f"blueprint owner by {request.user.username}."
                ),
                title=f"{__title__}: blueprint owner added: {corporation_name}",
            )
    return redirect("blueprints:manage_blueprints")


@login_required
@permissions_required("blueprints.add_personal_blueprint_owner")
@token_required(
    scopes=[
        "esi-universe.read_structures.v1",
        "esi-characters.read_blueprints.v1",
        "esi-assets.read_assets.v1",
        "esi-industry.read_character_jobs.v1",
    ]
)
def add_personal_blueprint_owner(request: HttpRequest, token: Token):
    """Render view for adding an owner for personal blueprints."""
    token_char = get_object_or_404(EveCharacter, character_id=token.character_id)
    success = True
    try:
        owned_char = CharacterOwnership.objects.get(
            user=request.user, character=token_char
        )
    except CharacterOwnership.DoesNotExist:
        messages.error(
            request,
            _(
                "You can only use your main or alt characters "
                "to add corporations. "
                "However, character %s is neither. "
            )
            % token_char.character_name,
        )
        success = False
        owned_char = None

    if success:
        with transaction.atomic():
            owner = Owner.objects.update_or_create(
                corporation=None, character=owned_char
            )[0]

        tasks.update_blueprints_for_owner.delay(owner_pk=owner.pk)
        tasks.update_locations_for_owner.delay(owner_pk=owner.pk)
        messages.info(
            request,
            _(
                "%(character)s has been added. We have started fetching blueprints "
                "for this character."
            )
            % {
                "character": owner.eve_character_strict.character_name,
            },
        )
        if BLUEPRINTS_ADMIN_NOTIFICATIONS_ENABLED:
            notify_admins(
                message=(
                    f"{owner.eve_character_strict.character_name} was added "
                    "as a new personal blueprint owner."
                ),
                title=(
                    f"{__title__}: blueprint owner added: "
                    f"{owner.eve_character_strict.character_name}"
                ),
            )
    return redirect("blueprints:manage_blueprints")


@login_required
@permissions_required(
    (
        "blueprints.add_personal_blueprint_owner",
        "blueprints.add_corporate_blueprint_owner",
    )
)
@require_POST
def remove_owner(request: HttpRequest, owner_id: int):
    """Render view for removing a given owner."""
    owner = get_object_or_404(Owner, pk=owner_id, character__user=request.user)
    owner_name = owner.name
    owner.delete()
    messages.info(
        request,
        _("%(owner)s has been removed as a blueprint owner.") % {"owner": owner_name},
    )
    return redirect("blueprints:manage_blueprints")
