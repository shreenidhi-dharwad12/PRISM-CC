"""Model families. All implement nn_pipeline.models.base.InterferenceModel."""
from .a_sensitivity import SensitivityPressure
from .b_lgbm import LightGBMQuantile
from .c_deepsets_gnn import DeepSetsGNN
from .d_gp import GaussianProcess

FAMILIES = {"A": SensitivityPressure, "B": LightGBMQuantile, "C": DeepSetsGNN, "D": GaussianProcess}
NAMES = {k: v.name for k, v in FAMILIES.items()}


def make(family: str, **kw):
    if family not in FAMILIES:
        raise ValueError(f"unknown model family {family!r}; choose from {sorted(FAMILIES)}")
    return FAMILIES[family](**kw)
