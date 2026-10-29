"""Closed predicate interpreter and pure state-effect grader."""
from .dsl import evaluate
from .grader import compare_truth_vector, grade

__all__ = ["evaluate", "grade", "compare_truth_vector"]
