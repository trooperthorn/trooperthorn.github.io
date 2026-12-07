"""The Problem record shared by every check, and its one-line report format."""

from typing import NamedTuple


class Problem(NamedTuple):
    rule: str
    file: str
    message: str


def format_problem(problem: Problem) -> str:
    """Return '<RULE> <file>: <message>', the line check.py prints for a failure."""
    return f"{problem.rule} {problem.file}: {problem.message}"
