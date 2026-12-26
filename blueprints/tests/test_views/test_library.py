from unittest.mock import patch

from django.db import connection
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils.html import escape

from app_utils.testdata_factories import (
    EveCharacterFactory,
    EveCorporationInfoFactory,
    UserMainFactory,
)
from app_utils.testing import (
    NoSocketsTestCase,
    add_character_to_user,
    json_response_to_python,
)

from blueprints.constants import EveGroupId
from blueprints.models import Owner, Request
from blueprints.tests.test_views._base import (
    BlueprintsDataTestCase,
    DetailPermissionsTestCase,
    NameEscapingTestCase,
    OtherViewsTestCase,
    RequestWorkflowTestCase,
    notification_count,
)
from blueprints.tests.testdata.factory import (
    BlueprintFactory,
    FrigateBlueprintTypeFactory,
    IndustryJobFactory,
    LocationStationFactory,
    OwnerCharacterFactory,
    OwnerCorporationFactory,
)
from blueprints.views.library import BlueprintListJson, list_blueprints_ffd

VIEWS_PATH = "blueprints.views.library"


class TestBlueprintsData(BlueprintsDataTestCase):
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
        cls.user = UserMainFactory(
            permissions__=["blueprints.basic_access", "blueprints.view_industry_jobs"]
        )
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


class TestBlueprintDetailPermissions(DetailPermissionsTestCase):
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
        cases = [(self.user_full, "Secret Base"), (self.user_restricted, "(no access)")]
        for user, want in cases:
            with self.subTest(want=want):
                self.client.force_login(user)
                # when
                response = self.client.get(reverse("blueprints:list_blueprints"))
                # then
                data = json_response_to_python(response)["data"]
                self.assertEqual([row[9] for row in data], [want])

    def test_should_show_which_blueprints_are_in_use_with_permission_only(self):
        idle = BlueprintFactory(owner=self.owner)
        cases = [
            (self.user_full, {self.blueprint.pk: True, idle.pk: False}),
            (self.user_restricted, {self.blueprint.pk: "", idle.pk: ""}),
        ]
        for user, want in cases:
            with self.subTest(want=want):
                self.client.force_login(user)
                # when
                response = self.client.get(
                    reverse("blueprints:list_blueprints"),
                    data=self._column_params("pk", "is_in_use"),
                )
                # then
                data = json_response_to_python(response)["data"]
                got = {int(row["pk"]): row["is_in_use"] for row in data}
                self.assertEqual(got, want)

    def test_should_filter_by_in_use_with_permission_only(self):
        idle = BlueprintFactory(owner=self.owner)
        cases = [
            (self.user_full, {self.blueprint.pk}),
            (self.user_restricted, {self.blueprint.pk, idle.pk}),
        ]
        for user, want in cases:
            with self.subTest(want=want):
                self.client.force_login(user)
                # when
                response = self.client.get(
                    reverse("blueprints:list_blueprints"),
                    data={"columns[10][search][value]": "yes"},
                )
                # then
                data = json_response_to_python(response)["data"]
                self.assertSetEqual({int(row[8]) for row in data}, want)

    def test_should_not_sort_by_in_use_without_permission(self):
        idle = BlueprintFactory(
            owner=self.owner, eve_type=FrigateBlueprintTypeFactory(name="AAA Blueprint")
        )
        used = BlueprintFactory(
            owner=self.owner, eve_type=FrigateBlueprintTypeFactory(name="BBB Blueprint")
        )
        IndustryJobFactory(blueprint=used, owner=self.owner)
        cases = {"asc": [idle.pk, used.pk], "desc": [used.pk, idle.pk]}
        for direction, want in cases.items():
            with self.subTest(direction):
                self.client.force_login(self.user_restricted)
                # when
                response = self.client.get(
                    reverse("blueprints:list_blueprints"),
                    data={"order[0][column]": 10, "order[0][dir]": direction},
                )
                # then
                data = json_response_to_python(response)["data"]
                got = [int(row[8]) for row in data if int(row[8]) in want]
                self.assertEqual(got, want)

    def test_should_return_in_use_options_with_permission_only(self):
        for user, want in [(self.user_full, ["yes"]), (self.user_restricted, [])]:
            with self.subTest(want=want):
                self.client.force_login(user)
                # when
                response = self.client.get(
                    reverse("blueprints:list_blueprints_ffd"),
                    data={"columns": "is_in_use"},
                )
                # then
                data = json_response_to_python(response)
                self.assertEqual(data, {"is_in_use": want})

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

    def test_should_show_state_of_current_job_in_blueprint_modal(self):
        free = BlueprintFactory(owner=self.owner)
        no_access = (
            '<p class="description-row text-body-secondary mb-0">(no access)</p>'
        )
        cases = [
            ("job", self.user_full, self.blueprint, "Clark Kent"),
            ("job without permission", self.user_restricted, self.blueprint, no_access),
            ("no job", self.user_full, free, "No active job"),
            ("no job without permission", self.user_restricted, free, no_access),
        ]
        for name, user, blueprint, want in cases:
            with self.subTest(name):
                self.client.force_login(user)
                # when
                response = self.client.get(
                    reverse("blueprints:view_blueprint_modal"),
                    data={"blueprint_id": blueprint.pk},
                )
                # then
                content = response.content.decode()
                for text in ("Clark Kent", "No active job", no_access):
                    self.assertIs(text in content, text == want)


class TestNameEscaping(NameEscapingTestCase):
    def test_should_escape_names_in_library(self):
        # when
        data = self._get("list_blueprints")["data"]
        # then
        self.assertEqual([row[9] for row in data], [self.LOCATION] * 2)
        self.assertCountEqual(
            [row[3]["display"] for row in data],
            [
                f"<span class='icon-character'></span>&nbsp;{self.CHARACTER}",
                f"<span class='icon-corporation'></span>&nbsp;{self.CORPORATION}",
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


class TestCreateRequest(RequestWorkflowTestCase):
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
        self.assertEqual(response.url, reverse("blueprints:index"))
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
                    data={"blueprint_id": blueprint.pk, "action": "request"},
                )
                # then
                self._assert_request_form(response, want)

    def _assert_request_form(self, response, is_shown: bool):
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIs(reverse("blueprints:create_request") in content, is_shown)
        self.assertIs("Request Blueprint Copy" in content, is_shown)
        self.assertIs("View Blueprint" in content, not is_shown)

    def test_should_not_show_request_form_when_viewing_blueprint(self):
        # given
        self.client.force_login(self.user_requestor)
        # when
        response = self.client.get(
            reverse("blueprints:view_blueprint_modal"),
            data={"blueprint_id": self.blueprint.pk},
        )
        # then
        self._assert_request_form(response, False)

    def test_should_not_show_request_form_without_permission(self):
        # given
        self.client.force_login(self.user_owner)
        # when
        response = self.client.get(
            reverse("blueprints:view_blueprint_modal"),
            data={"blueprint_id": self.blueprint.pk, "action": "request"},
        )
        # then
        self._assert_request_form(response, False)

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


class TestRequestOwnBlueprints(NoSocketsTestCase):
    """Users must not request copies of their own personal blueprints."""

    @classmethod
    def setUpTestData(cls) -> None:
        permissions = [
            "blueprints.basic_access",
            "blueprints.manage_requests",
            "blueprints.request_blueprints",
        ]
        corporation = EveCorporationInfoFactory()
        cls.user = UserMainFactory(
            main_character__character=EveCharacterFactory(corporation=corporation),
            permissions__=permissions,
        )
        colleague = UserMainFactory(
            main_character__character=EveCharacterFactory(corporation=corporation),
            permissions__=permissions,
        )
        alt = add_character_to_user(
            cls.user, EveCharacterFactory(corporation=corporation)
        )
        owners = [
            ("own", OwnerCharacterFactory(user=cls.user), False),
            ("own alt", OwnerCharacterFactory(character=alt), False),
            ("colleague", OwnerCharacterFactory(user=colleague), True),
            ("own corporation", OwnerCorporationFactory(user=cls.user), True),
        ]
        cls.cases = [
            (name, BlueprintFactory(owner=owner, runs=None), want)
            for name, owner, want in owners
        ]

    def setUp(self) -> None:
        self.client.force_login(self.user)

    def test_should_show_in_list_which_blueprints_can_be_requested(self):
        # when
        response = self.client.get(reverse("blueprints:list_blueprints"))
        # then
        data = json_response_to_python(response)["data"]
        self.assertDictEqual(
            {int(row[8]): row[11] for row in data},
            {bp.pk: "yes" if want else "no" for _, bp, want in self.cases},
        )

    def test_should_not_show_request_form_for_own_blueprints(self):
        for name, blueprint, want in self.cases:
            with self.subTest(name):
                # when
                response = self.client.get(
                    reverse("blueprints:view_blueprint_modal"),
                    data={"blueprint_id": blueprint.pk, "action": "request"},
                )
                # then
                self.assertEqual(response.status_code, 200)
                content = response.content.decode()
                self.assertIs(reverse("blueprints:create_request") in content, want)

    def test_should_not_create_request_for_own_blueprints(self):
        for name, blueprint, want in self.cases:
            with self.subTest(name):
                # when
                response = self.client.post(
                    reverse("blueprints:create_request"), data={"pk": blueprint.pk}
                )
                # then
                self.assertEqual(response.status_code, 302 if want else 400)
                self.assertIs(
                    Request.objects.filter(blueprint=blueprint).exists(), want
                )


class TestOpenLibrary(OtherViewsTestCase):
    def test_can_open_index_by_requestor(self):
        # given
        self.client.force_login(self.user_requestor)
        # when
        response = self.client.get("/blueprints/")
        # then
        self.assertTemplateUsed(response, "blueprints/library.html")

    def test_can_open_index_by_owner(self):
        # given
        self.client.force_login(self.user_owner)
        # when
        response = self.client.get("/blueprints/")
        # then
        self.assertTemplateUsed(response, "blueprints/library.html")

    def test_should_show_owner_in_blueprint_modal(self):
        character_owner = OwnerCharacterFactory(user=self.user_owner)
        cases = [("character", character_owner), ("corporation", self.owner)]
        self.client.force_login(self.user_owner)
        for owner_type, owner in cases:
            with self.subTest(owner_type):
                blueprint = BlueprintFactory(owner=owner)
                # when
                response = self.client.get(
                    reverse("blueprints:view_blueprint_modal"),
                    data={"blueprint_id": blueprint.pk},
                )
                # then
                self.assertContains(response, f"icon-{owner_type}")
                self.assertContains(response, escape(owner.name))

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
