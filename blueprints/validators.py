"""Validators for Blueprints."""

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

MAX_MATERIAL_EFFICIENCY = 10
MAX_TIME_EFFICIENCY = 20


def validate_material_efficiency(value):
    """Raise error if a given value is not valid as material efficiency."""
    if value > MAX_MATERIAL_EFFICIENCY or value < 0:
        raise ValidationError(_("%s is not a valid material efficiency") % value)


def validate_time_efficiency(value):
    """Raise error if a given value is not valid as time efficiency."""
    if value % 2 != 0 or value > MAX_TIME_EFFICIENCY or value < 0:
        raise ValidationError(_("%s is not a valid time efficiency") % value)
