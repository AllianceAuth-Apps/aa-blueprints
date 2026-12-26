"""Shared set-ups for the view tests."""

from django.test import RequestFactory
from django.urls import reverse

from app_utils.testdata_factories import (
    EveCharacterFactory,
    EveCorporationInfoFactory,
    UserMainFactory,
)
from app_utils.testing import NoSocketsTestCase, json_response_to_python

from blueprints.tests.testdata.factory import (
    BlueprintFactory,
    FrigateBlueprintTypeFactory,
    IndustryJobFactory,
    LocationStationFactory,
    OwnerCharacterFactory,
    OwnerCorporationFactory,
)
from blueprints.tests.testdata.factory import RequestFactory as BlueprintRequestFactory


def notification_count(user) -> int:
    return user.notification_set.filter(viewed=False).count()


class BlueprintsDataTestCase(NoSocketsTestCase):
    """Provide a corporate owner with one blueprint."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.factory = RequestFactory()
        cls.user_owner = UserMainFactory(
            main_character__character=EveCharacterFactory(
                corporation__corporation_name="Lexcorp"
            ),
            permissions__=[
                "blueprints.basic_access",
                "blueprints.add_corporate_blueprint_owner",
                "blueprints.add_personal_blueprint_owner",
                "blueprints.add_corporate_blueprint_owner",
                "blueprints.view_blueprint_locations",
            ],
        )
        cls.owner = OwnerCorporationFactory(user=cls.user_owner)
        cls.jita_44 = LocationStationFactory(
            id=60003760, name="Jita IV - Moon 4 - Caldari Navy Assembly Plant"
        )
        cls.blueprint = BlueprintFactory(
            location=cls.jita_44,
            eve_type=FrigateBlueprintTypeFactory(name="Mobile Tractor Unit Blueprint"),
            owner=cls.owner,
            runs=None,
            quantity=1,
            item_id=1,
        )


class RequestListsTestCase(NoSocketsTestCase):
    """Provide a requestor and an owner who manages requests."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.user_owner = UserMainFactory(
            permissions__=["blueprints.basic_access", "blueprints.manage_requests"],
        )
        cls.user_requestor = UserMainFactory(
            permissions__=[
                "blueprints.basic_access",
                "blueprints.request_blueprints",
                "blueprints.view_blueprint_locations",
            ],
        )
        cls.blueprint = BlueprintFactory(
            owner=OwnerCorporationFactory(user=cls.user_owner),
            location=LocationStationFactory(name="Alpha"),
        )


class DetailPermissionsTestCase(NoSocketsTestCase):
    """Provide users with and without access to blueprint details."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        corporation = EveCorporationInfoFactory()
        cls.owner = OwnerCorporationFactory(
            user=UserMainFactory(
                main_character__character=EveCharacterFactory(corporation=corporation)
            )
        )
        cls.job = IndustryJobFactory(
            owner=cls.owner,
            location=LocationStationFactory(name="Secret Base"),
            installer=EveCharacterFactory(character_name="Clark Kent"),
        )
        cls.blueprint = cls.job.blueprint
        permissions = [
            "blueprints.basic_access",
            "blueprints.request_blueprints",
            "blueprints.manage_requests",
        ]
        cls.user_restricted = UserMainFactory(
            main_character__character=EveCharacterFactory(corporation=corporation),
            permissions__=permissions,
        )
        cls.user_full = UserMainFactory(
            main_character__character=EveCharacterFactory(corporation=corporation),
            permissions__=[
                *permissions,
                "blueprints.view_blueprint_locations",
                "blueprints.view_industry_jobs",
            ],
        )


class NameEscapingTestCase(NoSocketsTestCase):
    """The JavaScript inserts these names as HTML, so they must be escaped."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        corporation = EveCorporationInfoFactory(corporation_name="<b>Corp</b>")
        cls.user = UserMainFactory(
            main_character__character=EveCharacterFactory(
                character_name="<b>Char</b>", corporation=corporation
            ),
            permissions__=[
                "blueprints.basic_access",
                "blueprints.add_corporate_blueprint_owner",
                "blueprints.add_personal_blueprint_owner",
                "blueprints.manage_requests",
                "blueprints.request_blueprints",
                "blueprints.view_blueprint_locations",
            ],
        )
        location = LocationStationFactory(name="<b>Base</b>")
        for factory in (OwnerCharacterFactory, OwnerCorporationFactory):
            blueprint = BlueprintFactory(
                owner=factory(user=cls.user), location=location
            )
            BlueprintRequestFactory(blueprint=blueprint, requesting_user=cls.user)

    CHARACTER = "&lt;b&gt;Char&lt;/b&gt;"
    CORPORATION = "&lt;b&gt;Corp&lt;/b&gt;"
    LOCATION = "&lt;b&gt;Base&lt;/b&gt;"

    def _get(self, name: str, **params):
        self.client.force_login(self.user)
        response = self.client.get(reverse(f"blueprints:{name}"), data=params)
        return json_response_to_python(response)


class RequestWorkflowTestCase(NoSocketsTestCase):
    """Provide a requestable blueprint, a requestor and approvers."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.user_owner = UserMainFactory(
            permissions__=[
                "blueprints.basic_access",
                "blueprints.add_corporate_blueprint_owner",
                "blueprints.add_personal_blueprint_owner",
                "blueprints.add_corporate_blueprint_owner",
                "blueprints.manage_requests",
            ],
        )
        cls.owner = OwnerCorporationFactory(user=cls.user_owner)
        cls.blueprint = BlueprintFactory(owner=cls.owner, runs=None)
        cls.user_requestor = UserMainFactory(
            main_character__character=EveCharacterFactory(
                corporation=cls.owner.corporation
            ),
            permissions__=["blueprints.basic_access", "blueprints.request_blueprints"],
        )
        cls.user_other_approver = UserMainFactory(
            main_character__character=EveCharacterFactory(
                corporation=cls.owner.corporation
            ),
            permissions__=["blueprints.basic_access", "blueprints.manage_requests"],
        )


class OtherViewsTestCase(NoSocketsTestCase):
    """Provide a blueprint and users with different permissions."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.user_owner = UserMainFactory(
            main_character__character=EveCharacterFactory(
                corporation__corporation_name="Lexcorp"
            ),
            permissions__=[
                "blueprints.basic_access",
                "blueprints.add_corporate_blueprint_owner",
                "blueprints.add_personal_blueprint_owner",
                "blueprints.add_corporate_blueprint_owner",
                "blueprints.manage_requests",
            ],
        )
        cls.owner = OwnerCorporationFactory(user=cls.user_owner)
        cls.jita_44 = LocationStationFactory(
            id=60003760, name="Jita IV - Moon 4 - Caldari Navy Assembly Plant"
        )
        cls.blueprint = BlueprintFactory(
            location=cls.jita_44,
            eve_type=FrigateBlueprintTypeFactory(name="Mobile Tractor Unit Blueprint"),
            owner=cls.owner,
            runs=None,
            quantity=1,
            item_id=1,
        )
        cls.user_requestor = UserMainFactory(
            permissions__=["blueprints.basic_access", "blueprints.request_blueprints"],
        )
        cls.user_other_approver = UserMainFactory(
            permissions__=["blueprints.basic_access", "blueprints.manage_requests"],
        )
