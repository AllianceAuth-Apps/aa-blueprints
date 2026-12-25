from itertools import product
from unittest.mock import patch

from django.urls import reverse

from app_utils.testdata_factories import (
    EveCharacterFactory,
    EveCorporationInfoFactory,
    UserMainFactory,
)
from app_utils.testing import NoSocketsTestCase

from blueprints.models import Blueprint, Location
from blueprints.tests.testdata.factory import (
    BlueprintFactory,
    IndustryJobFactory,
    LocationItemFactory,
    LocationStationFactory,
    OwnerCharacterFactory,
    OwnerCorporationFactory,
    RequestFactory,
    UserMainDefaultFactory,
)


class AdminTestCase(NoSocketsTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.superuser = UserMainFactory(is_staff=True, is_superuser=True)

    def setUp(self):
        self.client.force_login(self.superuser)

    def get_results(self, model_name: str, **params) -> list:
        """Return the objects shown on the list page of a model."""
        response = self.client.get(
            reverse(f"admin:blueprints_{model_name}_changelist"), data=params
        )
        self.assertEqual(response.status_code, 200)
        return list(response.context["cl"].result_list)


class TestBlueprintAdmin(AdminTestCase):
    def test_should_filter_blueprints(self):
        # given
        original = BlueprintFactory(
            location=LocationStationFactory(name="Alpha"),
            location_flag=Blueprint.LocationFlag.HANGAR,
            runs=None,
        )
        copy = BlueprintFactory(
            location=LocationStationFactory(name="Bravo"),
            location_flag=Blueprint.LocationFlag.CARGO,
            runs=5,
        )
        cases = [
            ({}, [original, copy]),
            ({"is_bpo": "yes"}, [original]),
            ({"is_bpo": "no"}, [copy]),
            ({"location_name": "Alpha"}, [original]),
            ({"location_flag": "Cargo"}, [copy]),
        ]
        for params, want in cases:
            with self.subTest(params=params):
                # when
                got = self.get_results("blueprint", **params)
                # then
                self.assertCountEqual(got, want)

    def test_should_sort_blueprints_by_owner(self):
        # given
        character = EveCharacterFactory(
            character_name="Bruce Wayne",
            corporation=EveCorporationInfoFactory(corporation_name="Wayne Enterprises"),
        )
        user = UserMainDefaultFactory(main_character__character=character)
        corporate = BlueprintFactory(owner=OwnerCorporationFactory(user=user))
        personal = BlueprintFactory(owner=OwnerCharacterFactory(user=user))
        cases = [("2", [personal, corporate]), ("-2", [corporate, personal])]
        for order, want in cases:
            with self.subTest(order=order):
                # when
                got = self.get_results("blueprint", o=order)
                # then
                self.assertEqual(got, want)


class TestLocationAdmin(AdminTestCase):
    def test_should_filter_locations(self):
        # given
        station = LocationStationFactory(name="Alpha")
        container = LocationItemFactory(name="", parent=station)
        BlueprintFactory(location=container)
        cases = [
            ({}, [station, container]),
            ({"has_blueprints": "yes"}, [container]),
            ({"has_blueprints": "no"}, [station]),
            ({"has_name": "yes"}, [station]),
            ({"has_name": "no"}, [container]),
        ]
        self.assertEqual(Location.objects.count(), 2)
        for params, want in cases:
            with self.subTest(params=params):
                # when
                got = self.get_results("location", **params)
                # then
                self.assertCountEqual(got, want)


class TestOwnerAdmin(AdminTestCase):
    def _run_action(self, action: str, *owners, order: str = ""):
        response = self.client.post(
            reverse("admin:blueprints_owner_changelist") + f"?o={order}",
            data={"action": action, "_selected_action": [obj.pk for obj in owners]},
        )
        self.assertEqual(response.status_code, 302)

    def test_should_show_owners(self):
        # given
        owners = [OwnerCharacterFactory(), OwnerCorporationFactory()]
        # when
        got = self.get_results("owner")
        # then
        self.assertCountEqual(got, owners)

    def test_should_sort_owners_by_name(self):
        # given
        character = EveCharacterFactory(
            character_name="Bruce Wayne",
            corporation=EveCorporationInfoFactory(corporation_name="Wayne Enterprises"),
        )
        user = UserMainDefaultFactory(main_character__character=character)
        personal = OwnerCharacterFactory(user=user)
        corporate = OwnerCorporationFactory(user=user)
        cases = [("1", [personal, corporate]), ("-1", [corporate, personal])]
        for order, want in cases:
            with self.subTest(order=order):
                # when
                got = self.get_results("owner", o=order)
                # then
                self.assertEqual(got, want)

    def test_should_change_active_state_of_selected_owners_only(self):
        cases = [("activate_owners", True), ("deactivate_owners", False)]
        for action, want in cases:
            with self.subTest(action=action):
                # given
                selected = OwnerCharacterFactory(is_active=not want)
                other = OwnerCharacterFactory(is_active=not want)
                # when
                self._run_action(action, selected)
                # then
                selected.refresh_from_db()
                other.refresh_from_db()
                self.assertIs(selected.is_active, want)
                self.assertIs(other.is_active, not want)

    def test_should_change_active_state_when_list_is_sorted(self):
        actions = [("activate_owners", True), ("deactivate_owners", False)]
        columns = [("name", "1"), ("blueprint count", "5")]
        for (action, want), (column, order) in product(actions, columns):
            with self.subTest(action=action, column=column):
                # given
                owner = OwnerCharacterFactory(is_active=not want)
                # when
                self._run_action(action, owner, order=order)
                # then
                owner.refresh_from_db()
                self.assertIs(owner.is_active, want)

    @patch("blueprints.admin.tasks.update_locations_for_owner")
    def test_should_start_location_update_for_selected_owners_only(self, mock_task):
        # given
        selected = OwnerCharacterFactory()
        OwnerCharacterFactory()
        # when
        self._run_action("update_locations", selected)
        # then
        mock_task.delay.assert_called_once_with(owner_pk=selected.pk)


class TestOtherAdmins(AdminTestCase):
    def test_should_show_requests(self):
        # given
        requests = [
            RequestFactory(),
            RequestFactory(fulfulling_user=UserMainDefaultFactory()),
        ]
        # when
        got = self.get_results("request")
        # then
        self.assertCountEqual(got, requests)

    def test_should_show_requests_of_users_without_main_character(self):
        # given
        requestor, approver = UserMainDefaultFactory(), UserMainDefaultFactory()
        for user in (requestor, approver):
            user.profile.main_character = None
            user.profile.save()
        RequestFactory(requesting_user=requestor, fulfulling_user=approver)
        # when
        response = self.client.get(reverse("admin:blueprints_request_changelist"))
        # then
        self.assertContains(response, requestor.username)
        self.assertContains(response, approver.username)

    def test_should_show_industry_jobs(self):
        # given
        job = IndustryJobFactory()
        # when
        got = self.get_results("industryjob")
        # then
        self.assertEqual(got, [job])
