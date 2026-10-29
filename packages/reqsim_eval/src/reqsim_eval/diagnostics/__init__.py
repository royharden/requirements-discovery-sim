"""Evaluator-only, outcome-preserving relabel and fixed-trajectory diagnostics.

``export_blind_relabel`` returns a public worksheet and a separate private join
map. Do not publish the second object. ``import_blind_relabels`` joins complete
custodian labels back to authorized origins. ``fixed_trajectory_substitution``
compares only recorded selections with gold; it never runs an adaptive agent.
"""

from .relabel import export_blind_relabel, import_blind_relabels
from .trajectory import fixed_trajectory_substitution

__all__ = [
    "export_blind_relabel",
    "import_blind_relabels",
    "fixed_trajectory_substitution",
]
