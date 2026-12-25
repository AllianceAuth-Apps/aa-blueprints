"""Global constants for Blueprints."""

from enum import IntEnum


class EveCategoryId(IntEnum):
    """Eve Online named category IDs"""

    BLUEPRINT = 9


class EveGroupId(IntEnum):
    """Eve Online named group IDs"""

    BIOCHEMICAL_REACTION_FORMULAS = 1890
    COMPOSITE_REACTION_FORMULAS = 1888
    MOLECULAR_FORGED_REACTION_FORMULAS = 4097
    POLYMER_REACTION_FORMULAS = 1889


REACTION_FORMULA_GROUP_IDS = frozenset(
    {
        EveGroupId.BIOCHEMICAL_REACTION_FORMULAS,
        EveGroupId.COMPOSITE_REACTION_FORMULAS,
        EveGroupId.MOLECULAR_FORGED_REACTION_FORMULAS,
        EveGroupId.POLYMER_REACTION_FORMULAS,
    }
)


class EveTypeId(IntEnum):
    """Eve Online named type IDs"""

    SOLAR_SYSTEM = 5
