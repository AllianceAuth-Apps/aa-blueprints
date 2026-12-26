from unittest.mock import patch

from django.urls import reverse

from app_utils.testdata_factories import UserMainFactory
from app_utils.testing import json_response_to_python

from blueprints.models import Request
from blueprints.tests.test_views._base import (
    RequestListsTestCase,
    RequestWorkflowTestCase,
    notification_count,
)
from blueprints.tests.testdata.factory import RequestFactory as BlueprintRequestFactory

VIEWS_PATH = "blueprints.views.manage_requests"


class TestListOpenRequests(RequestListsTestCase):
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


class TestMarkRequest(RequestWorkflowTestCase):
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
        self.assertEqual(response.url, reverse("blueprints:manage_requests"))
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
        self.assertEqual(response.url, reverse("blueprints:manage_requests"))
        self.assertTrue(mock_messages.info.called)
        user_request.refresh_from_db()
        self.assertEqual(user_request.status, Request.STATUS_FULFILLED)
        self.assertEqual(user_request.fulfulling_user, self.user_owner)
        self.assertEqual(notification_count(self.user_requestor), 1)
        self.assertEqual(notification_count(self.user_owner), 0)
        self.assertEqual(notification_count(self.user_other_approver), 0)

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
        self.assertEqual(response.url, reverse("blueprints:manage_requests"))
        self.assertTrue(mock_messages.info.called)
        user_request.refresh_from_db()
        self.assertEqual(user_request.status, Request.STATUS_OPEN)
        self.assertIsNone(user_request.fulfulling_user)
        self.assertEqual(notification_count(self.user_requestor), 1)
        self.assertEqual(notification_count(self.user_owner), 0)
        self.assertEqual(notification_count(self.user_other_approver), 1)

    @patch("blueprints.views._common.messages")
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
        response = self.client.post(
            reverse("blueprints:managed_request_cancelled", args=[user_request.pk])
        )
        # then
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("blueprints:manage_requests"))
        self.assertTrue(mock_messages.info.called)
        user_request.refresh_from_db()
        self.assertEqual(user_request.status, Request.STATUS_CANCELLED)
        self.assertIsNone(user_request.fulfulling_user)
        self.assertEqual(notification_count(self.user_requestor), 1)
        self.assertEqual(notification_count(self.user_owner), 0)
        self.assertEqual(notification_count(self.user_other_approver), 1)

    def test_should_not_cancel_request_without_permission(self):
        # given the requestor, who may only cancel it from the other page
        user_request = BlueprintRequestFactory(
            blueprint=self.blueprint, requesting_user=self.user_requestor
        )
        self.client.force_login(self.user_requestor)
        # when
        response = self.client.post(
            reverse("blueprints:managed_request_cancelled", args=[user_request.pk])
        )
        # then
        self.assertEqual(response.status_code, 302)
        self.assertNotEqual(response.url, reverse("blueprints:manage_requests"))
        user_request.refresh_from_db()
        self.assertEqual(user_request.status, Request.STATUS_OPEN)
