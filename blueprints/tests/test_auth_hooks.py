from django.test import RequestFactory

from app_utils.testdata_factories import UserMainFactory
from app_utils.testing import NoSocketsTestCase

from blueprints.auth_hooks import BlueprintLibraryMenuItem


class TestBlueprintLibraryMenuItem(NoSocketsTestCase):
    def test_should_show_menu_item_with_basic_access_only(self):
        cases = [(["blueprints.basic_access"], True), ([], False)]
        for permissions, is_visible in cases:
            with self.subTest(permissions=permissions):
                # given
                request = RequestFactory().get("/")
                request.user = UserMainFactory(permissions__=permissions)
                # when
                result = BlueprintLibraryMenuItem().render(request)
                # then
                self.assertIs("Blueprint Library" in result, is_visible)
