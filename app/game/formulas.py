"""Pure formulas copied from the original engine. Do not change numbers."""


def boss_damage_from_score(score: float) -> int:
    return int(float(score or 0.0) * 5)


def tactician_bonus(score: float, has_tactician: bool) -> int:
    if has_tactician and float(score or 0.0) >= 1.0:
        return 3
    return 0


def vote_after_questions_threshold() -> float:
    return 1 / 3


def should_go_to_vote(roll: float) -> bool:
    return roll < vote_after_questions_threshold()
