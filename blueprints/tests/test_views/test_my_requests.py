import datetime as dt
from unittest.mock import patch

from django.urls import reverse
from django.utils.timezone import now

from app_utils.testdata_factories import EveCharacterFactory, UserMainFactory
from app_utils.testing import json_response_to_python

from blueprints.models import Request
from blueprints.tests.test_views._base import (
    RequestListsTestCase,
    RequestWorkflowTestCase,
    notification_count,
)
from blueprints.tests.testdata.factory import RequestFactory as BlueprintRequestFactory

VIEWS_PATH = "blueprints.views.my_requests"


class TestListUserRequests(RequestListsTestCase):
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


class TestCancelRequest(RequestWorkflowTestCase):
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
