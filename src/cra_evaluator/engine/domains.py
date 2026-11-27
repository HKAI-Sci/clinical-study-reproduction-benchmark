"""Offline demographic domains used by the frozen validator."""
import copy
import json
from importlib.resources import files


class DemographicRegistry:
    """Small replacement for the original database adapter's domain lookup."""

    def __init__(self):
        resource = files("cra_evaluator").joinpath("resources/demographic_domains.json")
        self._domains = json.loads(resource.read_text(encoding="utf-8"))

    def resolve_cohort_shell_source_value_domain(self, source_column):
        return copy.deepcopy(self._domains.get(str(source_column).strip().casefold()))


MIMIC_IV_CONCEPT_REGISTRY = DemographicRegistry()
