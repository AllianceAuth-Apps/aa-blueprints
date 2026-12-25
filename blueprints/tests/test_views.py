import datetime as dt
from unittest.mock import Mock, patch

from django.contrib.sessions.middleware import SessionMiddleware
from django.db import connection
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils.timezone import now

from allianceauth.eveonline.models import EveCorporationInfo
from app_utils.testdata_factories import (
    EveCharacterFactory,
    EveCorporationInfoFactory,
    UserMainFactory,
)
from app_utils.testing import NoSocketsTestCase, json_response_to_python

from blueprints.constants import EveGroupId
from blueprints.models import Owner, Request
from blueprints.tests.testdata.factory import (
    BlueprintFactory,
    FrigateBlueprintTypeFactory,
    IndustryJobFactory,
    LocationStationFactory,
    OwnerCharacterFactory,
    OwnerCorporationFactory,
)
from blueprints.tests.testdata.factory import RequestFactory as BlueprintRequestFactory
from blueprints.views.blueprint_list import BlueprintListJson, list_blueprints_ffd
from blueprints.views.regular_views import (
    add_corporation_blueprint_owner,
    add_personal_blueprint_owner,
    list_user_owners,
    remove_owner,
)

VIEWS_PATH = "blueprints.views.regular_views"


def notification_count(user) -> int:
    return user.notification_set.filter(viewed=False).count()


class TestBlueprintsData(NoSocketsTestCase):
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

    def test_blueprints_data(self):
        request = self.factory.get(reverse("blueprints:list_blueprints"))
        request.user = self.user_owner
        response = BlueprintListJson.as_view()(request)
        self.assertEqual(response.status_code, 200)
        data = json_response_to_python(response)["data"]
        self.assertEqual(len(data), 1)
        row = data[0]
        self.assertEqual(row[1], "Mobile Tractor Unit Blueprint")
        self.assertEqual(row[9], "Jita IV - Moon 4 - Caldari Navy Assembly Plant")

    def test_list_user_owners(self):
        request = self.factory.get(reverse("blueprints:list_user_owners"))
        request.user = self.user_owner
        response = list_user_owners(request)
        self.assertEqual(response.status_code, 200)
        data = json_response_to_python(response)
        self.assertEqual(len(data), 1)
        row = data[0]
        self.assertEqual(row["name"], "Lexcorp")
        self.assertEqual(row["type"], "corporate")

    def test_list_user_owners_should_include_personal_owners(self):
        # given
        owner = OwnerCharacterFactory(user=self.user_owner)
        BlueprintFactory(owner=owner)
        OwnerCharacterFactory()  # from another user
        self.client.force_login(self.user_owner)
        # when
        response = self.client.get(reverse("blueprints:list_user_owners"))
        # then
        data = json_response_to_python(response)
        self.assertSetEqual({row["id"] for row in data}, {self.owner.pk, owner.pk})
        row = next(row for row in data if row["id"] == owner.pk)
        self.assertEqual(row["type"], "personal")
        self.assertEqual(row["name"], owner.eve_character_strict.character_name)
        self.assertEqual(row["quantity"], 1)

    @patch(VIEWS_PATH + ".messages")
    def test_remove_owner(self, mock_messages):
        request = self.factory.post(
            reverse("blueprints:remove_owner", args=[self.owner.pk])
        )
        request.user = self.user_owner
        response = remove_owner(request, self.owner.pk)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(mock_messages.info.called)
        self.assertEqual(Owner.objects.filter(pk=self.owner.pk).first(), None)

    def test_should_handle_empty_owner(self):
        # given
        Owner.objects.create()  # empty owner
        request = self.factory.get(reverse("blueprints:list_blueprints"))
        request.user = self.user_owner
        # when
        response = BlueprintListJson.as_view()(request)
        # then
        self.assertEqual(response.status_code, 200)
        data = json_response_to_python(response)["data"]
        self.assertEqual(len(data), 1)
        row = data[0]
        self.assertEqual(row[1], "Mobile Tractor Unit Blueprint")
        self.assertEqual(row[9], "Jita IV - Moon 4 - Caldari Navy Assembly Plant")


class TestRequestLists(NoSocketsTestCase):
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

    def test_should_return_own_open_requests_only(self):
        # given
        req = BlueprintRequestFactory(
            blueprint=self.blueprint, requesting_user=self.user_requestor, runs=5
        )
        BlueprintRequestFactory(
            blueprint=self.blueprint,
            requesting_user=self.user_requestor,
            status=Request.STATUS_FULFILLED,
            closed_at=now() - dt.timedelta(days=1),
        )
        BlueprintRequestFactory(blueprint=self.blueprint)  # from another user
        self.client.force_login(self.user_requestor)
        # when
        response = self.client.get(reverse("blueprints:list_user_requests"))
        # then
        self.assertEqual(response.status_code, 200)
        data = json_response_to_python(response)
        self.assertEqual([row["request_id"] for row in data], [req.pk])
        row = data[0]
        self.assertEqual(row["type_name"], self.blueprint.eve_type.name)
        self.assertEqual(row["location"], "Alpha")
        self.assertEqual(row["runs"], 5)
        self.assertEqual(row["status"], Request.STATUS_OPEN)

    def test_should_return_requests_the_user_can_work_on(self):
        # given
        req_open = BlueprintRequestFactory(blueprint=self.blueprint)
        req_in_progress = BlueprintRequestFactory(
            blueprint=self.blueprint,
            status=Request.STATUS_IN_PROGRESS,
            fulfulling_user=self.user_owner,
        )
        BlueprintRequestFactory(
            blueprint=self.blueprint,
            status=Request.STATUS_IN_PROGRESS,
            fulfulling_user=UserMainFactory(),
        )
        BlueprintRequestFactory()  # for a blueprint of another owner
        self.client.force_login(self.user_owner)
        # when
        response = self.client.get(reverse("blueprints:list_open_requests"))
        # then
        self.assertEqual(response.status_code, 200)
        data = json_response_to_python(response)
        self.assertCountEqual(
            [row["request_id"] for row in data], [req_open.pk, req_in_progress.pk]
        )


class TestBlueprintListFilters(NoSocketsTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        corporation = EveCorporationInfoFactory(corporation_name="Lexcorp")
        cls.user = UserMainFactory(
            main_character__character=EveCharacterFactory(
                character_name="Bruce Wayne", corporation=corporation
            ),
            permissions__=[
                "blueprints.basic_access",
                "blueprints.view_blueprint_locations",
            ],
        )
        cls.original = BlueprintFactory(
            owner=OwnerCorporationFactory(user=cls.user),
            eve_type=FrigateBlueprintTypeFactory(name="Merlin Blueprint"),
            location=LocationStationFactory(name="Jita"),
            material_efficiency=10,
            time_efficiency=20,
            runs=None,
        )
        cls.copy = BlueprintFactory(
            owner=OwnerCharacterFactory(user=cls.user),
            eve_type=FrigateBlueprintTypeFactory(name="Rifter Blueprint"),
            location=LocationStationFactory(name="Amamake"),
            material_efficiency=5,
            time_efficiency=8,
            runs=3,
        )

    def test_should_filter_blueprints(self):
        def column(number: int, value: str, is_regex: bool = False) -> dict:
            params = {f"columns[{number}][search][value]": value}
            if is_regex:
                params[f"columns[{number}][search][regex]"] = "true"
            return params

        cases = [
            ("no filter", {}, {self.original.pk, self.copy.pk}),
            ("search type", {"search[value]": "merlin"}, {self.original.pk}),
            ("owner", column(3, "Lex"), {self.original.pk}),
            ("owner regex", column(3, "^Bruce Wayne$", True), {self.copy.pk}),
            ("material efficiency", column(4, "^5$", True), {self.copy.pk}),
            ("time efficiency", column(5, "^20$", True), {self.original.pk}),
            ("original", column(6, "^yes$", True), {self.original.pk}),
            ("location", column(9, "Ama"), {self.copy.pk}),
        ]
        self.client.force_login(self.user)
        for name, params, want in cases:
            with self.subTest(name):
                # when
                response = self.client.get(
                    reverse("blueprints:list_blueprints"), data=params
                )
                # then
                data = json_response_to_python(response)["data"]
                self.assertSetEqual({int(row[8]) for row in data}, want)


class TestBlueprintListInUse(NoSocketsTestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        cls.user = UserMainFactory(permissions__=["blueprints.basic_access"])
        cls.owner = OwnerCharacterFactory(user=cls.user)
        cls.free = BlueprintFactory(owner=cls.owner)

    def test_should_filter_blueprints(self):
        # given
        used = BlueprintFactory(owner=self.owner)
        IndustryJobFactory(blueprint=used, owner=self.owner)
        self.client.force_login(self.user)
        cases = [
            ("", {self.free.pk, used.pk}),
            ("^yes$", {used.pk}),
            ("^no$", {self.free.pk}),
        ]
        for value, want in cases:
            with self.subTest(value=value):
                # when
                response = self.client.get(
                    reverse("blueprints:list_blueprints"),
                    data={
                        "columns[10][search][value]": value,
                        "columns[10][search][regex]": "true",
                    },
                )
                # then
                data = json_response_to_python(response)["data"]
                self.assertSetEqual({int(row[8]) for row in data}, want)

    def _get_options(self) -> dict:
        response = self.client.get(
            reverse("blueprints:list_blueprints_ffd"), data={"columns": "is_in_use"}
        )
        return json_response_to_python(response)

    def test_should_return_both_filter_options(self):
        # given
        IndustryJobFactory(
            blueprint=BlueprintFactory(owner=self.owner), owner=self.owner
        )
        self.client.force_login(self.user)
        # when
        data = self._get_options()
        # then
        self.assertDictEqual(data, {"is_in_use": ["no", "yes"]})

    def test_should_return_one_filter_option_when_no_blueprint_is_in_use(self):
        # given
        self.client.force_login(self.user)
        # when
        data = self._get_options()
        # then
        self.assertDictEqual(data, {"is_in_use": ["no"]})


class TestBlueprintListCanBeRequested(NoSocketsTestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        corporation = EveCorporationInfoFactory()
        manager = UserMainFactory(
            main_character__character=EveCharacterFactory(corporation=corporation),
            permissions__=["blueprints.basic_access", "blueprints.manage_requests"],
        )
        cls.requester = UserMainFactory(
            main_character__character=EveCharacterFactory(corporation=corporation),
            permissions__=["blueprints.basic_access", "blueprints.request_blueprints"],
        )
        cls.viewer = UserMainFactory(
            main_character__character=EveCharacterFactory(corporation=corporation),
            permissions__=["blueprints.basic_access"],
        )
        cls.owner = OwnerCorporationFactory(user=manager)
        cls.original = BlueprintFactory(owner=cls.owner, runs=None)
        cls.copy = BlueprintFactory(owner=cls.owner, runs=3)

    def _get_rows(self, value: str = "") -> dict:
        response = self.client.get(
            reverse("blueprints:list_blueprints"),
            data={
                "columns[11][search][value]": value,
                "columns[11][search][regex]": "true",
            },
        )
        data = json_response_to_python(response)["data"]
        return {int(row[8]): row[11] for row in data}

    def test_should_filter_for_requesters(self):
        self.client.force_login(self.requester)
        cases = [
            ("", {self.original.pk: "yes", self.copy.pk: "no"}),
            ("^yes$", {self.original.pk: "yes"}),
            ("^no$", {self.copy.pk: "no"}),
        ]
        for value, want in cases:
            with self.subTest(value=value):
                # when/then
                self.assertDictEqual(self._get_rows(value), want)

    def test_should_ignore_filter_without_permission(self):
        # given
        self.client.force_login(self.viewer)
        # when
        rows = self._get_rows("^yes$")
        # then
        self.assertDictEqual(rows, {self.original.pk: "", self.copy.pk: ""})

    def test_should_return_filter_options_for_requesters_only(self):
        for user, want in [(self.requester, ["no", "yes"]), (self.viewer, [])]:
            with self.subTest(want=want):
                self.client.force_login(user)
                # when
                response = self.client.get(
                    reverse("blueprints:list_blueprints_ffd"),
                    data={"columns": "can_be_requested"},
                )
                # then
                data = json_response_to_python(response)
                self.assertDictEqual(data, {"can_be_requested": want})

    def test_should_not_need_more_queries_for_more_blueprints(self):
        # given
        self.client.force_login(self.requester)
        self._get_rows()  # warm up caches
        with CaptureQueriesContext(connection) as before:
            self._get_rows("^yes$")
        BlueprintFactory.create_batch(5, owner=self.owner, runs=None)
        # when
        with CaptureQueriesContext(connection) as after:
            rows = self._get_rows("^yes$")
        # then
        self.assertEqual(len(rows), 6)
        self.assertEqual(len(after), len(before))


class TestBlueprintListSorting(NoSocketsTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        corporation = EveCorporationInfoFactory(corporation_name="Wayne Enterprises")
        cls.user = UserMainFactory(
            main_character__character=EveCharacterFactory(
                character_name="Bruce Wayne", corporation=corporation
            ),
            permissions__=[
                "blueprints.basic_access",
                "blueprints.view_blueprint_locations",
            ],
        )
        # names are in the opposite order of the IDs
        cls.last = BlueprintFactory(
            owner=OwnerCorporationFactory(user=cls.user),
            eve_type=FrigateBlueprintTypeFactory(id=1_000_001, name="Rifter Blueprint"),
            location=LocationStationFactory(id=60_900_001, name="Jita"),
        )
        cls.first = BlueprintFactory(
            owner=OwnerCharacterFactory(user=cls.user),
            eve_type=FrigateBlueprintTypeFactory(id=1_000_002, name="Merlin Blueprint"),
            location=LocationStationFactory(id=60_900_002, name="Amamake"),
        )

    def test_should_sort_by_name(self):
        self.client.force_login(self.user)
        for name, column in [("type", 1), ("owner", 3), ("location", 9)]:
            for direction, want in [
                ("asc", [self.first.pk, self.last.pk]),
                ("desc", [self.last.pk, self.first.pk]),
            ]:
                with self.subTest(name, direction=direction):
                    # when
                    response = self.client.get(
                        reverse("blueprints:list_blueprints"),
                        data={
                            "order[0][column]": column,
                            "order[0][dir]": direction,
                        },
                    )
                    # then
                    data = json_response_to_python(response)["data"]
                    self.assertEqual([int(row[8]) for row in data], want)

    def test_should_sort_by_original(self):
        # given
        original = BlueprintFactory(owner=self.first.owner, runs=None)
        copy = BlueprintFactory(owner=self.first.owner, runs=5)
        self.client.force_login(self.user)
        for direction, want in [
            ("asc", [copy.pk, original.pk]),
            ("desc", [original.pk, copy.pk]),
        ]:
            with self.subTest(direction=direction):
                # when
                response = self.client.get(
                    reverse("blueprints:list_blueprints"),
                    data={"order[0][column]": 6, "order[0][dir]": direction},
                )
                # then
                data = json_response_to_python(response)["data"]
                got = [int(row[8]) for row in data if int(row[8]) in want]
                self.assertEqual(got, want)


class TestBlueprintDetailPermissions(NoSocketsTestCase):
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

    def test_should_refuse_library_data_without_basic_access(self):
        user = UserMainFactory(
            main_character__character=EveCharacterFactory(
                corporation=self.owner.corporation
            )
        )
        self.client.force_login(user)
        # when
        response = self.client.get(reverse("blueprints:list_blueprints"))
        # then
        self.assertEqual(response.status_code, 403)

    def test_should_show_location_in_list_with_permission_only(self):
        cases = [(self.user_full, "Secret Base"), (self.user_restricted, "(Unknown)")]
        for user, want in cases:
            with self.subTest(want=want):
                self.client.force_login(user)
                # when
                response = self.client.get(reverse("blueprints:list_blueprints"))
                # then
                data = json_response_to_python(response)["data"]
                self.assertEqual([row[9] for row in data], [want])

    def test_should_show_which_blueprints_are_in_use_without_job_details(self):
        idle = BlueprintFactory(owner=self.owner)
        self.client.force_login(self.user_restricted)
        # when
        response = self.client.get(
            reverse("blueprints:list_blueprints"),
            data=self._column_params("pk", "is_in_use"),
        )
        # then
        data = json_response_to_python(response)["data"]
        got = {int(row["pk"]): row["is_in_use"] for row in data}
        self.assertEqual(got, {self.blueprint.pk: True, idle.pk: False})

    def test_should_not_return_columns_which_are_not_part_of_the_list(self):
        self.client.force_login(self.user_restricted)
        for column in ["industryjob", "industryjob.installer", "location.name"]:
            with self.subTest(column=column):
                # when
                response = self.client.get(
                    reverse("blueprints:list_blueprints"),
                    data=self._column_params(column),
                )
                # then
                data = json_response_to_python(response)["data"]
                self.assertEqual(data, [{column: ""}])

    @staticmethod
    def _column_params(*columns: str) -> dict:
        """Return the parameters DataTables sends to request columns by name."""
        params = {}
        for number, column in enumerate(columns):
            params[f"columns[{number}][name]"] = column
            params[f"columns[{number}][data]"] = column
        return params

    def test_should_filter_by_location_with_permission_only(self):
        other = BlueprintFactory(
            owner=self.owner, location=LocationStationFactory(name="Jita")
        )
        cases = [
            (self.user_full, {self.blueprint.pk}),
            (self.user_restricted, {self.blueprint.pk, other.pk}),
        ]
        for user, want in cases:
            with self.subTest(want=want):
                self.client.force_login(user)
                # when
                response = self.client.get(
                    reverse("blueprints:list_blueprints"),
                    data={"columns[9][search][value]": "Secret"},
                )
                # then
                data = json_response_to_python(response)["data"]
                self.assertSetEqual({int(row[8]) for row in data}, want)

    def test_should_sort_by_location_with_permission_only(self):
        first_type = BlueprintFactory(
            owner=self.owner,
            eve_type=FrigateBlueprintTypeFactory(name="Merlin Blueprint"),
            location=LocationStationFactory(name="Jita"),
        )
        first_location = BlueprintFactory(
            owner=self.owner,
            eve_type=FrigateBlueprintTypeFactory(name="Rifter Blueprint"),
            location=LocationStationFactory(name="Amamake"),
        )
        cases = [
            ("with permission", self.user_full, [first_location.pk, first_type.pk]),
            ("without", self.user_restricted, [first_type.pk, first_location.pk]),
        ]
        for name, user, want in cases:
            with self.subTest(name):
                self.client.force_login(user)
                # when
                response = self.client.get(
                    reverse("blueprints:list_blueprints"),
                    data={"order[0][column]": 9, "order[0][dir]": "asc"},
                )
                # then
                data = json_response_to_python(response)["data"]
                got = [int(row[8]) for row in data if int(row[8]) in want]
                self.assertEqual(got, want)

    def test_should_return_location_options_with_permission_only(self):
        cases = [(self.user_full, ["Secret Base"]), (self.user_restricted, [])]
        for user, want in cases:
            with self.subTest(want=want):
                self.client.force_login(user)
                # when
                response = self.client.get(
                    reverse("blueprints:list_blueprints_ffd"),
                    data={"columns": "location"},
                )
                # then
                data = json_response_to_python(response)
                self.assertEqual(data, {"location": want})

    def test_should_show_details_in_blueprint_modal_with_permission_only(self):
        cases = [(self.user_full, True), (self.user_restricted, False)]
        for user, is_visible in cases:
            with self.subTest(is_visible=is_visible):
                self.client.force_login(user)
                # when
                response = self.client.get(
                    reverse("blueprints:view_blueprint_modal"),
                    data={"blueprint_id": self.blueprint.pk},
                )
                # then
                self.assertContains(response, self.blueprint.eve_type.name)
                content = response.content.decode()
                self.assertIs("Secret Base" in content, is_visible)
                self.assertIs("Clark Kent" in content, is_visible)

    def test_should_show_location_in_request_modal_with_permission_only(self):
        req = BlueprintRequestFactory(blueprint=self.blueprint)
        cases = [(self.user_full, True), (self.user_restricted, False)]
        for user, is_visible in cases:
            with self.subTest(is_visible=is_visible):
                self.client.force_login(user)
                # when
                response = self.client.get(
                    reverse("blueprints:view_request_modal"),
                    data={"request_id": req.pk},
                )
                # then
                self.assertContains(response, self.blueprint.eve_type.name)
                content = response.content.decode()
                self.assertIs("Secret Base" in content, is_visible)


class TestNameEscaping(NoSocketsTestCase):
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

    def test_should_escape_names_in_library(self):
        # when
        data = self._get("list_blueprints")["data"]
        # then
        self.assertEqual([row[9] for row in data], [self.LOCATION] * 2)
        self.assertCountEqual(
            [row[3]["display"] for row in data],
            [
                f"<span class='fas fa-user'></span>&nbsp;{self.CHARACTER}",
                f"<span class='fas fa-briefcase'></span>&nbsp;{self.CORPORATION}",
            ],
        )

    def test_should_escape_names_in_filter_options(self):
        # when
        data = self._get("list_blueprints_ffd", columns="location,owner")
        # then
        self.assertEqual(
            data,
            {
                "location": [self.LOCATION],
                "owner": [self.CHARACTER, self.CORPORATION],
            },
        )

    def test_should_escape_names_in_requests(self):
        for name in ["list_user_requests", "list_open_requests"]:
            with self.subTest(name=name):
                # when
                data = self._get(name)
                # then
                self.assertCountEqual(
                    [row["owner_name"] for row in data],
                    [self.CHARACTER, self.CORPORATION],
                )
                self.assertEqual(
                    [row["requestor"] for row in data], [self.CHARACTER] * 2
                )

    def test_should_escape_names_in_owners(self):
        # when
        data = self._get("list_user_owners")
        # then
        self.assertCountEqual(
            [row["name"] for row in data], [self.CHARACTER, self.CORPORATION]
        )


class TestListBlueprintsFdd(TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.factory = RequestFactory()

    def test_should_return_list_of_options(self):
        # given
        corporation = EveCorporationInfoFactory(corporation_name="Wayne Technologies")
        user_1001 = UserMainFactory(
            main_character__character=EveCharacterFactory(
                character_name="Bruce Wayne", corporation=corporation
            ),
            permissions__=[
                "blueprints.basic_access",
                "blueprints.add_personal_blueprint_owner",
                "blueprints.view_blueprint_locations",
            ],
        )
        owner_1001 = OwnerCharacterFactory(user=user_1001)
        user_1002 = UserMainFactory(
            main_character__character=EveCharacterFactory(corporation=corporation),
            permissions__=[
                "blueprints.basic_access",
                "blueprints.add_personal_blueprint_owner",
                "blueprints.view_blueprint_locations",
            ],
        )
        owner_1002 = OwnerCorporationFactory(user=user_1002)
        BlueprintFactory(
            location=LocationStationFactory(
                name="Jita IV - Moon 4 - Caldari Navy Assembly Plant"
            ),
            owner=owner_1001,
            runs=10,
            material_efficiency=10,
            time_efficiency=30,
        )
        BlueprintFactory(
            location=LocationStationFactory(name="Amamake - Test Structure Alpha"),
            owner=owner_1002,
            runs=None,
            material_efficiency=20,
            time_efficiency=40,
        )
        request = self.factory.get(
            reverse("blueprints:list_blueprints_ffd")
            + "?columns=location,owner,material_efficiency,time_efficiency,is_original"
        )
        request.user = user_1001

        # when
        response = list_blueprints_ffd(request)

        # then
        self.assertEqual(response.status_code, 200)
        data = json_response_to_python(response)
        self.assertDictEqual(
            data,
            {
                "location": [
                    "Amamake - Test Structure Alpha",
                    "Jita IV - Moon 4 - Caldari Navy Assembly Plant",
                ],
                "owner": ["Bruce Wayne", "Wayne Technologies"],
                "material_efficiency": [10, 20],
                "time_efficiency": [30, 40],
                "is_original": ["no", "yes"],
            },
        )


class TestRequestWorkflow(NoSocketsTestCase):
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

    @patch(VIEWS_PATH + ".messages")
    def test_should_create_new_request(self, mock_messages):
        # given
        self.client.force_login(self.user_requestor)
        # when
        response = self.client.post(
            "/blueprints/requests/add", data={"pk": self.blueprint.pk}
        )
        # then
        self.assertEqual(response.status_code, 302)
        self.assertTrue(mock_messages.info.called)
        user_request = Request.objects.filter(blueprint=self.blueprint).first()
        self.assertEqual(user_request.status, Request.STATUS_OPEN)
        self.assertEqual(user_request.requesting_user, self.user_requestor)
        self.assertEqual(notification_count(self.user_requestor), 0)
        self.assertEqual(notification_count(self.user_owner), 1)
        self.assertEqual(notification_count(self.user_other_approver), 1)

    def test_should_store_requested_runs(self):
        cases = [("", None), ("5", 5)]
        for runs, want in cases:
            with self.subTest(runs=runs):
                # given
                Request.objects.all().delete()
                self.client.force_login(self.user_requestor)
                # when
                response = self.client.post(
                    reverse("blueprints:create_request"),
                    data={"pk": self.blueprint.pk, "runs": runs},
                )
                # then
                self.assertEqual(response.status_code, 302)
                self.assertEqual(Request.objects.get().runs, want)

    def test_should_not_create_request_with_invalid_runs(self):
        self.client.force_login(self.user_requestor)
        for runs in ["abc", "-1", "0", "99999999999999999999"]:
            with self.subTest(runs=runs):
                # when
                response = self.client.post(
                    reverse("blueprints:create_request"),
                    data={"pk": self.blueprint.pk, "runs": runs},
                )
                # then
                self.assertEqual(response.status_code, 400)
                self.assertFalse(Request.objects.exists())

    def _create_copy_and_formula(self) -> list:
        """Return blueprints which can not be requested."""
        formula_type = FrigateBlueprintTypeFactory(
            name="Fullerides Reaction Formula",
            eve_group__id=EveGroupId.COMPOSITE_REACTION_FORMULAS,
            eve_group__name="Composite Reaction Formulas",
        )
        return [
            ("copy", BlueprintFactory(owner=self.owner, runs=5)),
            (
                "formula",
                BlueprintFactory(owner=self.owner, runs=None, eve_type=formula_type),
            ),
        ]

    def test_should_not_create_request_for_copies_and_formulas(self):
        self.client.force_login(self.user_requestor)
        for name, blueprint in self._create_copy_and_formula():
            with self.subTest(name):
                # when
                response = self.client.post(
                    reverse("blueprints:create_request"), data={"pk": blueprint.pk}
                )
                # then
                self.assertEqual(response.status_code, 400)
                self.assertFalse(Request.objects.exists())

    def test_should_show_request_form_for_originals_only(self):
        cases = [("original", self.blueprint, True)] + [
            (name, blueprint, False)
            for name, blueprint in self._create_copy_and_formula()
        ]
        self.client.force_login(self.user_requestor)
        for name, blueprint, want in cases:
            with self.subTest(name):
                # when
                response = self.client.get(
                    reverse("blueprints:view_blueprint_modal"),
                    data={"blueprint_id": blueprint.pk},
                )
                # then
                self.assertEqual(response.status_code, 200)
                content = response.content.decode()
                self.assertIs(reverse("blueprints:create_request") in content, want)

    def test_should_not_create_request_without_access_to_blueprint(self):
        # given a user from another corporation
        user = UserMainFactory(
            permissions__=["blueprints.basic_access", "blueprints.request_blueprints"],
        )
        self.client.force_login(user)
        # when
        response = self.client.post(
            reverse("blueprints:create_request"), data={"pk": self.blueprint.pk}
        )
        # then
        self.assertEqual(response.status_code, 404)
        self.assertFalse(Request.objects.exists())

    @patch(VIEWS_PATH + ".messages")
    def test_should_mark_request_cancelled_by_requestor(self, mock_messages):
        # given
        user_request = Request.objects.create(
            blueprint=self.blueprint,
            runs=None,
            requesting_user=self.user_requestor,
            status=Request.STATUS_IN_PROGRESS,
        )
        self.client.force_login(self.user_requestor)
        # when
        response = self.client.post(f"/blueprints/requests/{user_request.pk}/cancel")
        # then
        self.assertEqual(response.status_code, 302)
        self.assertTrue(mock_messages.info.called)
        user_request.refresh_from_db()
        self.assertEqual(user_request.status, Request.STATUS_CANCELLED)
        self.assertIsNone(user_request.fulfulling_user)
        self.assertEqual(notification_count(self.user_requestor), 0)
        self.assertEqual(notification_count(self.user_owner), 1)
        self.assertEqual(notification_count(self.user_other_approver), 1)

    def test_should_not_cancel_request_of_others_without_permission(self):
        # given
        user_request = Request.objects.create(
            blueprint=self.blueprint,
            runs=None,
            requesting_user=self.user_requestor,
            status=Request.STATUS_OPEN,
        )
        member = UserMainFactory(
            main_character__character=EveCharacterFactory(
                corporation=self.owner.corporation
            ),
            permissions__=["blueprints.basic_access"],
        )
        self.client.force_login(member)
        # when
        response = self.client.post(
            reverse("blueprints:request_cancelled", args=[user_request.pk])
        )
        # then
        self.assertEqual(response.status_code, 302)
        user_request.refresh_from_db()
        self.assertEqual(user_request.status, Request.STATUS_OPEN)
        self.assertIsNone(user_request.closed_at)

    @patch(VIEWS_PATH + ".messages")
    def test_should_mark_request_as_in_progress(self, mock_messages):
        # given
        user_request = Request.objects.create(
            blueprint=self.blueprint,
            runs=None,
            requesting_user=self.user_requestor,
            status=Request.STATUS_OPEN,
        )
        self.client.force_login(self.user_owner)
        # when
        response = self.client.post(
            f"/blueprints/requests/{user_request.pk}/in_progress"
        )
        # then
        self.assertEqual(response.status_code, 302)
        self.assertTrue(mock_messages.info.called)
        user_request.refresh_from_db()
        self.assertEqual(user_request.status, Request.STATUS_IN_PROGRESS)
        self.assertEqual(notification_count(self.user_requestor), 1)
        self.assertEqual(notification_count(self.user_owner), 0)
        self.assertEqual(notification_count(self.user_other_approver), 1)

    @patch(VIEWS_PATH + ".messages")
    def test_should_mark_request_as_fulfilled(self, mock_messages):
        # given
        user_request = Request.objects.create(
            blueprint=self.blueprint,
            runs=None,
            requesting_user=self.user_requestor,
            status=Request.STATUS_IN_PROGRESS,
        )
        self.client.force_login(self.user_owner)
        # when
        response = self.client.post(f"/blueprints/requests/{user_request.pk}/fulfill")
        # then
        self.assertEqual(response.status_code, 302)
        self.assertTrue(mock_messages.info.called)
        user_request.refresh_from_db()
        self.assertEqual(user_request.status, Request.STATUS_FULFILLED)
        self.assertEqual(user_request.fulfulling_user, self.user_owner)
        self.assertEqual(notification_count(self.user_requestor), 1)
        self.assertEqual(notification_count(self.user_owner), 0)
        self.assertEqual(notification_count(self.user_other_approver), 0)

    @patch(VIEWS_PATH + ".messages")
    def test_should_mark_request_as_cancelled_by_owner(self, mock_messages):
        # given
        user_request = Request.objects.create(
            blueprint=self.blueprint,
            runs=None,
            requesting_user=self.user_requestor,
            status=Request.STATUS_IN_PROGRESS,
        )
        self.client.force_login(self.user_owner)
        # when
        response = self.client.post(f"/blueprints/requests/{user_request.pk}/cancel")
        # then
        self.assertEqual(response.status_code, 302)
        self.assertTrue(mock_messages.info.called)
        user_request.refresh_from_db()
        self.assertEqual(user_request.status, Request.STATUS_CANCELLED)
        self.assertIsNone(user_request.fulfulling_user)
        self.assertEqual(notification_count(self.user_requestor), 1)
        self.assertEqual(notification_count(self.user_owner), 0)
        self.assertEqual(notification_count(self.user_other_approver), 1)

    @patch(VIEWS_PATH + ".messages")
    def test_should_mark_request_as_reopened(self, mock_messages):
        # given
        user_request = Request.objects.create(
            blueprint=self.blueprint,
            runs=None,
            requesting_user=self.user_requestor,
            fulfulling_user=self.user_owner,
            status=Request.STATUS_IN_PROGRESS,
        )
        self.client.force_login(self.user_owner)
        # when
        response = self.client.post(f"/blueprints/requests/{user_request.pk}/open")
        # then
        self.assertEqual(response.status_code, 302)
        self.assertTrue(mock_messages.info.called)
        user_request.refresh_from_db()
        self.assertEqual(user_request.status, Request.STATUS_OPEN)
        self.assertIsNone(user_request.fulfulling_user)
        self.assertEqual(notification_count(self.user_requestor), 1)
        self.assertEqual(notification_count(self.user_owner), 0)
        self.assertEqual(notification_count(self.user_other_approver), 1)

    @patch(VIEWS_PATH + ".messages")
    def test_should_refuse_changes_by_manager_of_other_corporation(self, mock_messages):
        user = UserMainFactory(
            permissions__=["blueprints.basic_access", "blueprints.manage_requests"],
        )
        for action in ("fulfill", "in_progress", "open", "cancel"):
            with self.subTest(action=action):
                # given
                mock_messages.reset_mock()
                user_request = BlueprintRequestFactory(
                    blueprint=self.blueprint, requesting_user=self.user_requestor
                )
                self.client.force_login(user)
                # when
                response = self.client.post(
                    f"/blueprints/requests/{user_request.pk}/{action}"
                )
                # then
                self.assertEqual(response.status_code, 404)
                self.assertFalse(mock_messages.error.called)
                self.assertFalse(mock_messages.info.called)
                user_request.refresh_from_db()
                self.assertEqual(user_request.status, Request.STATUS_OPEN)
                self.assertIsNone(user_request.closed_at)
                self.assertEqual(notification_count(self.user_requestor), 0)
                self.assertEqual(notification_count(self.user_owner), 0)

    @patch(VIEWS_PATH + ".messages")
    def test_should_not_remove_owner_of_another_user(self, mock_messages):
        # given
        other_owner = OwnerCharacterFactory()
        self.client.force_login(self.user_owner)
        # when
        response = self.client.post(
            reverse("blueprints:remove_owner", args=[other_owner.pk])
        )
        # then
        self.assertEqual(response.status_code, 404)
        self.assertFalse(mock_messages.info.called)
        self.assertTrue(Owner.objects.filter(pk=other_owner.pk).exists())


class TestOtherViews(NoSocketsTestCase):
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

    def test_can_open_index_by_requestor(self):
        # given
        self.client.force_login(self.user_requestor)
        # when
        response = self.client.get("/blueprints/")
        # then
        self.assertTemplateUsed(response, "blueprints/index.html")

    def test_can_open_index_by_owner(self):
        # given
        self.client.force_login(self.user_owner)
        # when
        response = self.client.get("/blueprints/")
        # then
        self.assertTemplateUsed(response, "blueprints/index.html")

    def test_can_open_blueprint_modal(self):
        # given
        self.client.force_login(self.user_owner)
        # when
        response = self.client.get(
            f"/blueprints/modals/view_blueprint?blueprint_id={self.blueprint.pk}"
        )
        # then
        self.assertContains(response, self.blueprint.eve_type.name)

    def test_should_not_open_blueprint_modal_without_access_to_blueprint(self):
        # given a user from another corporation
        self.client.force_login(self.user_requestor)
        # when
        response = self.client.get(
            f"/blueprints/modals/view_blueprint?blueprint_id={self.blueprint.pk}"
        )
        # then
        self.assertEqual(response.status_code, 404)

    def test_should_not_open_blueprint_modal_without_basic_access(self):
        # given a user from the same corporation
        user = UserMainFactory(
            main_character__character=EveCharacterFactory(
                corporation=self.owner.corporation
            ),
            permissions__=["blueprints.view_blueprint_locations"],
        )
        self.client.force_login(user)
        # when
        response = self.client.get(
            f"/blueprints/modals/view_blueprint?blueprint_id={self.blueprint.pk}"
        )
        # then
        self.assertEqual(response.status_code, 302)

    def test_can_open_request_modal(self):
        # given
        user_request = Request.objects.create(
            blueprint=self.blueprint,
            runs=None,
            requesting_user=self.user_requestor,
            status=Request.STATUS_IN_PROGRESS,
            fulfulling_user=self.user_owner,
        )
        self.client.force_login(self.user_owner)
        # when
        response = self.client.get(
            f"/blueprints/modals/view_request?request_id={user_request.pk}"
        )
        # then
        self.assertContains(response, self.blueprint.eve_type.name)

    def test_can_open_own_request_modal(self):
        # given
        user_request = BlueprintRequestFactory(
            blueprint=self.blueprint, requesting_user=self.user_requestor
        )
        self.client.force_login(self.user_requestor)
        # when
        response = self.client.get(
            reverse("blueprints:view_request_modal"),
            data={"request_id": user_request.pk},
        )
        # then
        self.assertContains(response, self.blueprint.eve_type.name)

    def test_should_not_open_request_modal_without_access_to_request(self):
        user_request = BlueprintRequestFactory(
            blueprint=self.blueprint, requesting_user=self.user_requestor
        )
        other_requestor = UserMainFactory(
            main_character__character=EveCharacterFactory(
                corporation=self.owner.corporation
            ),
            permissions__=["blueprints.basic_access", "blueprints.request_blueprints"],
        )
        cases = [
            ("requestor from same corporation", other_requestor),
            ("approver from other corporation", self.user_other_approver),
        ]
        for name, user in cases:
            with self.subTest(name):
                self.client.force_login(user)
                # when
                response = self.client.get(
                    reverse("blueprints:view_request_modal"),
                    data={"request_id": user_request.pk},
                )
                # then
                self.assertEqual(response.status_code, 404)


@patch(VIEWS_PATH + ".tasks.update_locations_for_owner")
@patch(VIEWS_PATH + ".tasks.update_blueprints_for_owner")
@patch(VIEWS_PATH + ".notify_admins")
@patch(VIEWS_PATH + ".messages")
class TestAddCorporationBlueprintOwner(TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.factory = RequestFactory()
        cls.user = UserMainFactory(
            permissions__=[
                "blueprints.basic_access",
                "blueprints.add_corporate_blueprint_owner",
            ],
        )

    def _add_corporate_blueprint_owner(self, token=None, user=None):
        # given
        request = self.factory.get(reverse("blueprints:add_corporate_blueprint_owner"))
        if not user:
            user = self.user
        if not token:
            token = user.token_set.first()
        request.user = user
        request.token = token
        middleware = SessionMiddleware(Mock())
        middleware.process_request(request)
        orig_view = add_corporation_blueprint_owner.__wrapped__.__wrapped__.__wrapped__
        # when
        return orig_view(request, token)

    @patch(VIEWS_PATH + ".BLUEPRINTS_ADMIN_NOTIFICATIONS_ENABLED", True)
    def test_should_add_new_owner_and_notify_admins(
        self,
        mock_messages,
        mock_notify_admins,
        mock_update_blueprints_for_owner,
        mock_update_locations_for_owner,
    ):
        # when
        response = self._add_corporate_blueprint_owner()
        # then
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("blueprints:index"))
        self.assertTrue(mock_messages.info.called)
        self.assertTrue(mock_notify_admins.called)
        owner = Owner.objects.first()
        self.assertEqual(
            owner.corporation.corporation_id,
            self.user.profile.main_character.corporation_id,
        )
        self.assertTrue(mock_update_blueprints_for_owner.delay.called)
        self.assertTrue(mock_update_locations_for_owner.delay.called)

    @patch(VIEWS_PATH + ".BLUEPRINTS_ADMIN_NOTIFICATIONS_ENABLED", False)
    def test_should_add_new_owner_and_not_notify_admins(
        self,
        mock_messages,
        mock_notify_admins,
        mock_update_blueprints_for_owner,
        mock_update_locations_for_owner,
    ):
        # when
        response = self._add_corporate_blueprint_owner()
        # then
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("blueprints:index"))
        self.assertTrue(mock_messages.info.called)
        self.assertFalse(mock_notify_admins.called)
        owner = Owner.objects.first()
        self.assertEqual(
            owner.corporation.corporation_id,
            self.user.profile.main_character.corporation_id,
        )
        self.assertTrue(mock_update_blueprints_for_owner.delay.called)
        self.assertTrue(mock_update_locations_for_owner.delay.called)

    def test_should_refuse_character_of_another_user(
        self,
        mock_messages,
        mock_notify_admins,
        mock_update_blueprints_for_owner,
        mock_update_locations_for_owner,
    ):
        # given
        token = UserMainFactory().token_set.first()
        # when
        response = self._add_corporate_blueprint_owner(token=token)
        # then
        self.assertEqual(response.status_code, 302)
        self.assertTrue(mock_messages.error.called)
        self.assertFalse(mock_messages.info.called)
        self.assertFalse(Owner.objects.exists())
        self.assertFalse(mock_notify_admins.called)
        self.assertFalse(mock_update_blueprints_for_owner.delay.called)
        self.assertFalse(mock_update_locations_for_owner.delay.called)

    @patch(VIEWS_PATH + ".BLUEPRINTS_ADMIN_NOTIFICATIONS_ENABLED", False)
    def test_should_create_missing_corporation(
        self,
        mock_messages,
        mock_notify_admins,
        mock_update_blueprints_for_owner,
        mock_update_locations_for_owner,
    ):
        # given
        corporation_id = self.user.profile.main_character.corporation_id
        EveCorporationInfo.objects.filter(corporation_id=corporation_id).delete()
        # when
        with patch(
            VIEWS_PATH + ".EveCorporationInfo.objects.create_corporation"
        ) as mock_create:
            mock_create.side_effect = lambda corporation_id: EveCorporationInfoFactory(
                corporation_id=corporation_id
            )
            self._add_corporate_blueprint_owner()
        # then
        mock_create.assert_called_once_with(corporation_id)
        owner = Owner.objects.get()
        self.assertEqual(owner.corporation.corporation_id, corporation_id)


@patch(VIEWS_PATH + ".tasks.update_locations_for_owner")
@patch(VIEWS_PATH + ".tasks.update_blueprints_for_owner")
@patch(VIEWS_PATH + ".notify_admins")
@patch(VIEWS_PATH + ".messages")
class TestAddPersonalBlueprintOwner(TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.factory = RequestFactory()
        cls.user = UserMainFactory(
            permissions__=[
                "blueprints.basic_access",
                "blueprints.add_personal_blueprint_owner",
            ],
        )

    def _add_personal_blueprint_owner(self, token=None, user=None):
        # given
        request = self.factory.get(reverse("blueprints:add_personal_blueprint_owner"))
        if not user:
            user = self.user
        if not token:
            token = user.token_set.first()
        request.user = user
        request.token = token
        middleware = SessionMiddleware(Mock())
        middleware.process_request(request)
        orig_view = add_personal_blueprint_owner.__wrapped__.__wrapped__.__wrapped__
        # when
        return orig_view(request, token)

    @patch(VIEWS_PATH + ".BLUEPRINTS_ADMIN_NOTIFICATIONS_ENABLED", True)
    def test_should_add_new_owner_and_notify_admins(
        self,
        mock_messages,
        mock_notify_admins,
        mock_update_blueprints_for_owner,
        mock_update_locations_for_owner,
    ):
        # when
        response = self._add_personal_blueprint_owner()
        # then
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("blueprints:index"))
        self.assertTrue(mock_messages.info.called)
        self.assertTrue(mock_notify_admins.called)
        owner = Owner.objects.first()
        self.assertIsNone(owner.corporation)
        self.assertEqual(
            owner.character.character.character_id,
            self.user.profile.main_character.character_id,
        )
        self.assertTrue(mock_update_blueprints_for_owner.delay.called)
        self.assertTrue(mock_update_locations_for_owner.delay.called)
        _, kwargs = mock_notify_admins.call_args
        self.assertIn(owner.character.character.character_name, kwargs["title"])
        self.assertIn(owner.character.character.character_name, kwargs["message"])

    @patch(VIEWS_PATH + ".BLUEPRINTS_ADMIN_NOTIFICATIONS_ENABLED", False)
    def test_should_add_new_owner_and_not_notify_admins(
        self,
        mock_messages,
        mock_notify_admins,
        mock_update_blueprints_for_owner,
        mock_update_locations_for_owner,
    ):
        # when
        response = self._add_personal_blueprint_owner()
        # then
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("blueprints:index"))
        self.assertTrue(mock_messages.info.called)
        self.assertFalse(mock_notify_admins.called)
        owner = Owner.objects.first()
        self.assertIsNone(owner.corporation)
        self.assertEqual(
            owner.character.character.character_id,
            self.user.profile.main_character.character_id,
        )
        self.assertTrue(mock_update_blueprints_for_owner.delay.called)
        self.assertTrue(mock_update_locations_for_owner.delay.called)

    def test_should_refuse_character_of_another_user(
        self,
        mock_messages,
        mock_notify_admins,
        mock_update_blueprints_for_owner,
        mock_update_locations_for_owner,
    ):
        # given
        token = UserMainFactory().token_set.first()
        # when
        response = self._add_personal_blueprint_owner(token=token)
        # then
        self.assertEqual(response.status_code, 302)
        self.assertTrue(mock_messages.error.called)
        self.assertFalse(mock_messages.info.called)
        self.assertFalse(Owner.objects.exists())
        self.assertFalse(mock_notify_admins.called)
        self.assertFalse(mock_update_blueprints_for_owner.delay.called)
        self.assertFalse(mock_update_locations_for_owner.delay.called)
