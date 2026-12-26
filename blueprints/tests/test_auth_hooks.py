from django.test import RequestFactory
from django.urls import reverse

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

    def test_should_highlight_menu_item_on_all_pages(self):
        user = UserMainFactory(permissions__=["blueprints.basic_access"])
        for page in ["index", "my_requests", "open_requests", "manage_blueprints"]:
            with self.subTest(page=page):
                # given
                request = RequestFactory().get(reverse(f"blueprints:{page}"))
                request.user = user
                # when
                result = BlueprintLibraryMenuItem().render(request)
                # then
                self.assertRegex(result, r'<a\s+class="([^"]* )?active')
