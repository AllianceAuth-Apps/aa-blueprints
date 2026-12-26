import datetime as dt
from http import HTTPStatus
from unittest.mock import patch

import pook

from django.utils.timezone import now
from esi.exceptions import HTTPClientError
from eveuniverse.tests.testdata.factories_2 import (
    EveEntityCorporationFactory,
    EveGroupFactory,
    EveSolarSystemFactory,
    EveTypeFactory,
    StationTypeFactory,
)

from app_utils.testdata_factories import (
    EveAllianceInfoFactory,
    EveCharacterFactory,
    EveCorporationInfoFactory,
    UserMainFactory,
)
from app_utils.testing import NoSocketsTestCase, add_character_to_user

from blueprints.constants import EveGroupId, EveTypeId
from blueprints.models import Blueprint, Location, Request
from blueprints.tests.helpers import TestCaseWithClearCache, extract
from blueprints.tests.testdata.factory import (
    BlueprintFactory,
    LocationItemFactory,
    LocationStationFactory,
    OwnerCharacterFactory,
    OwnerCorporationFactory,
    RequestFactory,
    UserMainCorporationFactory,
    UserMainDefaultFactory,
    make_esi_url,
)

STRUCTURE_ID = 1_030_000_000_001


class TestBlueprintQuerySet(NoSocketsTestCase):
    def test_should_annotate_is_bpo(self):
        # given
        bp_1 = BlueprintFactory(runs=10)
        bp_2 = BlueprintFactory()

        # when
        qs = Blueprint.objects.all().annotate_is_bpo()

        # then
        obj_1 = qs.get(item_id=bp_1.item_id)
        self.assertEqual(obj_1.is_bpo, "no")
        obj_2 = qs.get(item_id=bp_2.item_id)
        self.assertEqual(obj_2.is_bpo, "yes")

    def test_should_annotate_owner_name(self):
        # given
        owner_1 = OwnerCharacterFactory()
        bp_1 = BlueprintFactory(owner=owner_1)
        owner_2 = OwnerCorporationFactory()
        bp_2 = BlueprintFactory(owner=owner_2)

        # when
        qs = Blueprint.objects.all().annotate_owner_name()

        # then
        obj_1 = qs.get(item_id=bp_1.item_id)
        self.assertEqual(obj_1.owner_name, owner_1.eve_character_strict.character_name)
        obj_2 = qs.get(item_id=bp_2.item_id)
        self.assertEqual(obj_2.owner_name, owner_2.corporation_strict.corporation_name)


class TestBlueprintQuerySet_AnnotateCanBeRequested(NoSocketsTestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        cls.manager = UserMainFactory(
            permissions__=["blueprints.basic_access", "blueprints.manage_requests"]
        )
        cls.member = UserMainDefaultFactory()
        cls.requester = UserMainDefaultFactory()

    def test_should_annotate_which_blueprints_can_be_requested(self):
        # given
        personal = OwnerCharacterFactory(user=self.manager)
        corporate = OwnerCorporationFactory(user=self.manager)
        # a manager in the corporation can not provide a member's personal blueprint
        colleague = UserMainDefaultFactory(
            main_character__character=EveCharacterFactory(
                corporation=corporate.corporation
            )
        )
        formula_type = EveTypeFactory(
            eve_group=EveGroupFactory(id=EveGroupId.COMPOSITE_REACTION_FORMULAS)
        )
        cases = [
            ("personal with approver", {"owner": personal}, "yes"),
            ("corporate with approver", {"owner": corporate}, "yes"),
            (
                "personal without approver",
                {"owner": OwnerCharacterFactory(user=self.member)},
                "no",
            ),
            (
                "corporate without approver",
                {"owner": OwnerCorporationFactory(user=self.member)},
                "no",
            ),
            (
                "personal of colleague",
                {"owner": OwnerCharacterFactory(user=colleague)},
                "no",
            ),
            ("copy", {"owner": personal, "runs": 5}, "no"),
            ("formula", {"owner": personal, "eve_type": formula_type}, "no"),
        ]
        for name, params, want in cases:
            with self.subTest(name):
                blueprint = BlueprintFactory(**params)
                # when
                obj = Blueprint.objects.annotate_can_be_requested(self.requester).get(
                    pk=blueprint.pk
                )
                # then
                self.assertEqual(obj.can_be_requested, want)

    def test_should_include_corporations_of_alts(self):
        # given
        alt = EveCharacterFactory()
        add_character_to_user(self.manager, alt)
        owner = OwnerCorporationFactory(user=self.member, corporation=alt.corporation)
        blueprint = BlueprintFactory(owner=owner)
        # when
        obj = Blueprint.objects.annotate_can_be_requested(self.requester).get(
            pk=blueprint.pk
        )
        # then
        self.assertEqual(obj.can_be_requested, "yes")


class TestBlueprintManager_UserHasAccess(NoSocketsTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        # given
        alliance = EveAllianceInfoFactory()
        cls.corporation_2001 = EveCorporationInfoFactory(
            corporation_id=2001, alliance=alliance
        )
        character_1002 = EveCharacterFactory(
            character_id=1002, corporation=cls.corporation_2001
        )
        corporation_2002 = EveCorporationInfoFactory(
            corporation_id=2002, alliance=alliance
        )
        character_1003 = EveCharacterFactory(
            character_id=1003, corporation=corporation_2002
        )

        owner_1002 = OwnerCorporationFactory(
            user=UserMainCorporationFactory(main_character__character=character_1002)
        )
        BlueprintFactory(owner=owner_1002, item_id=2)
        owner_1003 = OwnerCorporationFactory(
            user=UserMainCorporationFactory(main_character__character=character_1003)
        )
        BlueprintFactory(owner=owner_1003, item_id=3)
        owner_1101 = OwnerCorporationFactory()
        BlueprintFactory(owner=owner_1101, item_id=4)
        owner_1004 = OwnerCharacterFactory()
        BlueprintFactory(owner=owner_1004, item_id=6)  # should not be visible at all

    def test_should_return_personal_and_corporation_and_alt_corporation(self):
        # given
        character_1001 = EveCharacterFactory(
            character_id=1001, corporation=self.corporation_2001
        )
        user = UserMainFactory(
            main_character__character=character_1001,
            permissions__=[
                "blueprints.basic_access",
                "blueprints.add_personal_blueprint_owner",
            ],
        )

        owner_1001 = OwnerCharacterFactory(user=user)
        BlueprintFactory(owner=owner_1001, item_id=1)

        character_1103 = EveCharacterFactory(character_id=1103)
        add_character_to_user(user, character_1103)
        owner_1102 = OwnerCorporationFactory(
            user=user, corporation=character_1103.corporation
        )
        BlueprintFactory(owner=owner_1102, item_id=5)

        # when
        qs = Blueprint.objects.user_has_access(user)

        # then
        got = extract(qs, "item_id")
        want = {1, 2, 5}
        self.assertSetEqual(got, want)

    def test_should_return_personal_and_corporation_and_alt_corporation_and_alliance(
        self,
    ):
        # given
        character_1001 = EveCharacterFactory(
            character_id=1001, corporation=self.corporation_2001
        )
        user = UserMainFactory(
            main_character__character=character_1001,
            permissions__=[
                "blueprints.basic_access",
                "blueprints.add_personal_blueprint_owner",
                "blueprints.view_alliance_blueprints",
            ],
        )

        owner_1001 = OwnerCharacterFactory(user=user)
        BlueprintFactory(owner=owner_1001, item_id=1)

        character_1103 = EveCharacterFactory(character_id=1103)
        add_character_to_user(user, character_1103)
        owner_1102 = OwnerCorporationFactory(
            user=user, corporation=character_1103.corporation
        )
        BlueprintFactory(owner=owner_1102, item_id=5)

        # when
        qs = Blueprint.objects.user_has_access(user)

        # then
        got = extract(qs, "item_id")
        want = {1, 2, 3, 5}
        self.assertSetEqual(got, want)


class TestBlueprintManager_AnnotateLocationName(NoSocketsTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.owner = OwnerCharacterFactory()

    def test_should_return_name(self):
        # given
        location = LocationStationFactory(name="Alpha")
        BlueprintFactory(owner=self.owner, location=location)
        # when
        qs = Blueprint.objects.annotate_location_name()
        # then
        obj = qs.first()
        self.assertEqual(obj.location_name, "Alpha")

    def test_should_return_parent_name(self):
        # given
        parent_location = LocationStationFactory(name="Parent")
        child_location = LocationStationFactory(name="", parent=parent_location)
        BlueprintFactory(owner=self.owner, location=child_location)
        # when
        qs = Blueprint.objects.annotate_location_name()
        # then
        obj = qs.first()
        self.assertEqual(obj.location_name, "Parent")

    def test_should_return_generic_name(self):
        # given
        location = LocationStationFactory(name="")
        BlueprintFactory(owner=self.owner, location=location)
        # when
        qs = Blueprint.objects.annotate_location_name()
        # then
        obj = qs.first()
        self.assertEqual(obj.location_name, f"Location #{location.id}")

    def test_should_return_parent_parent_name(self):
        # given
        parent_location = LocationStationFactory(name="Parent")
        child_location = LocationStationFactory(name="", parent=parent_location)
        child_child_location = LocationStationFactory(name="", parent=child_location)
        BlueprintFactory(owner=self.owner, location=child_child_location)
        # when
        qs = Blueprint.objects.annotate_location_name()
        # then
        obj = qs.first()
        self.assertEqual(obj.location_name, "Parent")

    def test_should_return_parent_parent_parent_name(self):
        # given
        parent_location = LocationStationFactory(name="Parent")
        child_location = LocationStationFactory(name="", parent=parent_location)
        child_child_location = LocationStationFactory(name="", parent=child_location)
        child_child_child_location = LocationStationFactory(
            name="", parent=child_child_location
        )
        BlueprintFactory(owner=self.owner, location=child_child_child_location)
        # when
        qs = Blueprint.objects.annotate_location_name()
        # then
        obj = qs.first()
        self.assertEqual(obj.location_name, "Parent")

    def test_should_return_first_parent_with_name_with_4_nodes(self):
        # given
        parent_location = LocationStationFactory(name="Parent")
        child_location = LocationStationFactory(name="Child", parent=parent_location)
        child_child_location = LocationStationFactory(name="", parent=child_location)
        child_child_child_location = LocationStationFactory(
            name="", parent=child_child_location
        )
        BlueprintFactory(owner=self.owner, location=child_child_child_location)
        # when
        qs = Blueprint.objects.annotate_location_name()
        # then
        obj = qs.first()
        self.assertEqual(obj.location_name, "Child")

    def test_should_return_first_parent_with_name_with_3_nodes(self):
        # given
        parent_location = LocationStationFactory(name="Parent")
        child_location = LocationStationFactory(name="Child", parent=parent_location)
        child_child_location = LocationStationFactory(name="", parent=child_location)
        BlueprintFactory(owner=self.owner, location=child_child_location)
        # when
        qs = Blueprint.objects.annotate_location_name()
        # then
        obj = qs.first()
        self.assertEqual(obj.location_name, "Child")


def set_location_age(location: Location, **kwargs) -> None:
    """Set how long ago a location was last updated, bypassing auto_now."""
    Location.objects.filter(pk=location.pk).update(
        updated_at=now() - dt.timedelta(**kwargs)
    )


class TestLocationManager_StructureUpdateOrCreateEsi(TestCaseWithClearCache):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.token = UserMainDefaultFactory().token_set.first()
        cls.eve_solar_system = EveSolarSystemFactory()
        cls.eve_type = EveTypeFactory()
        cls.corporation = EveEntityCorporationFactory()

    def _mock_structure(self):
        pook.get(
            make_esi_url(f"universe/structures/{STRUCTURE_ID}"),
            reply=HTTPStatus.OK,
            response_json={
                "name": "Alpha",
                "owner_id": self.corporation.id,
                "position": {"x": 1.0, "y": 2.0, "z": 3.0},
                "solar_system_id": self.eve_solar_system.id,
                "type_id": self.eve_type.id,
            },
        )

    def _assert_is_updated_structure(self, location: Location):
        location.refresh_from_db()
        self.assertEqual(location.id, STRUCTURE_ID)
        self.assertEqual(location.name, "Alpha")
        self.assertEqual(location.eve_solar_system, self.eve_solar_system)
        self.assertEqual(location.eve_type, self.eve_type)
        self.assertEqual(location.owner, self.corporation)

    @pook.on
    def test_should_create_structure(self):
        # given
        self._mock_structure()
        # when
        location, created = Location.objects.structure_update_or_create_esi(
            id=STRUCTURE_ID, token=self.token
        )
        # then
        self.assertTrue(created)
        self._assert_is_updated_structure(location)

    @pook.on
    def test_should_update_existing_structure(self):
        # given
        LocationItemFactory(id=STRUCTURE_ID, name="Old name")
        self._mock_structure()
        # when
        location, created = Location.objects.structure_update_or_create_esi(
            id=STRUCTURE_ID, token=self.token
        )
        # then
        self.assertFalse(created)
        self._assert_is_updated_structure(location)

    @pook.on
    def test_should_create_empty_location_when_access_denied(self):
        for status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
            with self.subTest(status=status):
                # given
                Location.objects.all().delete()
                pook.get(
                    make_esi_url(f"universe/structures/{STRUCTURE_ID}"),
                    reply=status,
                    response_json={"error": "denied"},
                )
                # when
                location, created = Location.objects.structure_update_or_create_esi(
                    id=STRUCTURE_ID, token=self.token
                )
                # then
                self.assertTrue(created)
                self.assertEqual(location.id, STRUCTURE_ID)
                self.assertTrue(location.is_empty)

    @pook.on
    def test_should_keep_existing_data_when_access_denied(self):
        # given
        LocationItemFactory(id=STRUCTURE_ID, name="Alpha", eve_type=self.eve_type)
        pook.get(
            make_esi_url(f"universe/structures/{STRUCTURE_ID}"),
            reply=HTTPStatus.FORBIDDEN,
            response_json={"error": "denied"},
        )
        # when
        location, created = Location.objects.structure_update_or_create_esi(
            id=STRUCTURE_ID, token=self.token
        )
        # then
        self.assertFalse(created)
        location.refresh_from_db()
        self.assertEqual(location.name, "Alpha")
        self.assertEqual(location.eve_type, self.eve_type)

    @pook.on
    def test_should_raise_other_http_errors(self):
        # given
        pook.get(
            make_esi_url(f"universe/structures/{STRUCTURE_ID}"),
            reply=HTTPStatus.NOT_FOUND,
            response_json={"error": "not found"},
        )
        # when/then
        with self.assertRaises(HTTPClientError):
            Location.objects.structure_update_or_create_esi(
                id=STRUCTURE_ID, token=self.token
            )
        self.assertFalse(Location.objects.filter(id=STRUCTURE_ID).exists())


@patch("blueprints.tasks.update_structure_esi")
class TestLocationManager_GetOrCreateEsiAsync(NoSocketsTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.token = UserMainDefaultFactory().token_set.first()

    def test_should_create_empty_location_and_start_update_when_unknown(
        self, mock_task
    ):
        # when
        location, created = Location.objects.get_or_create_esi_async(
            id=STRUCTURE_ID, token=self.token
        )
        # then
        self.assertTrue(created)
        self.assertEqual(location.id, STRUCTURE_ID)
        self.assertTrue(location.is_empty)
        self.assertEqual(mock_task.apply_async.call_count, 1)
        self.assertEqual(
            mock_task.apply_async.call_args.kwargs["kwargs"],
            {"structure_id": STRUCTURE_ID, "token_pk": self.token.pk},
        )

    def test_should_only_update_existing_locations_when_outdated(self, mock_task):
        cases = [
            ("recent", False, {"hours": 23}, False),
            ("stale", False, {"hours": 25}, True),
            ("empty within grace period", True, {"minutes": 4}, False),
            ("empty after grace period", True, {"minutes": 6}, True),
        ]
        for name, is_empty, age, want_update in cases:
            with self.subTest(name):
                # given
                mock_task.reset_mock()
                if is_empty:
                    existing = LocationItemFactory()
                else:
                    existing = LocationItemFactory(
                        name="Alpha",
                        eve_solar_system=EveSolarSystemFactory(),
                        eve_type=EveTypeFactory(),
                    )
                set_location_age(existing, **age)
                # when
                location, created = Location.objects.get_or_create_esi_async(
                    id=existing.id, token=self.token
                )
                # then
                self.assertFalse(created)
                self.assertEqual(location, existing)
                self.assertEqual(mock_task.apply_async.called, want_update)


class TestLocationManager_UpdateOrCreateEsi(TestCaseWithClearCache):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.token = UserMainDefaultFactory().token_set.first()

    def test_should_create_solar_system(self):
        # given
        eve_solar_system = EveSolarSystemFactory()
        eve_type = EveTypeFactory(id=EveTypeId.SOLAR_SYSTEM)
        # when
        location, created = Location.objects.update_or_create_esi(
            id=eve_solar_system.id, token=self.token
        )
        # then
        self.assertTrue(created)
        self.assertEqual(location.id, eve_solar_system.id)
        self.assertEqual(location.name, eve_solar_system.name)
        self.assertEqual(location.eve_solar_system, eve_solar_system)
        self.assertEqual(location.eve_type, eve_type)

    @pook.on
    def test_should_create_station(self):
        # given
        station_id = 60_003_760
        eve_solar_system = EveSolarSystemFactory()
        eve_type = StationTypeFactory()
        corporation = EveEntityCorporationFactory()
        pook.get(
            make_esi_url(f"universe/stations/{station_id}"),
            reply=HTTPStatus.OK,
            response_json={
                "max_dockable_ship_volume": 50_000_000,
                "name": "Jita IV - Moon 4 - Caldari Navy Assembly Plant",
                "office_rental_cost": 10_000,
                "owner": corporation.id,
                "position": {"x": 1.0, "y": 2.0, "z": 3.0},
                "race_id": 1,
                "reprocessing_efficiency": 0.5,
                "reprocessing_stations_take": 0.05,
                "services": ["market"],
                "station_id": station_id,
                "system_id": eve_solar_system.id,
                "type_id": eve_type.id,
            },
        )
        # when
        location, created = Location.objects.update_or_create_esi(
            id=station_id, token=self.token
        )
        # then
        self.assertTrue(created)
        self.assertEqual(location.id, station_id)
        self.assertEqual(
            location.name, "Jita IV - Moon 4 - Caldari Navy Assembly Plant"
        )
        self.assertEqual(location.eve_solar_system, eve_solar_system)
        self.assertEqual(location.eve_type, eve_type)
        self.assertEqual(location.owner, corporation)

    @patch("blueprints.tasks.update_structure_esi")
    def test_should_fetch_structure_directly_when_sync(self, mock_task):
        # given
        with patch.object(
            Location.objects, "structure_update_or_create_esi"
        ) as mock_update:
            mock_update.return_value = (LocationItemFactory(id=STRUCTURE_ID), True)
            # when
            Location.objects.update_or_create_esi(id=STRUCTURE_ID, token=self.token)
        # then
        mock_update.assert_called_once_with(id=STRUCTURE_ID, token=self.token)
        self.assertFalse(mock_task.apply_async.called)


class TestRequestManager(NoSocketsTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        corporation = EveCorporationInfoFactory()
        cls.user_1 = UserMainDefaultFactory(
            main_character__character=EveCharacterFactory(corporation=corporation)
        )
        cls.user_2 = UserMainDefaultFactory(
            main_character__character=EveCharacterFactory(corporation=corporation)
        )

        cls.bp_1 = BlueprintFactory(owner=OwnerCorporationFactory(user=cls.user_1))
        cls.bp_2 = BlueprintFactory()  # bp owned by someone outside corporation

    def test_should_return_fulfillable_requests(self):
        # given
        req = RequestFactory(
            blueprint=self.bp_1,
            requesting_user=self.user_1,
            status=Request.STATUS_OPEN,
        )
        RequestFactory(
            blueprint=self.bp_1,
            requesting_user=self.user_1,
            status=Request.STATUS_FULFILLED,
        )
        RequestFactory(
            blueprint=self.bp_2,
            requesting_user=self.user_1,
            status=Request.STATUS_OPEN,
        )
        RequestFactory(
            blueprint=self.bp_1,
            requesting_user=self.user_1,
            status=Request.STATUS_OPEN,
            closed_at=now() - dt.timedelta(days=1),
        )

        # when
        qs = Request.objects.all().requests_fulfillable_by_user(self.user_2)

        # then
        self.assertCountEqual(qs, [req])

    def test_should_return_requests_being_fulfilled(self):
        # given
        req = RequestFactory(
            blueprint=self.bp_1,
            requesting_user=self.user_1,
            status=Request.STATUS_IN_PROGRESS,
            fulfulling_user=self.user_2,
        )
        RequestFactory(
            blueprint=self.bp_1,
            requesting_user=self.user_1,
            status=Request.STATUS_FULFILLED,
        )
        RequestFactory(
            blueprint=self.bp_2,
            requesting_user=self.user_1,
            status=Request.STATUS_OPEN,
        )
        RequestFactory(
            blueprint=self.bp_1,
            requesting_user=self.user_1,
            status=Request.STATUS_OPEN,
            closed_at=now() - dt.timedelta(days=1),
        )

        # when
        qs = Request.objects.all().requests_being_fulfilled_by_user(self.user_2)

        # then
        self.assertCountEqual(qs, [req])

    def test_should_return_open_requests_total_count(self):
        # given
        RequestFactory(
            blueprint=self.bp_1,
            requesting_user=self.user_1,
            status=Request.STATUS_IN_PROGRESS,
            fulfulling_user=self.user_2,
        )
        RequestFactory(
            blueprint=self.bp_1,
            requesting_user=self.user_1,
            status=Request.STATUS_OPEN,
        )
        RequestFactory(
            blueprint=self.bp_1,
            requesting_user=self.user_1,
            status=Request.STATUS_FULFILLED,
        )
        RequestFactory(
            blueprint=self.bp_2,
            requesting_user=self.user_1,
            status=Request.STATUS_OPEN,
        )
        RequestFactory(
            blueprint=self.bp_1,
            requesting_user=self.user_1,
            status=Request.STATUS_IN_PROGRESS,
            fulfulling_user=self.user_2,
            closed_at=now() - dt.timedelta(days=1),
        )
        # when
        result = Request.objects.open_requests_total_count(self.user_2)
        # then
        self.assertEqual(result, 2)

    def test_should_not_return_requests_when_sync_character_left_corporation(self):
        # given
        user = UserMainDefaultFactory()
        blueprint = BlueprintFactory(owner=OwnerCorporationFactory(user=user))
        RequestFactory(blueprint=blueprint, status=Request.STATUS_OPEN)
        RequestFactory(
            blueprint=blueprint,
            status=Request.STATUS_IN_PROGRESS,
            fulfulling_user=user,
        )
        character = user.profile.main_character
        character.corporation_id = EveCorporationInfoFactory().corporation_id
        character.save()
        for name in [
            "requests_fulfillable_by_user",
            "requests_being_fulfilled_by_user",
        ]:
            with self.subTest(name):
                # when
                qs = getattr(Request.objects.all(), name)(user)
                # then
                self.assertCountEqual(qs, [])


class TestRequestManager_PersonalBlueprints(NoSocketsTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        corporation = EveCorporationInfoFactory()
        cls.user_owner = UserMainDefaultFactory(
            main_character__character=EveCharacterFactory(corporation=corporation)
        )
        cls.user_corporation_mate = UserMainDefaultFactory(
            main_character__character=EveCharacterFactory(corporation=corporation)
        )
        cls.blueprint = BlueprintFactory(
            owner=OwnerCharacterFactory(user=cls.user_owner)
        )

    def test_should_return_fulfillable_requests_for_blueprint_owner_only(self):
        # given
        req = RequestFactory(blueprint=self.blueprint, status=Request.STATUS_OPEN)
        cases = [(self.user_owner, [req]), (self.user_corporation_mate, [])]
        for user, want in cases:
            with self.subTest(user=user):
                # when
                qs = Request.objects.all().requests_fulfillable_by_user(user)
                # then
                self.assertCountEqual(qs, want)

    def test_should_return_requests_being_fulfilled_by_blueprint_owner(self):
        # given
        req = RequestFactory(
            blueprint=self.blueprint,
            status=Request.STATUS_IN_PROGRESS,
            fulfulling_user=self.user_owner,
        )
        # when
        qs = Request.objects.all().requests_being_fulfilled_by_user(self.user_owner)
        # then
        self.assertCountEqual(qs, [req])
