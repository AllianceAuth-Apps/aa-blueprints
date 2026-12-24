"""Alliance Auth hooks for Blueprints."""

from django.utils.translation import gettext_lazy as _

from allianceauth import hooks
from allianceauth.services.hooks import MenuItemHook, UrlHook

from blueprints import urls
from blueprints.models import Request


class BlueprintLibraryMenuItem(MenuItemHook):
    """This class ensures only authorized users will see the menu entry"""

    def __init__(self):
        """Initialize the menu item."""
        # setup menu entry for sidebar
        MenuItemHook.__init__(
            self,
            _("Blueprint Library"),
            "fas fa-scroll fa-fw",
            "blueprints:index",
            navactive=["blueprints:index"],
        )

    def render(self, request):
        """Render the menu item, or nothing when the user has no access."""
        if request.user.has_perm("blueprints.basic_access"):
            if request.user.has_perm("blueprints.manage_requests"):
                app_count = Request.objects.open_requests_total_count(request.user)
            else:
                app_count = None
            self.count = app_count if app_count and app_count > 0 else None
            return MenuItemHook.render(self, request)
        return ""


@hooks.register("menu_item_hook")
def register_menu():
    """Register the menu item."""
    return BlueprintLibraryMenuItem()


@hooks.register("url_hook")
def register_urls():
    """Register the URLs."""
    return UrlHook(urls, "blueprints", r"^blueprints/")
