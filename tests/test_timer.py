from datetime import datetime, timedelta
from types import SimpleNamespace

from app.game.helpers import compute_time_left


def _gs(**kwargs):
    data = dict(
        phase="questions",
        is_paused=False,
        round_duration=60,
        round_started_at=datetime.utcnow(),
    )
    data.update(kwargs)
    return SimpleNamespace(**data)


def test_paused_timer_returns_remaining_duration():
    gs = _gs(is_paused=True, round_duration=41)
    assert compute_time_left(gs) == 41


def test_non_timer_phase_returns_duration():
    gs = _gs(phase="vote", round_duration=60)
    assert compute_time_left(gs) == 60
