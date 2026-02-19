"""Validation helpers for reconciling Copilot state with game-reported values."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class ConsistencyCheck:
    """Result of comparing expected and reported weekly values."""

    matches: bool
    mismatches: list[str]


def validate_consistency(
    *,
    expected_on_hand_end: int,
    expected_backorder_end: int,
    reported_on_hand_end: int,
    reported_backorder_end: int,
    expected_accepted_local: int,
    expected_accepted_overseas: int,
    reported_accepted_local: Optional[int] = None,
    reported_accepted_overseas: Optional[int] = None,
) -> ConsistencyCheck:
    """Compare expected end-of-week values against reported values."""
    mismatches: list[str] = []

    if expected_on_hand_end != reported_on_hand_end:
        mismatches.append(
            f"on_hand_end mismatch: expected {expected_on_hand_end}, reported {reported_on_hand_end}"
        )
    if expected_backorder_end != reported_backorder_end:
        mismatches.append(
            f"backorder_end mismatch: expected {expected_backorder_end}, reported {reported_backorder_end}"
        )
    if reported_accepted_local is not None and expected_accepted_local != reported_accepted_local:
        mismatches.append(
            f"accepted_local mismatch: expected {expected_accepted_local}, reported {reported_accepted_local}"
        )
    if (
        reported_accepted_overseas is not None
        and expected_accepted_overseas != reported_accepted_overseas
    ):
        mismatches.append(
            "accepted_overseas mismatch: "
            f"expected {expected_accepted_overseas}, reported {reported_accepted_overseas}"
        )

    return ConsistencyCheck(matches=(len(mismatches) == 0), mismatches=mismatches)


def reconcile_state(
    *,
    expected_on_hand_end: int,
    expected_backorder_end: int,
    reported_on_hand_end: int,
    reported_backorder_end: int,
    trust_mode: str,
) -> tuple[int, int]:
    """Return end-of-week state according to selected trust mode."""
    if trust_mode == "trust_copilot":
        return expected_on_hand_end, expected_backorder_end
    return reported_on_hand_end, reported_backorder_end


def compare_pipelines(expected: list[int], reported: list[int]) -> ConsistencyCheck:
    """Compare expected and reported in-transit pipeline vectors."""
    if expected == reported:
        return ConsistencyCheck(matches=True, mismatches=[])
    return ConsistencyCheck(
        matches=False,
        mismatches=[f"pipeline mismatch: expected {expected}, reported {reported}"],
    )
