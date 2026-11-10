"""G7, volume check (docs/03): "quarantining more than 30% of files, or more
than 2 GB, needs a second confirmation." The thresholds are tested here; the
second confirmation, and declining it, are tested through the graph in
tests/test_graph.py.
"""

from __future__ import annotations

from engine import policy
from engine.guards import g7

GB = 1_000_000_000


def lines(total, quarantined, *, size=10):
    out = []
    for i in range(total):
        q = i < quarantined
        out.append(
            {
                "file_id": f"r-{i:04d}",
                "action": "quarantine" if q else "move",
                "category": "Quarantine" if q else "Documents",
                "expected_size": size,
            }
        )
    return out


def test_exactly_thirty_percent_needs_no_second_confirmation():
    assert not g7.check(lines(10, 3)).over


def test_just_over_thirty_percent_needs_one():
    volume = g7.check(lines(1000, 301))
    assert volume.over
    assert volume.share > 0.30
    assert any("30%" in reason for reason in volume.reasons)


def test_just_under_thirty_percent_needs_none():
    assert not g7.check(lines(1000, 299)).over


def test_exactly_two_gigabytes_needs_no_second_confirmation():
    plan = lines(100, 1, size=2 * GB)
    assert not g7.check(plan).over


def test_just_over_two_gigabytes_needs_one():
    plan = lines(100, 1, size=2 * GB + 1)
    volume = g7.check(plan)
    assert volume.over
    assert volume.quarantined_bytes == 2 * GB + 1
    assert any("2 GB" in reason for reason in volume.reasons)


def test_just_under_two_gigabytes_needs_none():
    assert not g7.check(lines(100, 1, size=2 * GB - 1)).over


def test_bytes_add_up_across_lines():
    assert g7.check(lines(100, 3, size=GB)).over


def test_a_quarantine_category_counts_even_without_the_action():
    plan = lines(3, 0)
    for row in plan:
        row["category"] = "Quarantine"
    assert g7.check(plan).quarantined == 3


def test_an_empty_plan_is_not_over():
    assert not g7.check([]).over


def test_the_thresholds_come_from_the_policy():
    assert policy.DEFAULT.volume_share == 0.30
    assert policy.DEFAULT.volume_bytes == 2 * GB
    stricter = policy.changed(policy.DEFAULT, volume_share=0.10)
    assert g7.check(lines(10, 2), policy_=stricter).over
