from unittest.mock import patch

from django.urls import reverse

from app_utils.testdata_factories import EveCharacterFactory, UserMainFactory

from blueprints.models import Request
from blueprints.tests.test_views._base import (
    DetailPermissionsTestCase,
    NameEscapingTestCase,
    OtherViewsTestCase,
    RequestWorkflowTestCase,
    notification_count,
)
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


class TestRequestAccess(RequestWorkflowTestCase):
    @patch("blueprints.views.open_requests.messages")
    @patch("blueprints.views.my_requests.messages")
    def test_should_refuse_changes_by_manager_of_other_corporation(
        self, mock_messages_cancel, mock_messages
    ):
        user = UserMainFactory(
            permissions__=["blueprints.basic_access", "blueprints.manage_requests"],
        )
        for action in ("fulfill", "in_progress", "open", "cancel"):
            with self.subTest(action=action):
                # given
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
