"""Risk rules. OWNER: Person 2.

Rules must have stable rule IDs and be validated against synthetic test cases.
"""

from typing import Any


def evaluate_risk_rules(application_fields: dict[str, str]) -> dict[str, Any]:
    """Return a risk score, category, and reasons keyed by rule ID. Owned by Person 2."""
    raise NotImplementedError("Risk rules are not yet implemented (owned by Person 2).")