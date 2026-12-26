import datetime as dt
from http import HTTPStatus
from unittest.mock import patch

import pook

from django.utils.timezone import now
from esi.errors import TokenError
from esi.models import Token

from app_utils.testdata_factories import EveCharacterFactory, UserMainFactory
from app_utils.testing import NoSocketsTestCase

from blueprints.models import Blueprint, IndustryJob, Location, Owner, Request
from blueprints.tests.helpers import TestCaseWithClearCache, extract
from blueprints.tests.testdata.factory import (
    BlueprintFactory,
    FrigateBlueprintTypeFactory,
    IndustryJobFactory,
    LocationItemFactory,
    LocationStationFactory,
    OwnerCharacterFactory,
    OwnerCorporationFactory,
    RequestFactory,
    UserMainCorporationFactory,
    UserMainDefaultFactory,
    make_esi_url,
)

MODELS_PATH = "blueprints.models"


class TestLocationNamePlus(NoSocketsTestCase):
    def test_should_return_name(self):
        # given
        location = LocationStationFactory(name="Alpha")
        # when/then
        self.assertEqual(location.full_qualified_name(), "Alpha")

    def test_should_return_parent_name(self):
        # given
        parent_location = LocationStationFactory(name="Parent")
        location = LocationStationFactory(name="Child", parent=parent_location)
        # when/then
        self.assertEqual(location.full_qualified_name(), "Parent - Child")

    def test_should_return_generic_name(self):
        # given
        location = LocationStationFactory(name="", eve_type=None)
        # when/then
        self.assertEqual(location.full_qualified_name(), f"Location #{location.id}")

    def test_should_return_parent_parent_parent_name(self):
        # given
        parent_location = LocationStationFactory(name="Parent")
        child_location = LocationStationFactory(name="Child 1", parent=parent_location)
        child_child_location = LocationStationFactory(
            name="Child 2", parent=child_location
        )
        location = LocationStationFactory(name="Child 3", parent=child_child_location)
        # when/then
        self.assertEqual(
            location.full_qualified_name(), "Parent - Child 1 - Child 2 - Child 3"
        )


class TestLocation_IdRanges(NoSocketsTestCase):
    def test_should_identify_solar_systems_and_stations(self):
        cases = [
            (29_999_999, False, False),
            (30_000_000, True, False),
            (33_000_000, True, False),
            (33_000_001, False, False),
            (59_999_999, False, False),
            (60_000_000, False, True),
            (64_000_000, False, True),
            (64_000_001, False, False),
            (1_030_000_000_001, False, False),
        ]
        for location_id, is_solar_system, is_station in cases:
            with self.subTest(location_id=location_id):
                # when
                location = Location(id=location_id)
                # then
                self.assertIs(location.is_solar_system, is_solar_system)
                self.assertIs(location.is_station, is_station)


class TestOwner(NoSocketsTestCase):
    def test_should_return_corporation_name_for_owner(self):
        # given
        owner = OwnerCorporationFactory()
        # when
        result = str(owner)
        # then
        self.assertEqual(result, owner.corporation.corporation_name)

    def test_should_return_empty_string_for_empty_owner(self):
        # given
        owner = Owner.objects.create()
        # when
        result = str(owner)
        # then
        self.assertEqual(result, "")


# Needs 2 items, because only assets which contain other assets are stored as locations
class TestOwner_UpdateLocationsESI(TestCaseWithClearCache):
    @pook.on
    def test_update_for_corporation(self):
        # given
        owner = OwnerCorporationFactory()
        item_1 = LocationItemFactory()
        item_2 = LocationItemFactory()
        location = LocationStationFactory()
        item_type = FrigateBlueprintTypeFactory()
        pook.get(
            make_esi_url(
                f"corporations/{owner.corporation_strict.corporation_id}/assets"
            ),
            response_headers={"X-Pages": "1"},
            reply=HTTPStatus.OK,
            response_json=[
                {
                    "is_blueprint_copy": False,
                    "is_singleton": True,
                    "item_id": item_1.id,
                    "location_flag": "Hangar",
                    "location_id": location.id,
                    "location_type": "station",
                    "quantity": 1,
                    "type_id": item_type.id,
                },
                {
                    "is_blueprint_copy": True,
                    "is_singleton": False,
                    "item_id": item_2.id,
                    "location_flag": "Hangar",
                    "location_id": item_1.id,
                    "location_type": "item",
                    "quantity": 3,
                    "type_id": item_type.id,
                },
            ],
        )

        # when
        owner.update_locations_esi()

        # then
        item_1.refresh_from_db()
        self.assertEqual(item_1.parent, location)
        self.assertEqual(item_1.eve_type, item_type)

    @pook.on
    def test_update_for_character(self):
        # given
        owner = OwnerCharacterFactory()
        item_1 = LocationItemFactory()
        item_2 = LocationItemFactory()
        location = LocationStationFactory()
        item_type = FrigateBlueprintTypeFactory()
        pook.get(
            make_esi_url(
                f"characters/{owner.eve_character_strict.character_id}/assets"
            ),
            response_headers={"X-Pages": "1"},
            reply=HTTPStatus.OK,
            response_json=[
                {
                    "is_blueprint_copy": False,
                    "is_singleton": True,
                    "item_id": item_1.id,
                    "location_flag": "Hangar",
                    "location_id": location.id,
                    "location_type": "station",
                    "quantity": 1,
                    "type_id": item_type.id,
                },
                {
                    "is_blueprint_copy": True,
                    "is_singleton": False,
                    "item_id": item_2.id,
                    "location_flag": "Hangar",
                    "location_id": item_1.id,
                    "location_type": "item",
                    "quantity": 3,
                    "type_id": item_type.id,
                },
            ],
        )

        # when
        owner.update_locations_esi()

        # then
        item_1.refresh_from_db()
        self.assertEqual(item_1.parent, location)
        self.assertEqual(item_1.eve_type, item_type)


@patch("blueprints.tasks.update_structure_esi")
class TestOwner_UpdateLocationsESI_Containers(TestCaseWithClearCache):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.owner = OwnerCharacterFactory()
        cls.station = LocationStationFactory()
        cls.item_type = FrigateBlueprintTypeFactory()

    def _mock_assets(self, *assets: tuple[int, int]):
        """Mock assets given as pairs of item ID and location ID."""
        character_id = self.owner.eve_character_strict.character_id
        pook.get(
            make_esi_url(f"characters/{character_id}/assets"),
            response_headers={"X-Pages": "1"},
            reply=HTTPStatus.OK,
            response_json=[
                {
                    "is_singleton": True,
                    "item_id": item_id,
                    "location_flag": "Hangar",
                    "location_id": location_id,
                    "location_type": (
                        "station" if location_id == self.station.id else "item"
                    ),
                    "quantity": 1,
                    "type_id": self.item_type.id,
                }
                for item_id, location_id in assets
            ],
        )

    @pook.on
    def test_should_store_container_with_multiple_items_once(self, _mock_task):
        # given
        self._mock_assets((1001, self.station.id), (1002, 1001), (1003, 1001))
        # when
        self.owner.update_locations_esi()
        # then
        self.assertSetEqual(
            extract(Location.objects.all(), "id"), {self.station.id, 1001}
        )
        container = Location.objects.get(id=1001)
        self.assertEqual(container.parent, self.station)
        self.assertEqual(container.eve_type, self.item_type)

    @pook.on
    def test_should_store_nested_containers(self, _mock_task):
        assets = [(1001, self.station.id), (1002, 1001), (1003, 1002)]
        cases = [("outer first", assets), ("inner first", assets[::-1])]
        for name, ordered_assets in cases:
            with self.subTest(name):
                # given
                Location.objects.exclude(id=self.station.id).delete()
                self._mock_assets(*ordered_assets)
                # when
                self.owner.update_locations_esi()
                # then
                outer = Location.objects.get(id=1001)
                self.assertEqual(outer.parent, self.station)
                self.assertEqual(outer.eve_type, self.item_type)
                inner = Location.objects.get(id=1002)
                self.assertEqual(inner.parent, outer)
                self.assertEqual(inner.eve_type, self.item_type)


class TestOwner_UpdateBlueprintsESI(TestCaseWithClearCache):
    @pook.on
    def test_should_create_new_for_corporation(self):
        # given
        owner = OwnerCorporationFactory()
        location = LocationStationFactory()
        item_type = FrigateBlueprintTypeFactory()
        item_id = 1_008_000_000_001
        quantity = 3
        material_efficiency = 0
        time_efficiency = 0
        runs = 100
        pook.get(
            make_esi_url(
                f"corporations/{owner.corporation_strict.corporation_id}/blueprints"
            ),
            response_headers={"X-Pages": "1"},
            reply=HTTPStatus.OK,
            response_json=[
                {
                    "item_id": item_id,
                    "location_flag": "Hangar",
                    "location_id": location.id,
                    "material_efficiency": material_efficiency,
                    "quantity": quantity,
                    "runs": runs,
                    "time_efficiency": time_efficiency,
                    "type_id": item_type.id,
                },
            ],
        )

        # when
        owner.update_blueprints_esi()

        # then
        self.assertEqual(owner.blueprints.count(), 1)
        obj: Blueprint = owner.blueprints.first()
        self.assertEqual(obj.item_id, item_id)
        self.assertEqual(obj.eve_type, item_type)
        self.assertEqual(obj.location_flag, Blueprint.LocationFlag.HANGAR)
        self.assertEqual(obj.location, location)
        self.assertEqual(obj.material_efficiency, material_efficiency)
        self.assertEqual(obj.quantity, quantity)
        self.assertEqual(obj.runs, runs)
        self.assertEqual(obj.time_efficiency, time_efficiency)

    @pook.on
    def test_should_create_new_for_character(self):
        # given
        owner = OwnerCharacterFactory()
        location = LocationStationFactory()
        item_type = FrigateBlueprintTypeFactory()
        item_id = 1_008_000_000_001
        quantity = 3
        material_efficiency = 0
        time_efficiency = 0
        runs = 100
        pook.get(
            make_esi_url(
                f"characters/{owner.eve_character_strict.character_id}/blueprints"
            ),
            response_headers={"X-Pages": "1"},
            reply=HTTPStatus.OK,
            response_json=[
                {
                    "item_id": item_id,
                    "location_flag": "Hangar",
                    "location_id": location.id,
                    "material_efficiency": material_efficiency,
                    "quantity": quantity,
                    "runs": runs,
                    "time_efficiency": time_efficiency,
                    "type_id": item_type.id,
                },
            ],
        )

        # when
        owner.update_blueprints_esi()

        # then
        self.assertEqual(owner.blueprints.count(), 1)
        obj: Blueprint = owner.blueprints.first()
        self.assertEqual(obj.item_id, item_id)
        self.assertEqual(obj.eve_type, item_type)
        self.assertEqual(obj.location_flag, Blueprint.LocationFlag.HANGAR)
        self.assertEqual(obj.location, location)
        self.assertEqual(obj.material_efficiency, material_efficiency)
        self.assertEqual(obj.quantity, quantity)
        self.assertEqual(obj.runs, runs)
        self.assertEqual(obj.time_efficiency, time_efficiency)

    @pook.on
    def test_should_update_existing_blueprints(self):
        # given
        owner = OwnerCharacterFactory()
        bp_1 = BlueprintFactory(owner=owner, runs=10)
        quantity = 3
        material_efficiency = 0
        time_efficiency = 0
        location_flag = Blueprint.LocationFlag.CARGO
        runs = 100
        location = LocationStationFactory()
        pook.get(
            make_esi_url(
                f"characters/{owner.eve_character_strict.character_id}/blueprints"
            ),
            response_headers={"X-Pages": "1"},
            reply=HTTPStatus.OK,
            response_json=[
                {
                    "item_id": bp_1.item_id,
                    "location_flag": location_flag,
                    "location_id": location.id,
                    "material_efficiency": material_efficiency,
                    "quantity": quantity,
                    "runs": runs,
                    "time_efficiency": time_efficiency,
                    "type_id": bp_1.eve_type.id,
                }
            ],
        )

        # when
        owner.update_blueprints_esi()

        # then
        self.assertEqual(owner.blueprints.count(), 1)
        bp_2: Blueprint = owner.blueprints.first()
        self.assertEqual(bp_2.item_id, bp_1.item_id)
        self.assertEqual(bp_2.eve_type, bp_1.eve_type)
        self.assertEqual(bp_2.location_flag, location_flag)
        self.assertEqual(bp_2.location, location)
        self.assertEqual(bp_2.material_efficiency, material_efficiency)
        self.assertEqual(bp_2.quantity, quantity)
        self.assertEqual(bp_2.runs, runs)
        self.assertEqual(bp_2.time_efficiency, time_efficiency)

    @pook.on
    def test_should_update_existing_blueprints_when_owner_changed(self):
        # given
        owner = OwnerCharacterFactory()
        bp_1 = BlueprintFactory(runs=10)
        quantity = 3
        material_efficiency = 0
        time_efficiency = 0
        location_flag = Blueprint.LocationFlag.CARGO
        runs = 100
        location = LocationStationFactory()
        pook.get(
            make_esi_url(
                f"characters/{owner.eve_character_strict.character_id}/blueprints"
            ),
            response_headers={"X-Pages": "1"},
            reply=HTTPStatus.OK,
            response_json=[
                {
                    "item_id": bp_1.item_id,
                    "location_flag": location_flag,
                    "location_id": location.id,
                    "material_efficiency": material_efficiency,
                    "quantity": quantity,
                    "runs": runs,
                    "time_efficiency": time_efficiency,
                    "type_id": bp_1.eve_type.id,
                }
            ],
        )

        # when
        owner.update_blueprints_esi()

        # then
        self.assertEqual(owner.blueprints.count(), 1)
        bp_2: Blueprint = owner.blueprints.first()
        self.assertEqual(bp_2.item_id, bp_1.item_id)
        self.assertEqual(bp_2.eve_type, bp_1.eve_type)
        self.assertEqual(bp_2.location_flag, location_flag)
        self.assertEqual(bp_2.location, location)
        self.assertEqual(bp_2.material_efficiency, material_efficiency)
        self.assertEqual(bp_2.quantity, quantity)
        self.assertEqual(bp_2.runs, runs)
        self.assertEqual(bp_2.time_efficiency, time_efficiency)
        self.assertEqual(bp_2.owner, owner)

    @pook.on
    def test_should_remove_stale_blueprints(self):
        # given
        owner = OwnerCharacterFactory()
        BlueprintFactory(owner=owner)  # stale
        item_id = 1_008_000_000_001
        pook.get(
            make_esi_url(
                f"characters/{owner.eve_character_strict.character_id}/blueprints"
            ),
            response_headers={"X-Pages": "1"},
            reply=HTTPStatus.OK,
            response_json=[
                {
                    "item_id": item_id,
                    "location_flag": "Hangar",
                    "location_id": LocationStationFactory().id,
                    "material_efficiency": 0,
                    "quantity": 3,
                    "runs": 100,
                    "time_efficiency": 0,
                    "type_id": FrigateBlueprintTypeFactory().id,
                },
            ],
        )

        # when
        owner.update_blueprints_esi()

        # then
        self.assertSetEqual(extract(owner.blueprints, "item_id"), {item_id})


class TestOwner_UpdateBlueprintsESI_Conversions(TestCaseWithClearCache):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.owner = OwnerCharacterFactory()
        cls.location = LocationStationFactory()
        cls.eve_type = FrigateBlueprintTypeFactory()

    def _mock_blueprint(self, **kwargs):
        data = {
            "item_id": 1_008_000_000_001,
            "location_flag": "Hangar",
            "location_id": self.location.id,
            "material_efficiency": 10,
            "quantity": 1,
            "runs": 100,
            "time_efficiency": 20,
            "type_id": self.eve_type.id,
        }
        character_id = self.owner.eve_character_strict.character_id
        pook.get(
            make_esi_url(f"characters/{character_id}/blueprints"),
            response_headers={"X-Pages": "1"},
            reply=HTTPStatus.OK,
            response_json=[data | kwargs],
        )

    @pook.on
    def test_should_store_original(self):
        # given
        self._mock_blueprint(quantity=-1, runs=-1)
        # when
        self.owner.update_blueprints_esi()
        # then
        obj: Blueprint = self.owner.blueprints.get()
        self.assertIsNone(obj.runs)
        self.assertTrue(obj.is_original)
        self.assertEqual(obj.quantity, 1)

    @pook.on
    def test_should_store_copy(self):
        # given
        self._mock_blueprint(quantity=-2, runs=5)
        # when
        self.owner.update_blueprints_esi()
        # then
        obj: Blueprint = self.owner.blueprints.get()
        self.assertEqual(obj.runs, 5)
        self.assertFalse(obj.is_original)
        self.assertEqual(obj.quantity, 1)


class TestBlueprint_IconUrl(NoSocketsTestCase):
    def test_should_return_icon_for_originals_and_copies(self):
        cases = [("original", None, "bp"), ("copy", 5, "bpc")]
        for name, runs, want in cases:
            with self.subTest(name):
                blueprint = BlueprintFactory(runs=runs)
                # when
                result = blueprint.icon_url(size=32)
                # then
                self.assertIn(f"/{want}?size=32", result)


class TestBlueprint_LocationFlag(NoSocketsTestCase):
    def test_should_convert_esi_data(self):
        cases = [
            ("CorpSAG1", Blueprint.LocationFlag.CORP_S_A_G_1),
            ("NewUnknownFlag", Blueprint.LocationFlag.UNDEFINED),
        ]
        for data, want in cases:
            with self.subTest(data=data):
                # when
                got = Blueprint.LocationFlag.from_esi_data(data)
                # then
                self.assertEqual(got, want)


class TestBlueprint_IsRequestable(NoSocketsTestCase):
    def test_should_be_requestable_only_when_someone_can_handle_requests(self):
        manager = UserMainFactory(
            permissions__=["blueprints.basic_access", "blueprints.manage_requests"]
        )
        member = UserMainDefaultFactory()
        requester = UserMainDefaultFactory()
        cases = [
            ("personal with approver", OwnerCharacterFactory(user=manager), True),
            ("personal without approver", OwnerCharacterFactory(user=member), False),
            ("corporate with approver", OwnerCorporationFactory(user=manager), True),
            ("corporate without approver", OwnerCorporationFactory(user=member), False),
        ]
        for name, owner, want in cases:
            with self.subTest(name):
                # given
                blueprint = BlueprintFactory(owner=owner, runs=None)
                # when/then
                self.assertIs(blueprint.is_requestable_by(requester), want)
                # the rule must match who can handle the request
                self.assertIs(Request(blueprint=blueprint).approvers().exists(), want)


class TestOwner_UpdateIndustryJobsEsi(TestCaseWithClearCache):
    @pook.on
    def test_should_create_new_for_corporations(self):
        # given
        owner = OwnerCorporationFactory()
        bp = BlueprintFactory(owner=owner)
        end_date = now() + dt.timedelta(hours=3)
        installer = EveCharacterFactory()
        job_id = 42
        location = LocationStationFactory()
        runs = 100
        start_date = now()
        status = "active"
        duration = int((end_date - start_date).total_seconds())
        pook.get(
            make_esi_url(
                f"corporations/{owner.corporation_strict.corporation_id}/industry/jobs"
            ),
            response_headers={"X-Pages": "1"},
            reply=HTTPStatus.OK,
            response_json=[
                {
                    "activity_id": 1,
                    "blueprint_id": bp.item_id,
                    "blueprint_location_id": bp.location.id,
                    "blueprint_type_id": bp.eve_type.id,
                    "duration": duration,
                    "end_date": end_date.isoformat(),
                    "facility_id": location.id,
                    "installer_id": installer.character_id,
                    "job_id": job_id,
                    "location_id": location.id,
                    "output_location_id": location.id,
                    "runs": runs,
                    "start_date": start_date.isoformat(),
                    "status": status,
                }
            ],
        )

        # when
        owner.update_industry_jobs_esi()

        # then
        self.assertEqual(owner.jobs.count(), 1)
        obj: IndustryJob = owner.jobs.first()
        self.assertEqual(obj.activity, IndustryJob.Activity.MANUFACTURING)
        self.assertEqual(obj.blueprint, bp)
        self.assertEqual(obj.end_date, end_date)
        self.assertEqual(obj.id, job_id)
        self.assertEqual(obj.installer, installer)
        self.assertEqual(obj.location, location)
        self.assertEqual(obj.runs, runs)
        self.assertEqual(obj.start_date, start_date)
        self.assertEqual(obj.status, status)

    @pook.on
    def test_should_create_new_for_characters(self):
        # given
        owner = OwnerCharacterFactory()
        bp = BlueprintFactory(owner=owner)
        end_date = now() + dt.timedelta(hours=3)
        installer = EveCharacterFactory()
        job_id = 42
        location = LocationStationFactory()
        runs = 100
        start_date = now()
        status = "active"
        duration = int((end_date - start_date).total_seconds())
        pook.get(
            make_esi_url(
                f"characters/{owner.eve_character_strict.character_id}/industry/jobs"
            ),
            reply=HTTPStatus.OK,
            response_json=[
                {
                    "activity_id": 1,
                    "blueprint_id": bp.item_id,
                    "blueprint_location_id": bp.location.id,
                    "blueprint_type_id": bp.eve_type.id,
                    "duration": duration,
                    "end_date": end_date.isoformat(),
                    "facility_id": location.id,
                    "installer_id": installer.character_id,
                    "job_id": job_id,
                    "output_location_id": location.id,
                    "runs": runs,
                    "start_date": start_date.isoformat(),
                    "station_id": location.id,
                    "status": status,
                }
            ],
        )

        # when
        owner.update_industry_jobs_esi()

        # then
        self.assertEqual(owner.jobs.count(), 1)
        obj: IndustryJob = owner.jobs.first()
        self.assertEqual(obj.activity, IndustryJob.Activity.MANUFACTURING)
        self.assertEqual(obj.blueprint, bp)
        self.assertEqual(obj.end_date, end_date)
        self.assertEqual(obj.id, job_id)
        self.assertEqual(obj.installer, installer)
        self.assertEqual(obj.location, location)
        self.assertEqual(obj.runs, runs)
        self.assertEqual(obj.start_date, start_date)
        self.assertEqual(obj.status, status)

    @pook.on
    def test_should_update_existing_jobs(self):
        # given
        owner = OwnerCharacterFactory()
        job = IndustryJobFactory(owner=owner)
        status_2 = "delivered"
        pook.get(
            make_esi_url(
                f"characters/{owner.eve_character_strict.character_id}/industry/jobs"
            ),
            reply=HTTPStatus.OK,
            response_json=[
                {
                    "activity_id": 1,
                    "blueprint_id": job.blueprint.item_id,
                    "blueprint_location_id": job.blueprint.location.id,
                    "blueprint_type_id": job.blueprint.eve_type.id,
                    "duration": 1,  # not used
                    "end_date": job.end_date.isoformat(),
                    "facility_id": job.location.id,
                    "installer_id": job.installer.character_id,
                    "job_id": job.id,
                    "output_location_id": job.location.id,
                    "runs": job.runs,
                    "start_date": job.start_date.isoformat(),
                    "station_id": job.location.id,
                    "status": status_2,
                }
            ],
        )

        # when
        owner.update_industry_jobs_esi()

        # then
        self.assertEqual(owner.jobs.count(), 1)
        obj: IndustryJob = owner.jobs.first()
        self.assertEqual(obj.activity, IndustryJob.Activity.MANUFACTURING)
        self.assertEqual(obj.blueprint, job.blueprint)
        self.assertEqual(obj.end_date, job.end_date)
        self.assertEqual(obj.id, job.id)
        self.assertEqual(obj.installer, job.installer)
        self.assertEqual(obj.location, job.location)
        self.assertEqual(obj.runs, job.runs)
        self.assertEqual(obj.start_date, job.start_date)
        self.assertEqual(obj.status, status_2)

    @pook.on
    def test_should_delete_stale_jobs(self):
        # given
        owner = OwnerCharacterFactory()
        IndustryJobFactory(owner=owner)  # stale
        job_id = 42
        bp = BlueprintFactory(owner=owner)
        end_date = now() + dt.timedelta(hours=3)
        installer = EveCharacterFactory()
        location = LocationStationFactory()
        start_date = now()
        duration = int((end_date - start_date).total_seconds())
        pook.get(
            make_esi_url(
                f"characters/{owner.eve_character_strict.character_id}/industry/jobs"
            ),
            reply=HTTPStatus.OK,
            response_json=[
                {
                    "activity_id": 1,
                    "blueprint_id": bp.item_id,
                    "blueprint_location_id": bp.location.id,
                    "blueprint_type_id": bp.eve_type.id,
                    "duration": duration,
                    "end_date": end_date.isoformat(),
                    "facility_id": location.id,
                    "installer_id": installer.character_id,
                    "job_id": job_id,
                    "output_location_id": location.id,
                    "runs": 100,
                    "start_date": start_date.isoformat(),
                    "station_id": location.id,
                    "status": "active",
                }
            ],
        )

        # when
        owner.update_industry_jobs_esi()

        # then
        self.assertSetEqual(extract(owner.jobs, "id"), {job_id})

    @pook.on
    def test_should_skip_jobs_with_unknown_blueprints(self):
        # given
        owner = OwnerCharacterFactory()
        installer = EveCharacterFactory()
        location = LocationStationFactory()
        job_id_1 = 42
        job_id_2 = 43
        bp_2 = BlueprintFactory(owner=owner, location=location)
        end_date = now() + dt.timedelta(hours=3)
        start_date = now()
        duration = int((end_date - start_date).total_seconds())
        pook.get(
            make_esi_url(
                f"characters/{owner.eve_character_strict.character_id}/industry/jobs"
            ),
            reply=HTTPStatus.OK,
            response_json=[
                {
                    "activity_id": 1,
                    "blueprint_id": 666,
                    "blueprint_location_id": location.id,
                    "blueprint_type_id": FrigateBlueprintTypeFactory().id,
                    "duration": duration,
                    "end_date": end_date.isoformat(),
                    "facility_id": location.id,
                    "installer_id": installer.character_id,
                    "job_id": job_id_1,
                    "output_location_id": location.id,
                    "runs": 100,
                    "start_date": start_date.isoformat(),
                    "station_id": location.id,
                    "status": "active",
                },
                {
                    "activity_id": 1,
                    "blueprint_id": bp_2.item_id,
                    "blueprint_location_id": bp_2.location.id,
                    "blueprint_type_id": bp_2.eve_type.id,
                    "duration": duration,
                    "end_date": end_date.isoformat(),
                    "facility_id": location.id,
                    "installer_id": installer.character_id,
                    "job_id": job_id_2,
                    "output_location_id": location.id,
                    "runs": 100,
                    "start_date": start_date.isoformat(),
                    "station_id": location.id,
                    "status": "active",
                },
            ],
        )

        # when
        owner.update_industry_jobs_esi()

        # then
        self.assertSetEqual(extract(owner.jobs, "id"), {job_id_2})

    @pook.on
    def test_should_skip_jobs_with_blueprints_owner_by_others(self):
        # given
        owner = OwnerCharacterFactory()
        installer = EveCharacterFactory()
        location = LocationStationFactory()
        job_id_1 = 42
        bp_1 = BlueprintFactory(location=location)
        job_id_2 = 43
        bp_2 = BlueprintFactory(owner=owner, location=location)
        end_date = now() + dt.timedelta(hours=3)
        start_date = now()
        duration = int((end_date - start_date).total_seconds())
        pook.get(
            make_esi_url(
                f"characters/{owner.eve_character_strict.character_id}/industry/jobs"
            ),
            reply=HTTPStatus.OK,
            response_json=[
                {
                    "activity_id": 1,
                    "blueprint_id": bp_1.item_id,
                    "blueprint_location_id": location.id,
                    "blueprint_type_id": FrigateBlueprintTypeFactory().id,
                    "duration": duration,
                    "end_date": end_date.isoformat(),
                    "facility_id": location.id,
                    "installer_id": installer.character_id,
                    "job_id": job_id_1,
                    "output_location_id": location.id,
                    "runs": 100,
                    "start_date": start_date.isoformat(),
                    "station_id": location.id,
                    "status": "active",
                },
                {
                    "activity_id": 1,
                    "blueprint_id": bp_2.item_id,
                    "blueprint_location_id": bp_2.location.id,
                    "blueprint_type_id": bp_2.eve_type.id,
                    "duration": duration,
                    "end_date": end_date.isoformat(),
                    "facility_id": location.id,
                    "installer_id": installer.character_id,
                    "job_id": job_id_2,
                    "output_location_id": location.id,
                    "runs": 100,
                    "start_date": start_date.isoformat(),
                    "station_id": location.id,
                    "status": "active",
                },
            ],
        )

        # when
        owner.update_industry_jobs_esi()

        # then
        self.assertSetEqual(extract(owner.jobs, "id"), {job_id_2})

    @pook.on
    def test_should_reset_existing_blueprint_relation(self):
        # given
        owner = OwnerCharacterFactory()
        installer = EveCharacterFactory()
        location = LocationStationFactory()
        bp = BlueprintFactory(owner=owner, location=location)
        stale_job = IndustryJobFactory(blueprint=bp, location=location)
        job_id = 42
        end_date = now() + dt.timedelta(hours=3)
        start_date = now()
        duration = int((end_date - start_date).total_seconds())
        pook.get(
            make_esi_url(
                f"characters/{owner.eve_character_strict.character_id}/industry/jobs"
            ),
            reply=HTTPStatus.OK,
            response_json=[
                {
                    "activity_id": 1,
                    "blueprint_id": bp.item_id,
                    "blueprint_location_id": bp.location.id,
                    "blueprint_type_id": bp.eve_type.id,
                    "duration": duration,
                    "end_date": end_date.isoformat(),
                    "facility_id": location.id,
                    "installer_id": installer.character_id,
                    "job_id": job_id,
                    "output_location_id": location.id,
                    "runs": 100,
                    "start_date": start_date.isoformat(),
                    "station_id": location.id,
                    "status": "active",
                },
            ],
        )

        # when
        owner.update_industry_jobs_esi()

        # then
        self.assertSetEqual(extract(owner.jobs, "id"), {job_id})
        self.assertFalse(IndustryJob.objects.filter(id=stale_job.id).exists())

    @pook.on
    def test_should_create_missing_character(self):
        # given
        owner = OwnerCharacterFactory()
        installer_id = 90_000_042
        location = LocationStationFactory()
        bp = BlueprintFactory(owner=owner, location=location)
        job_id = 42
        end_date = now() + dt.timedelta(hours=3)
        start_date = now()
        duration = int((end_date - start_date).total_seconds())
        pook.get(
            make_esi_url(
                f"characters/{owner.eve_character_strict.character_id}/industry/jobs"
            ),
            reply=HTTPStatus.OK,
            response_json=[
                {
                    "activity_id": 1,
                    "blueprint_id": bp.item_id,
                    "blueprint_location_id": bp.location.id,
                    "blueprint_type_id": bp.eve_type.id,
                    "duration": duration,
                    "end_date": end_date.isoformat(),
                    "facility_id": location.id,
                    "installer_id": installer_id,
                    "job_id": job_id,
                    "output_location_id": location.id,
                    "runs": 100,
                    "start_date": start_date.isoformat(),
                    "station_id": location.id,
                    "status": "active",
                },
            ],
        )

        # when
        with patch(MODELS_PATH + ".EveCharacter.objects.create_character") as m:
            m.side_effect = lambda character_id: EveCharacterFactory(
                character_id=character_id
            )
            owner.update_industry_jobs_esi()

        # then
        m.assert_called_once_with(installer_id)
        job = owner.jobs.get()
        self.assertEqual(job.id, job_id)
        self.assertEqual(job.installer.character_id, installer_id)

    def test_should_not_update_jobs_when_owner_is_inactive(self):
        # given
        owner = OwnerCharacterFactory(is_active=False)
        job = IndustryJobFactory(owner=owner)
        # when
        with patch.object(Owner, "_fetch_personal_industry_jobs") as mock_fetch:
            owner.update_industry_jobs_esi()
        # then
        self.assertFalse(mock_fetch.called)
        self.assertSetEqual(extract(owner.jobs, "id"), {job.id})


class TestOwner_ValidToken(NoSocketsTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.owner = OwnerCharacterFactory()

    def test_should_return_valid_token(self):
        # when
        result = self.owner.valid_token(["esi-characters.read_blueprints.v1"])
        # then
        self.assertIsInstance(result, Token)

    def test_should_raise_error_when_no_token_with_requested_scope_found(self):
        # when/then
        with self.assertRaises(TokenError):
            self.owner.valid_token(["unknown-scope"])

    def test_should_raise_error_when_owner_has_no_character(self):
        # given
        owner = OwnerCharacterFactory(character=None)
        # when/then
        with self.assertRaises(TokenError):
            owner.valid_token(["esi-characters.read_blueprints.v1"])


class TestRequest_Providers(NoSocketsTestCase):
    def test_should_return_users_who_can_provide_the_blueprint(self):
        # given
        user = UserMainCorporationFactory()
        corporation = user.profile.main_character.corporation
        corporation_mate = UserMainFactory(
            main_character__character=EveCharacterFactory(corporation=corporation)
        )
        UserMainFactory()  # outsider
        cases = [
            (
                "corporate",
                OwnerCorporationFactory(user=user),
                [user, corporation_mate],
            ),
            ("personal", OwnerCharacterFactory(user=user), [user]),
            ("no character", OwnerCharacterFactory(character=None), []),
        ]
        for name, owner, want in cases:
            with self.subTest(name):
                req = RequestFactory(blueprint=BlueprintFactory(owner=owner))
                # when
                got = req.providers()
                # then
                self.assertCountEqual(got, want)


class TestRequest_Approvers(NoSocketsTestCase):
    def test_should_return_approvers_who_can_provide_the_blueprint_only(self):
        # given
        permissions = ["blueprints.basic_access", "blueprints.manage_requests"]
        owner = OwnerCorporationFactory()
        approver = UserMainFactory(
            main_character__character=EveCharacterFactory(
                corporation=owner.corporation
            ),
            permissions__=permissions,
        )
        UserMainFactory(permissions__=permissions)  # approver of other corporation
        UserMainFactory(is_superuser=True)
        req = RequestFactory(blueprint=BlueprintFactory(owner=owner))
        # when
        got = req.approvers()
        # then
        self.assertCountEqual(got, [approver])


class TestRequest_MarkRequest(NoSocketsTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        permissions = ["blueprints.basic_access", "blueprints.manage_requests"]
        cls.user_requestor = UserMainDefaultFactory()
        cls.user_outsider = UserMainFactory(permissions__=permissions)

        cls.user_corporation = UserMainCorporationFactory()
        corporation = cls.user_corporation.profile.main_character.corporation
        cls.user_corporation_mate = UserMainFactory(
            main_character__character=EveCharacterFactory(corporation=corporation),
            permissions__=permissions,
        )
        cls.corporate_blueprint = BlueprintFactory(
            owner=OwnerCorporationFactory(user=cls.user_corporation)
        )

        cls.user_personal = UserMainDefaultFactory(permissions__=permissions)
        corporation = cls.user_personal.profile.main_character.corporation
        cls.user_personal_mate = UserMainFactory(
            main_character__character=EveCharacterFactory(corporation=corporation),
            permissions__=permissions,
        )
        cls.personal_blueprint = BlueprintFactory(
            owner=OwnerCharacterFactory(user=cls.user_personal)
        )

    def test_should_allow_approvers(self):
        cases = [
            (
                "corporation member",
                self.corporate_blueprint,
                self.user_corporation_mate,
            ),
            ("personal owner", self.personal_blueprint, self.user_personal),
        ]
        for name, blueprint, user in cases:
            with self.subTest(name):
                # given
                req = RequestFactory(
                    blueprint=blueprint, requesting_user=self.user_requestor
                )
                # when
                result = req.mark_request(
                    user=user, status=Request.STATUS_FULFILLED, closed=True
                )
                # then
                self.assertTrue(result)
                req.refresh_from_db()
                self.assertEqual(req.status, Request.STATUS_FULFILLED)
                self.assertEqual(req.fulfulling_user, user)
                self.assertIsNotNone(req.closed_at)

    def test_should_refuse_other_users(self):
        cases = [
            ("outsider / corporate", self.corporate_blueprint, self.user_outsider),
            ("outsider / personal", self.personal_blueprint, self.user_outsider),
            ("requestor / corporate", self.corporate_blueprint, self.user_requestor),
            ("requestor / personal", self.personal_blueprint, self.user_requestor),
            ("corp mate / personal", self.personal_blueprint, self.user_personal_mate),
            (
                "member without permission / corporate",
                self.corporate_blueprint,
                self.user_corporation,
            ),
        ]
        for name, blueprint, user in cases:
            with self.subTest(name):
                # given
                req = RequestFactory(
                    blueprint=blueprint, requesting_user=self.user_requestor
                )
                # when
                result = req.mark_request(
                    user=user, status=Request.STATUS_FULFILLED, closed=True
                )
                # then
                self.assertFalse(result)
                req.refresh_from_db()
                self.assertEqual(req.status, Request.STATUS_OPEN)
                self.assertIsNone(req.fulfulling_user)
                self.assertIsNone(req.closed_at)

    def test_should_refuse_changes_to_closed_requests(self):
        cases = [
            (Request.STATUS_OPEN, False),
            (Request.STATUS_IN_PROGRESS, False),
            (Request.STATUS_FULFILLED, True),
            (Request.STATUS_CANCELLED, True),
        ]
        for status, closed in cases:
            with self.subTest(status=status):
                # given
                closed_at = now() - dt.timedelta(days=1)
                req = RequestFactory(
                    blueprint=self.corporate_blueprint,
                    requesting_user=self.user_requestor,
                    status=Request.STATUS_FULFILLED,
                    fulfulling_user=self.user_corporation,
                    closed_at=closed_at,
                )
                # when
                result = req.mark_request(
                    user=self.user_corporation_mate, status=status, closed=closed
                )
                # then
                self.assertFalse(result)
                req.refresh_from_db()
                self.assertEqual(req.status, Request.STATUS_FULFILLED)
                self.assertEqual(req.fulfulling_user, self.user_corporation)
                self.assertEqual(req.closed_at, closed_at)

    def test_should_allow_only_requestor_when_requestor_can_edit(self):
        cases = [
            ("requestor", self.user_requestor, True, Request.STATUS_CANCELLED),
            ("outsider", self.user_outsider, False, Request.STATUS_OPEN),
        ]
        for name, user, want_result, want_status in cases:
            with self.subTest(name):
                # given
                req = RequestFactory(
                    blueprint=self.corporate_blueprint,
                    requesting_user=self.user_requestor,
                )
                # when
                result = req.mark_request(
                    user=user,
                    status=Request.STATUS_CANCELLED,
                    closed=True,
                    can_requestor_edit=True,
                )
                # then
                self.assertIs(result, want_result)
                req.refresh_from_db()
                self.assertEqual(req.status, want_status)
