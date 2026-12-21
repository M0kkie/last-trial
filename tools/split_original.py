from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
src_lines = (ROOT / "_original_app.py").read_text(encoding="utf-8").splitlines(keepends=True)

def chunk(a, b):
    return "".join(src_lines[a - 1 : b])

models_body = chunk(29, 221)
helpers_body = chunk(235, 507)
routes_body = chunk(511, 3510)

routes_body = routes_body.replace("questions_path = BASE_DIR / 'questions.json'", "questions_path = DATA_DIR / 'questions.json'")
routes_body = routes_body.replace("locations_path = BASE_DIR / 'locations.json'", "locations_path = DATA_DIR / 'locations.json'")
routes_body = routes_body.replace("shop_path = BASE_DIR / 'shop_items.json'", "shop_path = DATA_DIR / 'shop_items.json'")
# original uses @app.route — keep that; factory will import this module after app exists
routes_body = routes_body.replace("int(total_score * 5) + extra_damage_from_tacticians", "boss_damage_from_score(total_score) + extra_damage_from_tacticians")
routes_body = routes_body.replace("dmg = int(score * 5)", "dmg = boss_damage_from_score(score)")

models_py = '''from datetime import datetime
from flask_login import UserMixin
from app.extensions import db


''' + models_body

helpers_py = '''import json
from datetime import datetime

from app.extensions import db
from app.models import GameDebuff, GameItem, GamePlayerState, GameState, HpLog


''' + helpers_body

routes_body = routes_body.replace("@app.route", "@bp.route")
routes_body = routes_body.replace("@app.get", "@bp.get")
routes_body = routes_body.replace("@app.post", "@bp.post")

routes_header = '''import json
import random
from datetime import datetime

from flask import Blueprint, render_template, redirect, url_for, request, flash, jsonify
from flask_login import login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash

from app.extensions import db
from app.config import DATA_DIR
from app.models import (
    User, Room, PlayerSlot, GameState, GamePlayerState,
    GameItem, GameDebuff, ScoreLog, HpLog, BossDamageLog,
)
from app.game.helpers import (
    get_user_debuff_ids, get_user_item_ids, apply_damage_modifiers,
    apply_bonded_damage_if_needed, apply_debt_risk_if_needed,
    apply_shadow_contract_team_penalty_if_needed,
    _load_round_stats, _save_round_stats, _get_or_create_round_entry,
    _is_at_least_one_vote_done, _is_at_least_two_votes_done,
    _is_at_least_one_exchange, _is_at_least_two_shop_buys,
    compute_time_left, normalize_vote_data, normalize_boss_state,
)
from app.game.formulas import boss_damage_from_score
from app.cache import get_open_rooms, get_own_rooms, invalidate_rooms_cache

bp = Blueprint("main", __name__)

'''

# Patch index() rooms queries
old_rooms = """    rooms = Room.query.filter_by(is_closed=False).all()
    own_rooms = []
    if current_user.is_authenticated:
        own_rooms = Room.query.filter_by(host_id=current_user.id, is_closed=False).all()

    return render_template('index.html', rooms=rooms, own_rooms=own_rooms)
"""
new_rooms = """    rooms = get_open_rooms()
    own_rooms = []
    if current_user.is_authenticated:
        own_rooms = get_own_rooms(current_user.id)

    return render_template('index.html', rooms=rooms, own_rooms=own_rooms)
"""
if old_rooms not in routes_body:
    raise SystemExit("index rooms block not found")
routes_body = routes_body.replace(old_rooms, new_rooms)

# Invalidate cache on room mutations
for needle in (
    "    db.session.commit()\n\n    return redirect(url_for('room_page', room_id=room.id))\n",
):
    pass

routes_body = routes_body.replace(
    """    for i in range(1, 9):
        slot = PlayerSlot(room_id=room.id, slot_number=i)
        db.session.add(slot)
    db.session.commit()

    return redirect(url_for('room_page', room_id=room.id))
""",
    """    for i in range(1, 9):
        slot = PlayerSlot(room_id=room.id, slot_number=i)
        db.session.add(slot)
    db.session.commit()
    invalidate_rooms_cache()

    return redirect(url_for('room_page', room_id=room.id))
""",
)

routes_body = routes_body.replace(
    """    room.is_closed = True
    room.status = 'finished'
    db.session.commit()
    flash('Комната закрыта', 'success')
    return redirect(url_for('index'))
""",
    """    room.is_closed = True
    room.status = 'finished'
    db.session.commit()
    invalidate_rooms_cache()
    flash('Комната закрыта', 'success')
    return redirect(url_for('index'))
""",
)

# vote 1/3 uses random.random() < 1/3 — keep identical
# (should_go_to_vote exists for tests)

(ROOT / "app" / "models.py").write_text(models_py, encoding="utf-8")
(ROOT / "app" / "game").mkdir(parents=True, exist_ok=True)
(ROOT / "app" / "game" / "helpers.py").write_text(helpers_py, encoding="utf-8")
(ROOT / "app" / "routes.py").write_text(routes_header + routes_body, encoding="utf-8")
print("ok")
