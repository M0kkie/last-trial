from app.extensions import db
from app.game.helpers import _load_round_stats
from app.models import (
    BossDamageLog,
    GameDebuff,
    GameItem,
    GamePlayerState,
    GameState,
    HpLog,
    PlayerSlot,
    ScoreLog,
    User,
)


ITEM_POINT_MAP = {
    'leader_crown': 5.0,
    'secret_charm': 5.0,
    'despair_mark': 5.0,
    'shadow_contract': 15.0,
    'penalty_ticket': -5.0,
    'bandit_bonus': 3.0,
}
DEBUFF_POINT_MAP = {
    'self_vote_mark': -3.0,
    'revealed': -5.0,
}


def compute_game_stats(room):
    gs = GameState.query.filter_by(room_id=room.id).first()
    player_states = GamePlayerState.query.filter_by(room_id=room.id).all() or []
    slots = PlayerSlot.query.filter_by(room_id=room.id).all()
    slots_map = {s.user_id: s.slot_number for s in slots if s.user_id}

    user_ids = {ps.user_id for ps in player_states}
    users = User.query.filter(User.id.in_(user_ids)).all() if user_ids else []
    users_map = {u.id: u for u in users}

    score_logs = ScoreLog.query.filter_by(room_id=room.id).all()
    hp_logs = HpLog.query.filter_by(room_id=room.id).all()
    dmg_logs = BossDamageLog.query.filter_by(room_id=room.id).all()
    items = GameItem.query.filter_by(room_id=room.id).all()
    debuffs = GameDebuff.query.filter_by(room_id=room.id).all()

    stats = {}
    for ps in player_states:
        uid = ps.user_id
        stats[uid] = {
            'slot': slots_map.get(uid),
            'user': users_map.get(uid),
            'hp_start': 3,
            'hp_end': ps.hp or 0,
            'hp_lost': 0,
            'score_earned': 0.0,
            'score_given': 0.0,
            'score_received': 0.0,
            'score_spent': 0.0,
            'boss_damage': 0,
            'deaths': 0,
            'is_dead': ps.is_dead,
            'items': [],
            'debuffs': [],
            'points_hp_lost': 0.0,
            'points_score_earned': 0.0,
            'points_score_spent': 0.0,
            'points_items': 0.0,
            'points_debuffs': 0.0,
            'points_boss_damage': 0.0,
            'points_deaths': 0.0,
            'points_status': 0.0,
            'points_total': 0.0,
        }

    for it in items:
        if it.user_id in stats:
            stats[it.user_id]['items'].append(it.item_id)
    for d in debuffs:
        if d.user_id in stats:
            stats[d.user_id]['debuffs'].append(d.debuff_id)

    for log in hp_logs:
        if log.user_id not in stats:
            continue
        st = stats[log.user_id]
        lost = max(0, (log.hp_before or 0) - (log.hp_after or 0))
        st['hp_lost'] += lost
        if log.hp_before > 0 and log.hp_after <= 0:
            st['deaths'] += 1

    for log in score_logs:
        if log.user_id not in stats:
            continue
        st = stats[log.user_id]
        delta = float(log.delta or 0.0)
        if log.kind in ('earn_answer', 'earn_boss_answer'):
            st['score_earned'] += delta
        elif log.kind == 'exchange_from':
            st['score_given'] += -delta
        elif log.kind == 'exchange_to':
            st['score_received'] += delta
        elif log.kind == 'buy_item':
            st['score_spent'] += -delta

    for log in dmg_logs:
        if log.user_id not in stats:
            continue
        stats[log.user_id]['boss_damage'] += log.damage

    team_flags = (_load_round_stats(gs) if gs else {}).get("team_flags", {})

    for st in stats.values():
        st['points_hp_lost'] = -1.0 * st['hp_lost']
        st['points_score_earned'] = 1.0 * st['score_earned']
        st['points_score_spent'] = -0.5 * st['score_spent']
        if not st['is_dead']:
            st['points_items'] = sum(ITEM_POINT_MAP.get(i, 0.0) for i in st['items'])
        st['points_debuffs'] = sum(DEBUFF_POINT_MAP.get(d, -1.0) for d in st['debuffs'])
        st['points_boss_damage'] = (st['boss_damage'] // 5) * 1.0
        st['points_deaths'] = -5.0 * st['deaths']
        st['points_status'] = 5.0 if not st['is_dead'] else 0.0
        st['points_total'] = (
            st['points_hp_lost'] + st['points_score_earned'] + st['points_score_spent']
            + st['points_items'] + st['points_debuffs'] + st['points_boss_damage']
            + st['points_deaths'] + st['points_status']
        )
        if 'reckless_sacrifice' in st['debuffs'] and st['is_dead']:
            st['points_total'] -= 15.0

    team_stats = {
        'hp_lost': sum(s['hp_lost'] for s in stats.values()),
        'score_earned': sum(s['score_earned'] for s in stats.values()),
        'score_given': sum(s['score_given'] for s in stats.values()),
        'score_received': sum(s['score_received'] for s in stats.values()),
        'score_spent': sum(s['score_spent'] for s in stats.values()),
        'boss_damage': sum(s['boss_damage'] for s in stats.values()),
        'deaths': sum(s['deaths'] for s in stats.values()),
        'any_alive': any(not s['is_dead'] for s in stats.values()),
        'points_hp_lost': sum(s['points_hp_lost'] for s in stats.values()),
        'points_score_earned': sum(s['points_score_earned'] for s in stats.values()),
        'points_score_spent': sum(s['points_score_spent'] for s in stats.values()),
        'points_items': sum(s['points_items'] for s in stats.values()),
        'points_debuffs': sum(s['points_debuffs'] for s in stats.values()),
        'points_boss_damage': sum(s['points_boss_damage'] for s in stats.values()),
        'points_deaths': sum(s['points_deaths'] for s in stats.values()),
        'points_status': sum(s['points_status'] for s in stats.values()),
        'points_total': 0.0,
    }
    if team_flags.get("trial_chamber_team_penalty_applied"):
        team_stats['points_total'] -= 15.0
    if team_flags.get("stone_altar_team_penalty_applied"):
        team_stats['points_total'] -= 5.0
    if team_flags.get("survivors_barracks_team_penalty_if_lose") and not team_stats['any_alive']:
        team_stats['points_total'] -= 15.0
    if team_flags.get("despair_hall_team_big_penalty_if_lose") and not team_stats['any_alive']:
        team_stats['points_total'] -= 15.0
    if team_flags.get("shadow_bazaar_team_big_penalty_owner_die"):
        team_stats['points_total'] -= 15.0
    team_stats['points_total'] += (
        team_stats['points_hp_lost'] + team_stats['points_score_earned'] + team_stats['points_score_spent']
        + team_stats['points_items'] + team_stats['points_debuffs'] + team_stats['points_boss_damage']
        + team_stats['points_deaths'] + team_stats['points_status']
    )
    return player_states, stats, team_stats


def persist_team_score(room):
    _, _, team_stats = compute_game_stats(room)
    room.team_score = float(team_stats['points_total'])
    db.session.add(room)
    return room.team_score


def team_leaderboard(limit=20):
    from app.models import Room

    rooms = Room.query.filter(Room.team_score.isnot(None)).all()
    best = {}
    for room in rooms:
        name = room.team_name or 'Безымянная команда'
        score = float(room.team_score or 0)
        if name not in best:
            best[name] = {
                'team_name': name,
                'score': score,
                'room_id': room.id,
                'games': 0,
            }
        best[name]['games'] += 1
        if score > best[name]['score']:
            best[name]['score'] = score
            best[name]['room_id'] = room.id
    ranked = sorted(best.values(), key=lambda row: row['score'], reverse=True)
    return ranked[:limit]
