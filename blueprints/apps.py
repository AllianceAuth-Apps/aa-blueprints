"""App config for Blueprints."""

from django.apps import AppConfig

from blueprints import __version__


class BlueprintsConfig(AppConfig):
    """App config for Blueprints."""

    name = "blueprints"
    label = "blueprints"
    verbose_name = f"Blueprints v{__version__}"
