from app.game.formulas import (
    boss_damage_from_score,
    should_go_to_vote,
    tactician_bonus,
    vote_after_questions_threshold,
)


def test_boss_damage_from_score():
    assert boss_damage_from_score(0) == 0
    assert boss_damage_from_score(1) == 5
    assert boss_damage_from_score(2.4) == 12
    assert boss_damage_from_score(3.7) == 18


def test_tactician_bonus():
    assert tactician_bonus(0.5, True) == 0
    assert tactician_bonus(1.0, True) == 3
    assert tactician_bonus(4.0, False) == 0


def test_vote_threshold_is_one_third():
    assert vote_after_questions_threshold() == 1 / 3
    assert should_go_to_vote(0.0) is True
    assert should_go_to_vote(0.333) is True
    assert should_go_to_vote(0.34) is False
