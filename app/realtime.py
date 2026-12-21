from flask import request
from flask_login import current_user
from flask_socketio import emit, join_room, leave_room

from app.extensions import socketio
from app.game.helpers import (
    compute_time_left,
    normalize_boss_state,
    normalize_vote_data,
    _load_round_stats,
)
from app.models import GameDebuff, GameItem, GamePlayerState, GameState, PlayerSlot, Room


def build_room_state(room_id: int) -> dict:
    gs = GameState.query.filter_by(room_id=room_id).first()
    if not gs:
        return {"success": False, "error": "no game state"}

    time_left = compute_time_left(gs)
    vd = normalize_vote_data(gs)
    bs = normalize_boss_state(gs)
    rs = _load_round_stats(gs)

    player_states = GamePlayerState.query.filter_by(room_id=room_id).all()
    players_info = {
        ps.user_id: {"hp": ps.hp, "score": ps.score, "is_dead": ps.is_dead}
        for ps in player_states
    }

    slots = PlayerSlot.query.filter_by(room_id=room_id).all()
    slots_map = {s.user_id: s.slot_number for s in slots if s.user_id}

    items = GameItem.query.filter_by(room_id=room_id).all()
    player_items = {}
    for it in items:
        player_items.setdefault(it.user_id, []).append({
            "item_id": it.item_id,
            "is_broken": bool(it.is_broken),
            "is_active": bool(it.is_active),
        })

    debuffs = GameDebuff.query.filter_by(room_id=room_id).all()
    player_debuffs = {}
    for d in debuffs:
        player_debuffs.setdefault(d.user_id, []).append(d.debuff_id)

    try:
        shop_stock = json_loads_safe(gs.shop_stock)
    except Exception:
        shop_stock = None

    return {
        "success": True,
        "phase": gs.phase,
        "current_round": gs.current_round,
        "time_left": time_left,
        "is_paused": gs.is_paused,
        "current_answering_user_id": gs.current_answering_user_id,
        "current_question_index": gs.current_question_index,
        "current_location_id": gs.current_location_id,
        "is_shop_location": gs.is_shop_location,
        "round_random_location_id": gs.round_random_location_id,
        "boss_hp": gs.boss_hp,
        "boss_round": gs.boss_round,
        "boss_state": bs,
        "players_info": players_info,
        "player_items": player_items,
        "player_debuffs": player_debuffs,
        "slots_map": slots_map,
        "vote_data": vd,
        "shop_stock": shop_stock,
        "round_stats": rs,
    }


def json_loads_safe(raw):
    import json

    return json.loads(raw) if raw else None


def notify_room_state(room_id: int):
    payload = build_room_state(room_id)
    socketio.emit("room_state", payload, to=f"room:{room_id}")


def register_socketio_handlers():
    @socketio.on("join_game")
    def on_join_game(data):
        if not current_user.is_authenticated:
            return
        try:
            room_id = int((data or {}).get("room_id"))
        except (TypeError, ValueError):
            return
        Room.query.get_or_404(room_id)
        join_room(f"room:{room_id}")
        emit("room_state", build_room_state(room_id), to=request.sid)

    @socketio.on("leave_game")
    def on_leave_game(data):
        try:
            room_id = int((data or {}).get("room_id"))
        except (TypeError, ValueError):
            return
        leave_room(f"room:{room_id}")
