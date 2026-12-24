from io import StringIO
from unittest.mock import patch

from django.core.management import call_command

from app_utils.testing import NoSocketsTestCase

from blueprints import __title__
from blueprints.constants import EVE_CATEGORY_ID_BLUEPRINT

COMMANDS_PATH = "blueprints.management.commands"


class TestCommands(NoSocketsTestCase):
    @patch(COMMANDS_PATH + ".blueprints_update_all.update_all_locations")
    @patch(COMMANDS_PATH + ".blueprints_update_all.update_all_blueprints")
    def test_update_all_should_start_tasks(self, mock_blueprints, mock_locations):
        # when
        call_command("blueprints_update_all", stdout=StringIO())
        # then
        self.assertEqual(mock_blueprints.delay.call_count, 1)
        self.assertEqual(mock_locations.delay.call_count, 1)

    @patch(COMMANDS_PATH + ".blueprints_load_types.call_command")
    def test_load_types_should_load_blueprint_category(self, mock_call_command):
        # when
        call_command("blueprints_load_types", stdout=StringIO())
        # then
        mock_call_command.assert_called_once_with(
            "eveuniverse_load_types",
            __title__,
            "--category_id",
            str(EVE_CATEGORY_ID_BLUEPRINT),
        )
