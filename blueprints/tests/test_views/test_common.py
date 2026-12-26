from unittest.mock import patch

from django.urls import reverse
from django.utils.timezone import now

from app_utils.testdata_factories import EveCharacterFactory, UserMainFactory
from app_utils.testing import NoSocketsTestCase

from blueprints.models import Request
from blueprints.tests.test_views._base import (
    DetailPermissionsTestCase,
    NameEscapingTestCase,
    OtherViewsTestCase,
    RequestWorkflowTestCase,
    notification_count,
)
from blueprints.tests.testdata.factory import BlueprintFactory, OwnerCorporationFactory
from blueprints.tests.testdata.factory import RequestFactory as BlueprintRequestFactory


class TestBlueprintDetailPermissions(DetailPermissionsTestCase):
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


class TestNameEscaping(NameEscapingTestCase):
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

    def test_should_show_owner_in_request_modal(self):
        self.client.force_login(self.user)
        cases = [("character", self.CHARACTER), ("corporation", self.CORPORATION)]
        for owner_type, name in cases:
            with self.subTest(owner_type):
                req = Request.objects.get(
                    blueprint__owner__corporation__isnull=owner_type == "character"
                )
                # when
                response = self.client.get(
                    reverse("blueprints:view_request_modal"),
                    data={"request_id": req.pk},
                )
                # then
                self.assertContains(response, f"icon-{owner_type}")
                self.assertContains(response, f"<span>{name}</span>")


class TestRequestAccess(RequestWorkflowTestCase):
    @patch("blueprints.views.manage_requests.messages")
    @patch("blueprints.views._common.messages")
    def test_should_refuse_changes_by_manager_of_other_corporation(
        self, mock_messages_cancel, mock_messages
    ):
        user = UserMainFactory(
            permissions__=["blueprints.basic_access", "blueprints.manage_requests"],
        )
        for action in (
            "request_fulfilled",
            "request_in_progress",
            "request_open",
            "request_cancelled",
            "managed_request_cancelled",
        ):
            with self.subTest(action=action):
                # given
                user_request = BlueprintRequestFactory(
                    blueprint=self.blueprint, requesting_user=self.user_requestor
                )
                self.client.force_login(user)
                # when
                response = self.client.post(
                    reverse(f"blueprints:{action}", args=[user_request.pk])
                )
                # then
                self.assertEqual(response.status_code, 404)
                for mock in (mock_messages, mock_messages_cancel):
                    self.assertFalse(mock.error.called)
                    self.assertFalse(mock.info.called)
                user_request.refresh_from_db()
                self.assertEqual(user_request.status, Request.STATUS_OPEN)
                self.assertIsNone(user_request.closed_at)
                self.assertEqual(notification_count(self.user_requestor), 0)
                self.assertEqual(notification_count(self.user_owner), 0)


class TestRequestModal(OtherViewsTestCase):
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


class TestPages(NoSocketsTestCase):
    PAGES = {
        "my_requests": ["request_blueprints"],
        "manage_requests": ["manage_requests"],
        "owners": [
            "add_personal_blueprint_owner",
            "add_corporate_blueprint_owner",
        ],
    }

    def _login_with(self, *permissions: str):
        user = UserMainFactory(permissions__=[f"blueprints.{p}" for p in permissions])
        self.client.force_login(user)
        return user

    def test_should_open_page_and_show_menu_entry_with_permission(self):
        for page, permissions in self.PAGES.items():
            for permission in permissions:
                with self.subTest(page=page, permission=permission):
                    self._login_with("basic_access", permission)
                    # when
                    response = self.client.get(reverse(f"blueprints:{page}"))
                    # then
                    self.assertTemplateUsed(response, f"blueprints/{page}.html")
                    for other in self.PAGES:
                        url = reverse(f"blueprints:{other}")
                        self.assertIs(
                            f'href="{url}"' in response.content.decode(), other == page
                        )

    def test_should_not_open_page_without_permission(self):
        for page, permissions in self.PAGES.items():
            for given in (["basic_access"], permissions):
                with self.subTest(page=page, given=given):
                    self._login_with(*given)
                    # when
                    response = self.client.get(reverse(f"blueprints:{page}"))
                    # then
                    self.assertEqual(response.status_code, 302)

    def test_should_show_add_buttons_with_permission_only(self):
        names = self.PAGES["owners"]
        for permission in names:
            with self.subTest(permission=permission):
                self._login_with("basic_access", permission)
                # when
                response = self.client.get(reverse("blueprints:owners"))
                # then
                content = response.content.decode()
                for name in names:
                    self.assertIs(
                        reverse(f"blueprints:{name}") in content, name == permission
                    )

    def test_should_show_number_of_open_requests_on_all_pages(self):
        # given
        user = self._login_with(
            "basic_access",
            "request_blueprints",
            "manage_requests",
            "add_personal_blueprint_owner",
        )
        blueprint = BlueprintFactory(owner=OwnerCorporationFactory(user=user))
        BlueprintRequestFactory.create_batch(3, blueprint=blueprint)
        for page in ["index", *self.PAGES]:
            with self.subTest(page=page):
                # when
                response = self.client.get(reverse(f"blueprints:{page}"))
                # then
                self.assertContains(
                    response, '<span class="badge text-bg-info">3</span>', html=True
                )

    def test_should_show_number_of_own_active_requests_on_all_pages(self):
        # given
        user = self._login_with(
            "basic_access", "request_blueprints", "add_personal_blueprint_owner"
        )
        BlueprintRequestFactory(requesting_user=user, status=Request.STATUS_OPEN)
        BlueprintRequestFactory(requesting_user=user, status=Request.STATUS_IN_PROGRESS)
        BlueprintRequestFactory(
            requesting_user=user, status=Request.STATUS_FULFILLED, closed_at=now()
        )
        BlueprintRequestFactory()  # from another user
        for page in ["index", "my_requests", "owners"]:
            with self.subTest(page=page):
                # when
                response = self.client.get(reverse(f"blueprints:{page}"))
                # then
                self.assertContains(
                    response, '<span class="badge text-bg-info">2</span>', html=True
                )

    def test_should_not_show_badge_without_active_requests(self):
        # given
        self._login_with("basic_access", "request_blueprints")
        # when
        response = self.client.get(reverse("blueprints:index"))
        # then
        self.assertNotContains(response, "badge text-bg-info")

    def test_should_have_modal_to_confirm_cancelling_a_request(self):
        self._login_with("basic_access", "request_blueprints", "manage_requests")
        for page in ["my_requests", "manage_requests"]:
            with self.subTest(page=page):
                # when
                response = self.client.get(reverse(f"blueprints:{page}"))
                # then
                self.assertContains(response, 'id="modalCancelRequest"')
