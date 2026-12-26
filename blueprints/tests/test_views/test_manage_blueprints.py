from unittest.mock import Mock, patch

from django.contrib.sessions.middleware import SessionMiddleware
from django.test import RequestFactory, TestCase
from django.urls import reverse

from allianceauth.eveonline.models import EveCorporationInfo
from app_utils.testdata_factories import EveCorporationInfoFactory, UserMainFactory
from app_utils.testing import json_response_to_python

from blueprints.models import Owner
from blueprints.tests.test_views._base import (
    BlueprintsDataTestCase,
    NameEscapingTestCase,
    RequestWorkflowTestCase,
)
from blueprints.tests.testdata.factory import BlueprintFactory, OwnerCharacterFactory
from blueprints.views.manage_blueprints import (
    add_corporation_blueprint_owner,
    add_personal_blueprint_owner,
    list_user_owners,
    remove_owner,
)

VIEWS_PATH = "blueprints.views.manage_blueprints"


class TestManageOwners(BlueprintsDataTestCase):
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

    def test_should_have_modal_to_confirm_removing_an_owner(self):
        # given
        self.client.force_login(self.user_owner)
        # when
        response = self.client.get(reverse("blueprints:manage_blueprints"))
        # then
        self.assertContains(response, 'id="modalRemoveOwner"')

    @patch(VIEWS_PATH + ".messages")
    def test_remove_owner(self, mock_messages):
        request = self.factory.post(
            reverse("blueprints:remove_owner", args=[self.owner.pk])
        )
        request.user = self.user_owner
        response = remove_owner(request, self.owner.pk)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("blueprints:manage_blueprints"))
        self.assertTrue(mock_messages.info.called)
        self.assertEqual(Owner.objects.filter(pk=self.owner.pk).first(), None)


class TestNameEscaping(NameEscapingTestCase):
    def test_should_escape_names_in_owners(self):
        # when
        data = self._get("list_user_owners")
        # then
        self.assertCountEqual(
            [row["name"] for row in data], [self.CHARACTER, self.CORPORATION]
        )


class TestRemoveOwner(RequestWorkflowTestCase):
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
        self.assertEqual(response.url, reverse("blueprints:manage_blueprints"))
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
        self.assertEqual(response.url, reverse("blueprints:manage_blueprints"))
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
        self.assertEqual(response.url, reverse("blueprints:manage_blueprints"))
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
        self.assertEqual(response.url, reverse("blueprints:manage_blueprints"))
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
