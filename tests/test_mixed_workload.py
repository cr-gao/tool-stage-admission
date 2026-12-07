from experiments.mixed_workload import schedule_classes
import pytest


def test_mix_preserves_class_counts_and_reproducibility():
    for pattern in ('shuffled', 'bursty'):
        a = schedule_classes(400, pattern, 3)
        assert a.count('large') == a.count('small') == 200
        assert a == schedule_classes(400, pattern, 3)
    assert schedule_classes(400, 'shuffled', 3) != schedule_classes(400, 'shuffled', 4)
    assert schedule_classes(400, 'bursty', 3)[:40] == ['large'] * 40


def test_control_contains_only_large_requests():
    assert schedule_classes(80, 'heavy', 0) == ['large'] * 80


def test_configurable_bursts_keep_same_mix():
    for block in (10, 40, 160):
        clustered = schedule_classes(1600, 'bursty', 0, block)
        shuffled = schedule_classes(1600, 'shuffled', 0, block)
        assert sorted(clustered) == sorted(shuffled)
        assert clustered[:block] == ['large'] * block
    with pytest.raises(ValueError):
        schedule_classes(400, 'bursty', 0, 0)
    with pytest.raises(ValueError):
        schedule_classes(400, 'bursty', 0, 160)
