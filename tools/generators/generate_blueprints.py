"""Generate a large number of blueprints for load testing.

The blueprints are added to the corporation of the main character of a user.
Set the ID of that user with the environment variable BLUEPRINTS_USER_ID.
"""

import os
import random
import sys

from app_utils.scripts import start_django

MAX_ITEMS = 10_000
STABBER_BLUEPRINT_ID = 692
JITA_44_ID = 60003760


def main(user_id: int):
    start_django()

    from django.contrib.auth.models import User
    from eveuniverse.models import EveType

    from allianceauth.eveonline.models import EveCorporationInfo

    from blueprints.models import Blueprint, Location, Owner

    user = User.objects.get(id=user_id)
    main_character = user.profile.main_character
    try:
        corporation = EveCorporationInfo.objects.get(
            corporation_id=main_character.corporation_id
        )
    except EveCorporationInfo.DoesNotExist:
        corporation = EveCorporationInfo.objects.create_corporation(
            main_character.corporation_id
        )

    owner, _ = Owner.objects.get_or_create(
        corporation=corporation,
        defaults={"character": main_character.character_ownership},
    )
    eve_type, _ = EveType.objects.get_or_create_esi(id=STABBER_BLUEPRINT_ID)
    # fetching a station needs no token
    location, _ = Location.objects.get_or_create_esi(id=JITA_44_ID, token=None)

    print(f"Generating {MAX_ITEMS} blueprints for {corporation}...")
    blueprints = [
        Blueprint(
            item_id=random.randint(1_000_000_000_000, 1_999_999_999_999),
            owner=owner,
            eve_type=eve_type,
            location=location,
            location_flag=Blueprint.LocationFlag.CORP_DELIVERIES,
            quantity=1,
            runs=10,
            material_efficiency=10,
            time_efficiency=20,
        )
        for _ in range(MAX_ITEMS)
    ]
    Blueprint.objects.bulk_create(blueprints, batch_size=500, ignore_conflicts=True)
    print("DONE")


if __name__ == "__main__":
    owner_user_id = os.environ.get("BLUEPRINTS_USER_ID")
    if not owner_user_id:
        sys.exit("Environment variable BLUEPRINTS_USER_ID is not set")
    main(int(owner_user_id))
