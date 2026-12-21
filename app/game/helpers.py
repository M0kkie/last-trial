import json
from datetime import datetime

from app.extensions import db
from app.models import GameDebuff, GameItem, GamePlayerState, GameState, HpLog


def get_user_debuff_ids(room_id: int, user_id: int) -> set[str]:
    debuffs = GameDebuff.query.filter_by(room_id=room_id, user_id=user_id).all()
    return {d.debuff_id for d in debuffs}


def get_user_item_ids(room_id: int, user_id: int) -> set[str]:
    items = GameItem.query.filter_by(room_id=room_id, user_id=user_id).all()
    return {it.item_id for it in items}


def apply_damage_modifiers(room_id: int, user_id: int, base_damage: int, source: str = "generic") -> int:
    """
    Применяет эффекты к базовому входящему урону.
    source: "generic" | "boss" | "wrong_answer"
    """
    dmg = base_damage
    debuff_ids = get_user_debuff_ids(room_id, user_id)

    # Уязвимость: +1 к ЛЮБОМУ входящему урону, но только если урон уже есть
    if 'double_damage_wrong' in debuff_ids and dmg > 0:
        dmg += 1

    # Метка предателя: +1 только к урону босса
    if 'traitor_mark' in debuff_ids and source == 'boss':
        dmg += 1

    if dmg < 0:
        dmg = 0
    return dmg


def apply_bonded_damage_if_needed(room_id: int, dead_user_id: int):
    """
    Если умер игрок с debuff 'bonded' — всем остальным 'bonded' в этой комнате наносим -1 HP.
    """
    bonded_debuffs = GameDebuff.query.filter_by(room_id=room_id, debuff_id='bonded').all()
    bonded_user_ids = {d.user_id for d in bonded_debuffs}
    if not bonded_user_ids or dead_user_id not in bonded_user_ids:
        return

    bonded_user_ids.discard(dead_user_id)
    if not bonded_user_ids:
        return

    player_states = GamePlayerState.query.filter(
        GamePlayerState.room_id == room_id,
        GamePlayerState.user_id.in_(bonded_user_ids)
    ).all()
    states_map = {ps.user_id: ps for ps in player_states}

    for uid in list(bonded_user_ids):
        ps = states_map.get(uid)
        if not ps:
            continue
        before = ps.hp or 0
        after = before - 1
        if after <= 0:
            after = 0
            ps.is_dead = True
        ps.hp = after
        hp_log = HpLog(
            room_id=room_id,
            user_id=uid,
            hp_before=before,
            hp_after=after,
            kind='bonded_death',
            meta=json.dumps({'source_user_id': dead_user_id}, ensure_ascii=False)
        )
        db.session.add(hp_log)


def apply_debt_risk_if_needed(room_id: int, dead_user_id: int):
    """
    Если умер игрок-должник (из Комнаты забытого долга) — всем с debuff 'debt_risk' нанести -1 HP
    и затем снять с них 'debt_risk'. Срабатывает при ЛЮБОЙ смерти должника, но эффект одноразовый.
    """
    gs = GameState.query.filter_by(room_id=room_id).first()
    if not gs or not gs.round_stats:
        return

    try:
        stats = json.loads(gs.round_stats)
    except Exception:
        return

    team_flags = stats.get("team_flags", {})
    debtor_id = team_flags.get("forgotten_debt_debtor_id")
    if debtor_id is None or int(debtor_id) != int(dead_user_id):
        return

    # Находим всех с debuff 'debt_risk'
    debt_debuffs = GameDebuff.query.filter_by(room_id=room_id, debuff_id='debt_risk').all()
    affected_ids = {d.user_id for d in debt_debuffs}
    if not affected_ids:
        return

    player_states = GamePlayerState.query.filter(
        GamePlayerState.room_id == room_id,
        GamePlayerState.user_id.in_(affected_ids)
    ).all()
    ps_map = {ps.user_id: ps for ps in player_states}

    for uid in list(affected_ids):
        ps = ps_map.get(uid)
        if not ps:
            continue
        before = ps.hp or 0
        after = before - 1
        if after <= 0:
            after = 0
            ps.is_dead = True
        ps.hp = after
        hp_log = HpLog(
            room_id=room_id,
            user_id=uid,
            hp_before=before,
            hp_after=after,
            kind='debt_risk_trigger',
            meta=json.dumps({'source_debtor_id': dead_user_id}, ensure_ascii=False)
        )
        db.session.add(hp_log)

    # Снимаем все debuff 'debt_risk' после срабатывания
    GameDebuff.query.filter_by(room_id=room_id, debuff_id='debt_risk').delete()

    # Обновляем round_stats: чтобы второй раз не срабатывало, можно обнулить debtor_id
    team_flags["forgotten_debt_debtor_id"] = None
    stats["team_flags"] = team_flags
    gs.round_stats = json.dumps(stats, ensure_ascii=False)


def apply_shadow_contract_team_penalty_if_needed(room_id: int, dead_user_id: int):
    """
    Если умер владелец Теневого контракта — помечаем командный штраф в team_flags.
    Срабатывает один раз. Здесь же можем при желании удалить сам предмет.
    """
    gs = GameState.query.filter_by(room_id=room_id).first()
    if not gs:
        return

    stats = _load_round_stats(gs)
    team_flags = stats.get("team_flags", {})
    owner_id = stats.get("shadow_contract_owner_id")

    if owner_id is None or int(owner_id) != int(dead_user_id):
        return

    # Если штраф уже применён — ничего не делаем
    if team_flags.get("shadow_bazaar_team_big_penalty_owner_die"):
        return

    team_flags["shadow_bazaar_team_big_penalty_owner_die"] = True

    # По желанию можно убрать сам предмет, чтобы не давал +15 очков владельцу.
    # Если этого не нужно, этот блок можно закомментировать.
    GameItem.query.filter_by(
        room_id=room_id,
        user_id=dead_user_id,
        item_id='shadow_contract'
    ).delete()

    stats["team_flags"] = team_flags
    _save_round_stats(gs, stats)


# ==================== ВСПОМОГАТЕЛЬНОЕ: round_stats и team_effects ====================

def _load_round_stats(gs: GameState) -> dict:
    try:
        data = json.loads(gs.round_stats) if gs.round_stats else {}
    except Exception:
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("rounds", {})
    data.setdefault("exchanges_total", 0)
    data.setdefault("shop_buys_total", 0)
    data.setdefault("votes_total", 0)
    data.setdefault("last_vote_had_majority", False)
    data.setdefault("shadow_contract_owner_id", None)
    data.setdefault("team_flags", {})
    return data


def _save_round_stats(gs: GameState, data: dict):
    gs.round_stats = json.dumps(data, ensure_ascii=False)


def _get_or_create_round_entry(stats: dict, round_number: int) -> dict:
    rounds = stats.setdefault("rounds", {})
    key = str(round_number)
    if key not in rounds or not isinstance(rounds[key], dict):
        rounds[key] = {
            "correct_answers": 0,
            "wrong_answers_per_user": {},
            "score_earned_this_round": {},
            "total_team_score_end": 0,
            "alive_count_end": 0,
            "dead_count_end": 0
        }
    return rounds[key]


def _is_at_least_one_vote_done(stats: dict) -> bool:
    return (stats.get("votes_total") or 0) >= 1


def _is_at_least_two_votes_done(stats: dict) -> bool:
    return (stats.get("votes_total") or 0) >= 2


def _is_at_least_one_exchange(stats: dict) -> bool:
    return (stats.get("exchanges_total") or 0) >= 1


def _is_at_least_two_shop_buys(stats: dict) -> bool:
    return (stats.get("shop_buys_total") or 0) >= 2


# ==================== ВСПОМОГАТЕЛЬНОЕ ДЛЯ ТАЙМЕРА/ФАЗ ====================

def compute_time_left(gs: GameState) -> int:
    if gs.phase not in ('questions', 'boss'):
        return gs.round_duration

    if gs.is_paused:
        return gs.round_duration

    if gs.phase == 'boss' and not gs.round_started_at:
        return 0

    if gs.phase == 'questions' and not gs.round_started_at:
        return gs.round_duration

    if not gs.round_started_at:
        return gs.round_duration

    elapsed = (datetime.utcnow() - gs.round_started_at).total_seconds()
    remaining = gs.round_duration - int(elapsed)
    return max(0, remaining)


def normalize_vote_data(gs: GameState) -> dict:
    try:
        vd = json.loads(gs.vote_data) if gs.vote_data else {}
    except Exception:
        vd = {}
    if not isinstance(vd, dict):
        vd = {}
    if 'votes' not in vd or not isinstance(vd.get('votes'), dict):
        vd['votes'] = {}
    if 'finished' not in vd:
        vd['finished'] = False
    if 'victim_id' not in vd:
        vd['victim_id'] = None
    if 'victim_source' not in vd:
        vd['victim_source'] = None
    if 'results_confirmed' not in vd:
        vd['results_confirmed'] = False
    return vd


def normalize_boss_state(gs: GameState) -> dict:
    try:
        bs = json.loads(gs.boss_state) if gs.boss_state else {}
    except Exception:
        bs = {}
    if not isinstance(bs, dict):
        bs = {}
    if 'stage' not in bs:
        bs['stage'] = 'intro'
    return bs

