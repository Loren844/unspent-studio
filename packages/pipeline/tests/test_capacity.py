from collections.abc import Sequence

import pytest
from studio_core.compute.base import Account, Estimate, Gpu, ImageTask, Task
from studio_core.compute.fake import FakeProvider
from studio_pipeline.capacity import capacities

from .conftest import MakeStudio


class _PricedProvider(FakeProvider):
    """One unit for the keyframes of a short, two or four for its clips."""

    def estimate(self, tasks: Sequence[Task], gpu: Gpu) -> Estimate:
        if isinstance(tasks[0], ImageTask):
            assert gpu is Gpu.L4
            units = 1.0
        else:
            units = {Gpu.L4: 2.0, Gpu.A100: 4.0}[gpu]
        return Estimate(gpu, minutes=1, units=units, units_per_hour=1, measured=True)


@pytest.mark.parametrize(
    ("balance", "on_l4", "on_a100"),
    [(30, 300, 180), (4.9, 30, 0), (0, 0, 0), (-1, 0, 0)],
)
def test_a_balance_is_counted_in_whole_shorts(balance: float, on_l4: int, on_a100: int) -> None:
    l4, a100 = capacities(_PricedProvider(), balance)
    assert (l4.clips_gpu, l4.units_per_short, l4.video_seconds) == (Gpu.L4, 3, on_l4)
    assert (a100.clips_gpu, a100.units_per_short, a100.video_seconds) == (Gpu.A100, 5, on_a100)


def test_nothing_is_promised_without_a_real_balance(
    make_studio: MakeStudio, monkeypatch: pytest.MonkeyPatch
) -> None:
    studio = make_studio()
    assert studio.capacities(Account(connected=True, balance=100)) == ()
    monkeypatch.setattr(FakeProvider, "simulated", False)
    assert studio.capacities(Account(connected=False)) == ()
    assert len(studio.capacities(Account(connected=True, balance=100))) == 2
