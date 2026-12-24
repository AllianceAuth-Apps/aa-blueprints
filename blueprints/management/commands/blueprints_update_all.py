"""Refresh all blueprints and locations."""

from django.core.management.base import BaseCommand

from blueprints.tasks import update_all_blueprints, update_all_locations


class Command(BaseCommand):
    """Command definition."""

    help = "Refreshes all blueprints and locations"

    def handle(self, *args, **options):
        """Run the command."""
        update_all_blueprints.delay()
        update_all_locations.delay()
        self.stdout.write("Blueprint and location refresh tasks enqueued.")
