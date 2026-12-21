import json
import random
from datetime import datetime
from pathlib import Path
import os

from flask import Flask, render_template, redirect, url_for, request, flash, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager, UserMixin, login_user,
    login_required, logout_user, current_user
)
from werkzeug.security import generate_password_hash, check_password_hash

BASE_DIR = Path(__file__).resolve().parent

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret-key-change-me')
app.config['SQLALCHEMY_DATABASE_URI'] = f"sqlite:///{BASE_DIR / 'game.db'}"
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'index'


# ==================== МОДЕЛИ ====================

class User(UserMixin, db.Model):
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(40), unique=True, nullable=False)
    password = db.Column(db.String(128), nullable=False)
    games_played = db.Column(db.Integer, default=0)
    games_hosted = db.Column(db.Integer, default=0)


class Room(db.Model):
    __tablename__ = 'rooms'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    host_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    status = db.Column(db.String(20), default='waiting')  # waiting/playing/finished
    team_name = db.Column(db.String(80), default='Безымянная команда')
    is_closed = db.Column(db.Boolean, default=False)

    host = db.relationship('User', backref='hosted_rooms')


class PlayerSlot(db.Model):
    __tablename__ = 'player_slots'

    id = db.Column(db.Integer, primary_key=True)
    room_id = db.Column(db.Integer, db.ForeignKey('rooms.id'), nullable=False)
    slot_number = db.Column(db.Integer, nullable=False)  # 1..8
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    is_ready = db.Column(db.Boolean, default=False)

    room = db.relationship('Room', backref='slots')
    user = db.relationship('User', backref='slots')


class GameState(db.Model):
    __tablename__ = 'game_states'

    id = db.Column(db.Integer, primary_key=True)
    room_id = db.Column(db.Integer, db.ForeignKey('rooms.id'), unique=True, nullable=False)

    used_question_indices = db.Column(db.Text, default='[]')

    # Фазы:
    # wait          — ожидание следующего раунда
    # questions     — раунд с вопросами
    # vote          — идёт голосование
    # vote_results  — завершено голосование, показываем результаты
    # location      — стадия с локацией/лавкой
    # boss          — бой с боссом
    # ended         — игра закончена
    current_round = db.Column(db.Integer, default=1)
    phase = db.Column(db.String(20), default='wait')

    round_started_at = db.Column(db.DateTime, nullable=True)
    round_duration = db.Column(db.Integer, default=60)

    current_answering_user_id = db.Column(db.Integer, nullable=True)
    current_question_index = db.Column(db.Integer, nullable=True)

    current_location_id = db.Column(db.String(64), nullable=True)
    is_shop_location = db.Column(db.Boolean, default=False)

    round_random_location_id = db.Column(db.String(64), nullable=True)

    boss_hp = db.Column(db.Integer, default=100)
    boss_round = db.Column(db.Integer, default=0)

    # Флаг паузы таймера (для вопросов и босса)
    is_paused = db.Column(db.Boolean, default=False)

    # Ассортимент лавки может не быть (None) или это JSON‑список предметов
    shop_stock = db.Column(db.Text, default=None)

    # Подфаза боя с боссом + временные данные.
    boss_state = db.Column(db.Text, default=None)

    # Данные голосования.
    # Формат: {"votes": {"voter_id": "target_id", ...}, "finished": bool,
    #          "victim_id": int|null, "victim_source": str|null,
    #          "results_confirmed": bool}
    vote_data = db.Column(db.Text, default=None)

    room = db.relationship('Room', backref=db.backref('game_state', uselist=False))

    # командные флаги для team_effects локаций
    team_flag_stone_altar_used = db.Column(db.Boolean, default=False)
    team_flag_trial_chamber_used = db.Column(db.Boolean, default=False)
    team_flag_survivors_barracks_used = db.Column(db.Boolean, default=False)
    team_flag_despair_hall_used = db.Column(db.Boolean, default=False)
    team_flag_shadow_bazaar_used = db.Column(db.Boolean, default=False)

    # статистика по раундам и командные флаги (см. комментарий в исходном коде)
    round_stats = db.Column(db.Text, default=None)

    def get_used_indices(self):
        try:
            return json.loads(self.used_question_indices)
        except Exception:
            return []

    def set_used_indices(self, indices):
        self.used_question_indices = json.dumps(indices)


class GamePlayerState(db.Model):
    __tablename__ = 'game_player_states'

    id = db.Column(db.Integer, primary_key=True)
    room_id = db.Column(db.Integer, db.ForeignKey('rooms.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    hp = db.Column(db.Integer, default=3)
    # score теперь float для поддержки 0.5 и т.п.
    score = db.Column(db.Float, default=0.0)
    is_dead = db.Column(db.Boolean, default=False)

    room = db.relationship('Room', backref='player_states')
    user = db.relationship('User', backref='game_states')

    __table_args__ = (
        db.UniqueConstraint('room_id', 'user_id', name='uq_room_user'),
    )


class GameItem(db.Model):
    __tablename__ = 'game_items'

    id = db.Column(db.Integer, primary_key=True)
    room_id = db.Column(db.Integer, db.ForeignKey('rooms.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    item_id = db.Column(db.String(64), nullable=False)

    is_broken = db.Column(db.Boolean, default=False)  # Сломан / исчерпан
    is_active = db.Column(db.Boolean, default=True)  # Для одноразовых: пока не использован

    room = db.relationship('Room', backref='game_items')
    user = db.relationship('User', backref='game_items')


class GameDebuff(db.Model):
    __tablename__ = 'game_debuffs'

    id = db.Column(db.Integer, primary_key=True)
    room_id = db.Column(db.Integer, db.ForeignKey('rooms.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    debuff_id = db.Column(db.String(64), nullable=False)

    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class ScoreLog(db.Model):
    __tablename__ = 'score_logs'

    id = db.Column(db.Integer, primary_key=True)
    room_id = db.Column(db.Integer, db.ForeignKey('rooms.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    # delta теперь float
    delta = db.Column(db.Float, nullable=False)
    kind = db.Column(db.String(32), nullable=False)
    meta = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class HpLog(db.Model):
    __tablename__ = 'hp_logs'

    id = db.Column(db.Integer, primary_key=True)
    room_id = db.Column(db.Integer, db.ForeignKey('rooms.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    hp_before = db.Column(db.Integer, nullable=False)
    hp_after = db.Column(db.Integer, nullable=False)
    kind = db.Column(db.String(32), nullable=False)
    meta = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class BossDamageLog(db.Model):
    __tablename__ = 'boss_damage_logs'

    id = db.Column(db.Integer, primary_key=True)
    room_id = db.Column(db.Integer, db.ForeignKey('rooms.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    boss_round = db.Column(db.Integer, nullable=False)
    damage = db.Column(db.Integer, nullable=False)
    score_used = db.Column(db.Float, nullable=False)

    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


@login_manager.user_loader
def load_user(user_id: str):
    return User.query.get(int(user_id))


@app.context_processor
def inject_user():
    return {'user': current_user}


# ==================== ВСПОМОГАТЕЛЬНОЕ: ЭФФЕКТЫ ====================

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


# ==================== МАРШРУТЫ: АВТОРИЗАЦИЯ/ГЛАВНАЯ ====================

@app.route('/', methods=['GET', 'POST'])
def index():
    if request.method == 'POST':
        # Регистрация
        if 'username_register' in request.form:
            username = request.form.get('username_register', '').strip()
            password = request.form.get('password_register', '').strip()

            if not username or not password:
                flash('Заполните все поля регистрации', 'error')
                return redirect(url_for('index'))

            if User.query.filter_by(username=username).first():
                flash('Такой ник уже занят', 'error')
                return redirect(url_for('index'))

            user = User(username=username,
                        password=generate_password_hash(password))
            db.session.add(user)
            db.session.commit()
            login_user(user)
            return redirect(url_for('index'))

        # Логин
        if 'username_login' in request.form:
            username = request.form.get('username_login', '').strip()
            password = request.form.get('password_login', '').strip()

            user = User.query.filter_by(username=username).first()
            if not user or not check_password_hash(user.password, password):
                flash('Неверный ник или пароль', 'error')
                return redirect(url_for('index'))

            login_user(user)
            return redirect(url_for('index'))

    rooms = Room.query.filter_by(is_closed=False).all()
    own_rooms = []
    if current_user.is_authenticated:
        own_rooms = Room.query.filter_by(host_id=current_user.id, is_closed=False).all()

    return render_template('index.html', rooms=rooms, own_rooms=own_rooms)


@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('index'))


# ==================== МАРШРУТЫ: КОМНАТЫ ====================

@app.route('/create-room', methods=['POST'])
def create_room():
    if not current_user.is_authenticated:
        flash('Для создания комнаты нужно войти', 'error')
        return redirect(url_for('index'))

    room_name = request.form.get('room_name', '').strip() or 'Новая комната'
    room = Room(name=room_name, host_id=current_user.id)
    db.session.add(room)
    db.session.commit()

    for i in range(1, 9):
        slot = PlayerSlot(room_id=room.id, slot_number=i)
        db.session.add(slot)
    db.session.commit()

    return redirect(url_for('room_page', room_id=room.id))


@app.route('/rooms/<int:room_id>', methods=['GET', 'POST'])
def room_page(room_id: int):
    room = Room.query.get_or_404(room_id)

    if request.method == 'GET' and room.status == 'playing':
        return redirect(url_for('game_page', room_id=room.id))

    if request.method == 'POST':
        action = request.form.get('action', '')

        # Изменение названия команды (ведущий)
        if 'team_name' in request.form and current_user.is_authenticated and current_user.id == room.host_id:
            new_name = request.form.get('team_name', '').strip() or 'Безымянная команда'
            room.team_name = new_name
            db.session.commit()
            return redirect(url_for('room_page', room_id=room.id))

        # Занять слот
        if action == 'take_slot' and current_user.is_authenticated and not room.is_closed:
            if current_user.id == room.host_id:
                flash('Ведущий не может занимать слоты игроков', 'error')
                return redirect(url_for('room_page', room_id=room.id))

            slot_id = request.form.get('slot_id', type=int)
            slot = PlayerSlot.query.filter_by(id=slot_id, room_id=room.id).first()
            if slot and slot.user_id is None:
                prev_slots = PlayerSlot.query.filter_by(room_id=room.id, user_id=current_user.id).all()
                for ps in prev_slots:
                    ps.user_id = None
                    ps.is_ready = False

                slot.user_id = current_user.id
                slot.is_ready = False
                db.session.commit()
            return redirect(url_for('room_page', room_id=room.id))

        # Игрок: готов/не готов
        if action == 'toggle_ready' and current_user.is_authenticated and not room.is_closed:
            my_slot = PlayerSlot.query.filter_by(room_id=room.id, user_id=current_user.id).first()
            if my_slot:
                my_slot.is_ready = not my_slot.is_ready
                db.session.commit()
            return redirect(url_for('room_page', room_id=room.id))

        # Игрок: освободить слот
        if action == 'free_slot' and current_user.is_authenticated and not room.is_closed:
            my_slot = PlayerSlot.query.filter_by(room_id=room.id, user_id=current_user.id).first()
            if my_slot:
                my_slot.user_id = None
                my_slot.is_ready = False
                db.session.commit()
            return redirect(url_for('room_page', room_id=room.id))

        # Игрок: выйти из комнаты
        if action == 'leave_room' and current_user.is_authenticated:
            my_slot = PlayerSlot.query.filter_by(room_id=room.id, user_id=current_user.id).first()
            if my_slot:
                my_slot.user_id = None
                my_slot.is_ready = False
                db.session.commit()
            return redirect(url_for('index'))

        # Ведущий: старт/закрыть
        if action == 'start_or_close' and current_user.is_authenticated and current_user.id == room.host_id:
            host_action = request.form.get('host_action')
            if host_action == 'start':
                taken_slots = PlayerSlot.query.filter(
                    PlayerSlot.room_id == room.id,
                    PlayerSlot.user_id.isnot(None)
                ).all()
                all_ready = all(s.is_ready for s in taken_slots) if taken_slots else False

                if all_ready:
                    room.status = 'playing'
                    db.session.commit()

                    for slot in taken_slots:
                        existing_state = GamePlayerState.query.filter_by(
                            room_id=room.id, user_id=slot.user_id
                        ).first()
                        if not existing_state:
                            ps = GamePlayerState(room_id=room.id, user_id=slot.user_id, hp=3, score=0.0)
                            db.session.add(ps)
                    db.session.commit()

                    return redirect(url_for('game_page', room_id=room.id))
                else:
                    flash('Не все игроки готовы', 'error')
                    return redirect(url_for('room_page', room_id=room.id))

            if host_action == 'close':
                room.is_closed = True
                room.status = 'finished'
                db.session.commit()
                flash('Ведущий закрыл комнату', 'error')
                return redirect(url_for('index'))

    slots = PlayerSlot.query.filter_by(room_id=room.id).order_by(PlayerSlot.slot_number).all()
    return render_template('room.html', room=room, slots=slots)


@app.route('/join/<int:room_id>')
def join_room_or_game(room_id: int):
    room = Room.query.get_or_404(room_id)

    if room.status == 'playing':
        return redirect(url_for('game_page', room_id=room.id))
    else:
        return redirect(url_for('room_page', room_id=room.id))


# ==================== ИГРОВАЯ КОМНАТА ====================

@app.route('/game/<int:room_id>')
def game_page(room_id: int):
    room = Room.query.get_or_404(room_id)

    # вопросы
    questions_path = BASE_DIR / 'questions.json'
    if questions_path.exists():
        with open(questions_path, 'r', encoding='utf-8') as f:
            questions = json.load(f)
    else:
        questions = []

    # локации
    locations_path = BASE_DIR / 'locations.json'
    if locations_path.exists():
        with open(locations_path, 'r', encoding='utf-8') as f:
            locations = json.load(f)
    else:
        locations = []

    # лавка
    shop_path = BASE_DIR / 'shop_items.json'
    if shop_path.exists():
        with open(shop_path, 'r', encoding='utf-8') as f:
            shop_items = json.load(f)
    else:
        shop_items = []

    # состояние игры
    game_state = GameState.query.filter_by(room_id=room.id).first()
    if not game_state:
        game_state = GameState(
            room_id=room.id,
            used_question_indices='[]',
            current_round=1,
            phase='wait',
            round_started_at=None,
            round_duration=60,
            boss_hp=100,
            boss_round=0,
            is_paused=False,
            boss_state=json.dumps({"stage": "intro"}, ensure_ascii=False),
            vote_data=json.dumps({"votes": {}, "finished": False, "victim_id": None, "victim_source": None,
                                  "results_confirmed": False}, ensure_ascii=False),
            round_stats=json.dumps({
                "rounds": {},
                "exchanges_total": 0,
                "shop_buys_total": 0,
                "votes_total": 0,
                "last_vote_had_majority": False,
                "shadow_contract_owner_id": None,
                "team_flags": {}
            }, ensure_ascii=False)
        )
        db.session.add(game_state)
        db.session.commit()
    else:
        vd = normalize_vote_data(game_state)
        game_state.vote_data = json.dumps(vd, ensure_ascii=False)

        bs = normalize_boss_state(game_state)
        game_state.boss_state = json.dumps(bs, ensure_ascii=False)

        rs = _load_round_stats(game_state)
        _save_round_stats(game_state, rs)

        db.session.commit()

    used_indices = game_state.get_used_indices()
    time_left = compute_time_left(game_state)

    # состояние игроков
    player_states = GamePlayerState.query.filter_by(room_id=room.id).all()
    players_info = {
        ps.user_id: {'hp': ps.hp, 'score': ps.score, 'is_dead': ps.is_dead}
        for ps in player_states
    }

    # карта слотов
    slots = PlayerSlot.query.filter_by(room_id=room.id).all()
    slots_map = {s.user_id: s.slot_number for s in slots if s.user_id}

    # предметы игроков
    items = GameItem.query.filter_by(room_id=room.id).all()
    player_items = {}
    for it in items:
        player_items.setdefault(it.user_id, []).append({
            'item_id': it.item_id,
            'is_broken': bool(it.is_broken),
            'is_active': bool(it.is_active)
        })

    # ассортимент лавки
    shop_stock = None
    if game_state.shop_stock:
        try:
            shop_stock = json.loads(game_state.shop_stock)
        except Exception:
            shop_stock = None

    # состояние босса
    try:
        boss_state_obj = json.loads(game_state.boss_state) if game_state.boss_state else {"stage": "intro"}
    except Exception:
        boss_state_obj = {"stage": "intro"}

    return render_template(
        'game.html',
        room=room,
        questions=questions,
        used_question_indices=used_indices,
        players_info=players_info,
        locations=locations,
        shop_items=shop_items,
        player_items=player_items,
        game_state=game_state,
        time_left=time_left,
        shop_stock=shop_stock,
        boss_state_obj=boss_state_obj,
        slots_map=slots_map
    )


# ======= РЕЗУЛЬТАТЫ ИГРЫ =======

@app.route('/game/results/<int:room_id>')
@login_required
def game_results(room_id: int):
    room = Room.query.get_or_404(room_id)
    gs = GameState.query.filter_by(room_id=room.id).first()

    player_states = GamePlayerState.query.filter_by(room_id=room.id).all()
    if not player_states:
        player_states = []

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
        if it.user_id not in stats:
            continue
        stats[it.user_id]['items'].append(it.item_id)

    for d in debuffs:
        if d.user_id not in stats:
            continue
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
        else:
            pass

    for log in dmg_logs:
        if log.user_id not in stats:
            continue
        st = stats[log.user_id]
        st['boss_damage'] += log.damage

    ITEM_POINT_MAP = {
        'leader_crown': 5.0,
        'secret_charm': 5.0,
        'despair_mark': 5.0,
        'shadow_contract': 15.0,
        'penalty_ticket': -5.0,  # Штрафной билет из Каменного алтаря
        'bandit_bonus': 3.0,
    }
    DEBUFF_POINT_MAP = {
        # 'reckless_sacrifice' убираем из прямой карты, считаем отдельно по условию смерти
        'self_vote_mark': -3.0,
        'revealed': -5.0
    }

    team_stats_source = _load_round_stats(gs) if gs else {}
    team_flags = team_stats_source.get("team_flags", {})

    for uid, st in stats.items():
        st['score_earned'] = float(st['score_earned'])
        st['score_spent'] = float(st['score_spent'])
        st['score_given'] = float(st['score_given'])
        st['score_received'] = float(st['score_received'])

        st['points_hp_lost'] = -1.0 * st['hp_lost']
        st['points_score_earned'] = 1.0 * st['score_earned']

        spent = st['score_spent']
        st['points_score_spent'] = -0.5 * spent

        if not st['is_dead']:
            pts_items = 0.0
            for item_id in st['items']:
                pts_items += ITEM_POINT_MAP.get(item_id, 0.0)
            st['points_items'] = pts_items
        else:
            st['points_items'] = 0.0

        pts_debuff = 0.0
        for deb_id in st['debuffs']:
            pts_debuff += DEBUFF_POINT_MAP.get(deb_id, -1.0)
        st['points_debuffs'] = pts_debuff

        st['points_boss_damage'] = (st['boss_damage'] // 5) * 1.0
        st['points_deaths'] = -5.0 * st['deaths']
        st['points_status'] = 5.0 if not st['is_dead'] else 0.0

        st['points_total'] = (
            st['points_hp_lost'] +
            st['points_score_earned'] +
            st['points_score_spent'] +
            st['points_items'] +
            st['points_debuffs'] +
            st['points_boss_damage'] +
            st['points_deaths'] +
            st['points_status']
        )

    # Дополнительная логика для reckless_sacrifice: -15 только если игрок мёртв в конце игры
    for uid, st in stats.items():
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
        # сейчас флаг нигде не устанавливается, эту ветку можно оставить на будущее или удалить
        team_stats['points_total'] -= 15.0
    if team_flags.get("stone_altar_team_penalty_applied"):
        team_stats['points_total'] -= 5.0
    if team_flags.get("survivors_barracks_team_penalty_if_lose"):
        if not team_stats['any_alive']:
            team_stats['points_total'] -= 15.0
    if team_flags.get("despair_hall_team_big_penalty_if_lose"):
        if not team_stats['any_alive']:
            team_stats['points_total'] -= 15.0
    if team_flags.get("shadow_bazaar_team_big_penalty_owner_die"):
        team_stats['points_total'] -= 15.0

    team_stats['points_total'] += (
        team_stats['points_hp_lost'] +
        team_stats['points_score_earned'] +
        team_stats['points_score_spent'] +
        team_stats['points_items'] +
        team_stats['points_debuffs'] +
        team_stats['points_boss_damage'] +
        team_stats['points_deaths'] +
        team_stats['points_status']
    )

    return render_template(
        'game_results.html',
        room=room,
        player_states=player_states,
        stats=stats,
        team_stats=team_stats
    )


# ==================== ПРОСТЫЕ СТРАНИЦЫ ====================

@app.route('/rules')
def rules():
    return render_template('rules.html')


@app.route('/rating')
def rating():
    users = User.query.order_by(User.games_played.desc()).all()
    return render_template('rating.html', users=users)


# ==================== API: СОСТОЯНИЕ КОМНАТЫ (POLLING) ====================

@app.get('/api/rooms/<int:room_id>/state')
@login_required
def api_room_state(room_id: int):
    room = Room.query.get_or_404(room_id)
    gs = GameState.query.filter_by(room_id=room.id).first()
    if not gs:
        return jsonify({'success': False, 'error': 'no game state'}), 400

    time_left = compute_time_left(gs)
    vd = normalize_vote_data(gs)
    bs = normalize_boss_state(gs)
    rs = _load_round_stats(gs)

    player_states = GamePlayerState.query.filter_by(room_id=room.id).all()
    players_info = {
        ps.user_id: {'hp': ps.hp, 'score': ps.score, 'is_dead': ps.is_dead}
        for ps in player_states
    }

    slots = PlayerSlot.query.filter_by(room_id=room.id).all()
    slots_map = {s.user_id: s.slot_number for s in slots if s.user_id}

    items = GameItem.query.filter_by(room_id=room.id).all()
    player_items = {}
    for it in items:
        player_items.setdefault(it.user_id, []).append({
            'item_id': it.item_id,
            'is_broken': bool(it.is_broken),
            'is_active': bool(it.is_active)
        })

    debuffs = GameDebuff.query.filter_by(room_id=room.id).all()
    player_debuffs = {}
    for d in debuffs:
        player_debuffs.setdefault(d.user_id, []).append(d.debuff_id)

    try:
        shop_stock = json.loads(gs.shop_stock) if gs.shop_stock else None
    except Exception:
        shop_stock = None

    return jsonify({
        'success': True,
        'phase': gs.phase,
        'current_round': gs.current_round,
        'time_left': time_left,
        'is_paused': gs.is_paused,
        'current_answering_user_id': gs.current_answering_user_id,
        'current_question_index': gs.current_question_index,
        'current_location_id': gs.current_location_id,
        'is_shop_location': gs.is_shop_location,
        'round_random_location_id': gs.round_random_location_id,
        'boss_hp': gs.boss_hp,
        'boss_round': gs.boss_round,
        'boss_state': bs,
        'players_info': players_info,
        'player_items': player_items,
        'player_debuffs': player_debuffs,
        'slots_map': slots_map,
        'vote_data': vd,
        'shop_stock': shop_stock,
        'round_stats': rs,
    })


# ==================== API: ФАЗЫ/ВОПРОСЫ/ЛОКАЦИИ ====================

@app.post('/api/rooms/<int:room_id>/start-round')
@login_required
def api_start_round(room_id: int):
    room = Room.query.get_or_404(room_id)
    if room.host_id != current_user.id:
        return jsonify({'success': False, 'error': 'forbidden'}), 403

    gs = GameState.query.filter_by(room_id=room.id).first()
    if not gs:
        gs = GameState(room_id=room.id, used_question_indices='[]')
        db.session.add(gs)

    if gs.phase not in ('wait', 'questions', 'location', 'vote_results'):
        return jsonify({'success': False, 'error': 'bad_phase'}), 400

    gs.phase = 'questions'
    gs.round_started_at = datetime.utcnow()
    gs.round_duration = 60
    gs.is_paused = False
    gs.vote_data = json.dumps({"votes": {}, "finished": False, "victim_id": None,
                               "victim_source": None, "results_confirmed": False}, ensure_ascii=False)
    db.session.commit()

    return jsonify({
        'success': True,
        'phase': gs.phase,
        'current_round': gs.current_round,
        'time_left': gs.round_duration
    })


@app.post('/api/rooms/<int:room_id>/next-round')
@login_required
def api_next_round(room_id: int):
    room = Room.query.get_or_404(room_id)
    if room.host_id != current_user.id:
        return jsonify({'success': False, 'error': 'forbidden'}), 403

    gs = GameState.query.filter_by(room_id=room.id).first()
    if not gs:
        gs = GameState(room_id=room.id, used_question_indices='[]')
        db.session.add(gs)

    if gs.phase not in ('location', 'vote_results'):
        return jsonify({'success': False, 'error': 'bad_phase'}), 400

    if gs.current_round < 7:
        gs.current_round += 1
        gs.phase = 'wait'
        gs.round_started_at = None
        gs.round_duration = 60
        gs.is_paused = False
        gs.round_random_location_id = None
        gs.current_location_id = None
        gs.is_shop_location = False
        gs.vote_data = json.dumps({"votes": {}, "finished": False, "victim_id": None,
                                   "victim_source": None, "results_confirmed": False}, ensure_ascii=False)
        gs.shop_stock = None
    else:
        gs.phase = 'boss'
        gs.round_started_at = None
        gs.round_duration = 60
        gs.is_paused = False
        gs.boss_round = 0
        gs.boss_state = json.dumps({"stage": "intro"}, ensure_ascii=False)
        gs.vote_data = json.dumps({"votes": {}, "finished": False, "victim_id": None,
                                   "victim_source": None, "results_confirmed": False}, ensure_ascii=False)
        gs.shop_stock = None

        player_states = GamePlayerState.query.filter_by(room_id=room.id).all()
        for ps in player_states:
            ps.score = 0.0

        # Снимаем дебаффы, действующие только до боя с боссом
        GameDebuff.query.filter_by(room_id=room.id, debuff_id='extra_damage_wrong_answer').delete()

    db.session.commit()

    return jsonify({
        'success': True,
        'current_round': gs.current_round,
        'phase': gs.phase
    })


@app.post('/api/rooms/<int:room_id>/set-phase')
@login_required
def api_set_phase(room_id: int):
    room = Room.query.get_or_404(room_id)
    if room.host_id != current_user.id:
        return jsonify({'success': False, 'error': 'forbidden'}), 403

    data = request.get_json(silent=True) or {}
    phase = data.get('phase', None)
    cur_uid = data.get('current_answering_user_id')

    gs = GameState.query.filter_by(room_id=room.id).first()
    if not gs:
        gs = GameState(room_id=room.id, used_question_indices='[]')
        db.session.add(gs)

    if phase is None:
        try:
            gs.current_answering_user_id = int(cur_uid) if cur_uid is not None else None
        except Exception:
            gs.current_answering_user_id = None

        db.session.commit()
        return jsonify({
            'success': True,
            'phase': gs.phase,
            'current_answering_user_id': gs.current_answering_user_id,
            'time_left': compute_time_left(gs)
        })

    if phase not in ['wait', 'questions', 'vote', 'vote_results', 'location', 'boss', 'ended']:
        return jsonify({'success': False, 'error': 'bad phase'}), 400

    if phase == 'questions' and gs.phase not in ('wait', 'location', 'vote_results'):
        return jsonify({'success': False, 'error': 'illegal_transition'}), 400

    gs.phase = phase

    try:
        gs.current_answering_user_id = int(cur_uid) if cur_uid is not None else None
    except Exception:
        gs.current_answering_user_id = None

    # Управление таймером:
    # - для обычных вопросов таймер запускается только через /start-round
    # - здесь добавляем только запуск для босса, если он ещё не был запущен
    if phase == 'boss':
        if not gs.round_started_at:
            gs.round_started_at = datetime.utcnow()
        gs.is_paused = False
    elif phase == 'questions':
        # Для вопросов не трогаем round_started_at здесь:
        # он задаётся в /start-round. Просто снимаем паузу, если была.
        gs.is_paused = False
    else:
        # В остальных фазах таймер не идёт
        gs.round_started_at = None
        gs.is_paused = False

    db.session.commit()

    return jsonify({
        'success': True,
        'phase': gs.phase,
        'current_answering_user_id': gs.current_answering_user_id
    })


@app.post('/api/rooms/<int:room_id>/used-questions')
@login_required
def api_save_used_questions(room_id: int):
    room = Room.query.get_or_404(room_id)
    if room.host_id != current_user.id:
        return jsonify({'success': False, 'error': 'forbidden'}), 403

    data = request.get_json(silent=True) or {}
    indices = data.get('used_indices', [])

    gs = GameState.query.filter_by(room_id=room.id).first()
    if not gs:
        gs = GameState(room_id=room.id)
        db.session.add(gs)

    try:
        indices = [int(i) for i in indices]
    except Exception:
        return jsonify({'success': False, 'error': 'bad data'}), 400

    gs.set_used_indices(indices)
    db.session.commit()
    return jsonify({'success': True})


@app.post('/api/rooms/<int:room_id>/current-question')
@login_required
def api_set_current_question(room_id: int):
    room = Room.query.get_or_404(room_id)
    if room.host_id != current_user.id:
        return jsonify({'success': False, 'error': 'forbidden'}), 403

    data = request.get_json(silent=True) or {}
    q_index = data.get('question_index')

    if q_index is None:
        return jsonify({'success': False, 'error': 'bad data'}), 400

    try:
        q_index = int(q_index)
    except Exception:
        return jsonify({'success': False, 'error': 'bad index'}), 400

    gs = GameState.query.filter_by(room_id=room.id).first()
    if not gs:
        gs = GameState(room_id=room.id, used_question_indices='[]')
        db.session.add(gs)

    gs.current_question_index = q_index
    db.session.commit()

    return jsonify({'success': True})


@app.post('/api/rooms/<int:room_id>/current-location')
@login_required
def api_set_current_location(room_id: int):
    room = Room.query.get_or_404(room_id)
    if room.host_id != current_user.id:
        return jsonify({'success': False, 'error': 'forbidden'}), 403

    data = request.get_json(silent=True) or {}
    location_id = data.get('location_id')
    is_shop = bool(data.get('is_shop'))
    rr_id = data.get('round_random_location_id')

    gs = GameState.query.filter_by(room_id=room.id).first()
    if not gs:
        gs = GameState(room_id=room.id, used_question_indices='[]')
        db.session.add(gs)

    if rr_id:
        gs.round_random_location_id = str(rr_id)

    if is_shop:
        gs.current_location_id = None
        gs.is_shop_location = True
    elif location_id:
        gs.current_location_id = str(location_id)
        gs.is_shop_location = False

    db.session.commit()

    return jsonify({
        'success': True,
        'current_location_id': gs.current_location_id,
        'is_shop_location': gs.is_shop_location,
        'round_random_location_id': gs.round_random_location_id
    })


# ==================== API: ОТВЕТЫ/ЛАВКА/ОБМЕН ====================

@app.post('/api/rooms/<int:room_id>/answer')
@login_required
def api_process_answer(room_id: int):
    room = Room.query.get_or_404(room_id)
    if room.host_id != current_user.id:
        return jsonify({'success': False, 'error': 'forbidden'}), 403

    data = request.get_json(silent=True) or {}
    user_id = data.get('user_id')
    is_correct = data.get('is_correct')

    if user_id is None or is_correct is None:
        return jsonify({'success': False, 'error': 'bad data'}), 400

    try:
        user_id = int(user_id)
    except Exception:
        return jsonify({'success': False, 'error': 'bad user_id'}), 400

    ps = GamePlayerState.query.filter_by(room_id=room.id, user_id=user_id).first()
    if not ps:
        return jsonify({'success': False, 'error': 'player not found'}), 404

    if ps.is_dead:
        return jsonify({'success': False, 'error': 'player is dead'}), 400

    gs = GameState.query.filter_by(room_id=room.id).first()
    if not gs:
        return jsonify({'success': False, 'error': 'no game state'}), 400

    debuff_ids = get_user_debuff_ids(room.id, user_id)

    stats = _load_round_stats(gs)
    round_entry = _get_or_create_round_entry(stats, gs.current_round)
    team_flags = stats.get("team_flags", {})
    user_items = get_user_item_ids(room.id, user_id)

    # Подготовим инфу для echo_room/silent_tower/echo_cave по текущему раунду
    echo_room_round = team_flags.get("echo_room_buff_for_round")
    silent_tower_effect_round = team_flags.get("silent_tower_effect_round")
    echo_cave_round = team_flags.get("echo_cave_round")
    echo_cave_remaining = int(team_flags.get("echo_cave_remaining_bonus", 0))

    if is_correct:
        base_score = 1.0

        # Эхо-комната: бафф только в конкретном раунде
        if 'echo_room_buff' in debuff_ids and echo_room_round == gs.current_round:
            base_score = 2.0

        # Башня молчания: 3 очка только в нужном раунде
        if 'silent_tower_buff' in debuff_ids and silent_tower_effect_round == gs.current_round:
            base_score = 3.0

        # echo_cave логика: первые N правильных ответов команды в раунде дают 2,
        # затем следующие дают половину базового.
        if 'echo_cave_buff' in debuff_ids and echo_cave_round == gs.current_round:
            if echo_cave_remaining > 0:
                base_score = 2.0
                team_flags["echo_cave_remaining_bonus"] = echo_cave_remaining - 1
            else:
                # "усталость": в два раза меньше, чем базовый
                base_score = base_score / 2.0

        # half_score_gain: в два раза меньше любых накопленных баффов
        if 'half_score_gain' in debuff_ids and base_score > 0:
            base_score = base_score / 2.0

        # Бафф из Бункера предателей
        if 'traitor_bonus' in debuff_ids:
            base_score = base_score + 1.0

        # Пассивный предмет predator_claw: +0.5 очка за правильный ответ только в фазе boss
        if 'predator_claw' in user_items and gs.phase == 'boss' and base_score > 0:
            base_score += 0.5

        # Дебафф doubt_shackles_active: -1 очко за правильный ответ, но не ниже 0
        if 'doubt_shackles_active' in debuff_ids and base_score > 0:
            base_score = max(0.0, base_score - 1.0)

        if base_score > 0:
            ps.score = float(ps.score or 0.0) + base_score
            log = ScoreLog(
                room_id=room.id,
                user_id=user_id,
                delta=base_score,
                kind='earn_answer',
                meta=json.dumps({'source': 'questions'}, ensure_ascii=False)
            )
            db.session.add(log)

            round_entry['correct_answers'] = int(round_entry.get('correct_answers', 0)) + 1
            se = round_entry.setdefault('score_earned_this_round', {})
            se[str(user_id)] = float(se.get(str(user_id), 0.0)) + base_score

    else:
        base_dmg = 0

        # Дополнительный урон от алхимии (до босса)
        if 'extra_damage_wrong_answer' in debuff_ids:
            base_dmg = 1

        # Башня молчания: в нужном раунде гарантированно 1 урона за неверный
        if 'silent_tower_debuff' in debuff_ids and silent_tower_effect_round == gs.current_round:
            base_dmg = max(base_dmg, 1)

        dmg = apply_damage_modifiers(room.id, user_id, base_dmg, source="wrong_answer")

        if dmg > 0:
            before = ps.hp or 0
            after = before - dmg
            if after <= 0:
                after = 0
                ps.is_dead = True
            ps.hp = after

            hp_log = HpLog(
                room_id=room.id,
                user_id=user_id,
                hp_before=before,
                hp_after=after,
                kind='answer_wrong',
                meta=json.dumps({'source': 'questions'}, ensure_ascii=False)
            )
            db.session.add(hp_log)

            wa = round_entry.setdefault('wrong_answers_per_user', {})
            wa[str(user_id)] = int(wa.get(str(user_id), 0)) + 1

            if ps.is_dead:
                apply_bonded_damage_if_needed(room.id, user_id)
                apply_debt_risk_if_needed(room.id, user_id)
                apply_shadow_contract_team_penalty_if_needed(room.id, user_id)

    stats["team_flags"] = team_flags
    _save_round_stats(gs, stats)
    db.session.commit()

    return jsonify({
        'success': True,
        'user_id': user_id,
        'hp': ps.hp,
        'score': ps.score,
        'is_dead': ps.is_dead
    })


@app.post('/api/rooms/<int:room_id>/shop/buy')
@login_required
def api_shop_buy(room_id: int):
    room = Room.query.get_or_404(room_id)
    if room.host_id != current_user.id:
        return jsonify({'success': False, 'error': 'forbidden'}), 403

    data = request.get_json(silent=True) or {}
    item_id = data.get('item_id')
    user_id = data.get('user_id')
    price = data.get('price')

    if not item_id or user_id is None or price is None:
        return jsonify({'success': False, 'error': 'bad data'}), 400

    try:
        user_id = int(user_id)
        price = float(price)
    except Exception:
        return jsonify({'success': False, 'error': 'bad data types'}), 400

    ps = GamePlayerState.query.filter_by(room_id=room.id, user_id=user_id).first()
    if not ps:
        return jsonify({'success': False, 'error': 'player not found'}), 404

    if ps.is_dead:
        return jsonify({'success': False, 'error': 'player is dead'}), 400

    if (ps.score or 0.0) < price:
        return jsonify({'success': False, 'error': 'not enough score'}), 400

    gs = GameState.query.filter_by(room_id=room.id).first()
    if not gs:
        return jsonify({'success': False, 'error': 'no game state'}), 400

    try:
        stock = json.loads(gs.shop_stock) if gs.shop_stock else []
    except Exception:
        stock = []

    item = None
    for s in stock:
        if s.get('id') == item_id:
            item = s
            break

    if not item:
        return jsonify({'success': False, 'error': 'item not in stock'}), 400

    count = int(item.get('count', 0))
    if count <= 0:
        return jsonify({'success': False, 'error': 'out of stock'}), 400

    ps.score = float(ps.score or 0.0) - price
    item['count'] = count - 1

    # Нельзя иметь один и тот же предмет более одного раза одновременно (если он не сломан)
    existing_active = GameItem.query.filter_by(
        room_id=room.id,
        user_id=user_id,
        item_id=item_id,
        is_broken=False
    ).first()
    if existing_active:
        return jsonify({'success': False, 'error': 'already_have_item'}), 400

    # теперь безопасно списываем очки и уменьшаем запас
    ps.score = float(ps.score or 0.0) - price
    item['count'] = count - 1

    game_item = GameItem(room_id=room.id, user_id=user_id, item_id=item_id)
    db.session.add(game_item)

    score_log = ScoreLog(
        room_id=room.id,
        user_id=user_id,
        delta=-price,
        kind='buy_item',
        meta=json.dumps({'item_id': item_id}, ensure_ascii=False)
    )
    db.session.add(score_log)

    gs.shop_stock = json.dumps(stock, ensure_ascii=False)

    rs = _load_round_stats(gs)
    rs['shop_buys_total'] = int(rs.get('shop_buys_total', 0)) + 1
    _save_round_stats(gs, rs)

    db.session.commit()

    return jsonify({
        'success': True,
        'user_id': user_id,
        'item_id': item_id,
        'score': ps.score,
        'count_left': item['count']
    })

@app.post('/api/rooms/<int:room_id>/items/use')
@login_required
def api_use_item(room_id: int):
    room = Room.query.get_or_404(room_id)
    data = request.get_json(silent=True) or {}

    user_id = data.get('user_id')
    item_id = data.get('item_id')
    extra = data.get('extra') or {}

    if not item_id or user_id is None:
        return jsonify({'success': False, 'error': 'bad data'}), 400

    try:
        user_id = int(user_id)
    except Exception:
        return jsonify({'success': False, 'error': 'bad user_id'}), 400

    is_host = (current_user.id == room.host_id)
    is_player_self = (current_user.id == user_id and current_user.id != room.host_id)

    host_only_items = {'sacrifice_seal', 'purifying_cup', 'black_coin'}
    player_only_items = {
        'timewatch', 'selfless_mask',
        'team_will_amulet', 'doubt_shackles',
        'phoenix_ash', 'harmony_crystal',
        'fatigue_seal', 'crystal_charm',
        'renounce_seal'
    }

    if item_id in host_only_items and not is_host:
        return jsonify({'success': False, 'error': 'only_host_can_use'}), 403
    if item_id in player_only_items and not is_player_self:
        return jsonify({'success': False, 'error': 'only_player_self_can_use'}), 403
    if item_id not in host_only_items and item_id not in player_only_items:
        return jsonify({'success': False, 'error': 'item_not_activatable'}), 400

    gi = GameItem.query.filter_by(
        room_id=room.id,
        user_id=user_id,
        item_id=item_id,
        is_broken=False,
        is_active=True
    ).first()
    if not gi:
        return jsonify({'success': False, 'error': 'item_not_found_or_broken'}), 404

    gs = GameState.query.filter_by(room_id=room.id).first()
    if not gs:
        return jsonify({'success': False, 'error': 'no game state'}), 400

    events = []

    # === Реализация активных предметов ===

    # 5) timewatch — Часы замедления (актив, игрок)
    if item_id == 'timewatch':
        if gs.phase not in ('questions', 'boss'):
            return jsonify({'success': False, 'error': 'wrong_phase'}), 400
        gs.round_duration += 15
        gi.is_broken = True
        gi.is_active = False
        events.append({
            'type': 'item_used',
            'user_id': user_id,
            'item_id': item_id,
            'meta': {'kind': 'time_extend', 'seconds': 15}
        })

    # 6) selfless_mask — Маска самоотверженности (актив, игрок)
    elif item_id == 'selfless_mask':
        target_user_id = extra.get('target_user_id')
        if target_user_id is None:
            return jsonify({'success': False, 'error': 'no_target'}), 400
        try:
            target_user_id = int(target_user_id)
        except Exception:
            return jsonify({'success': False, 'error': 'bad_target_id'}), 400

        ps_owner = GamePlayerState.query.filter_by(room_id=room.id, user_id=user_id).first()
        ps_target = GamePlayerState.query.filter_by(room_id=room.id, user_id=target_user_id).first()
        if not ps_owner or not ps_target:
            return jsonify({'success': False, 'error': 'player_not_found'}), 404
        if ps_owner.is_dead:
            return jsonify({'success': False, 'error': 'owner_dead'}), 400
        if not ps_target.is_dead:
            return jsonify({'success': False, 'error': 'target_not_dead'}), 400

        before_owner_hp = ps_owner.hp or 0
        ps_owner.hp = before_owner_hp - 1
        if ps_owner.hp <= 0:
            ps_owner.hp = 0
            ps_owner.is_dead = True
        hp_log_owner = HpLog(
            room_id=room.id,
            user_id=user_id,
            hp_before=before_owner_hp,
            hp_after=ps_owner.hp,
            kind='item_selfless_mask_owner',
            meta=json.dumps({'item_id': item_id}, ensure_ascii=False)
        )
        db.session.add(hp_log_owner)

        if ps_target.is_dead:
            before_target_hp = ps_target.hp or 0
            ps_target.is_dead = False
            ps_target.hp = 1
            hp_log_target = HpLog(
                room_id=room.id,
                user_id=target_user_id,
                hp_before=before_target_hp,
                hp_after=1,
                kind='item_selfless_mask_target',
                meta=json.dumps({'item_id': item_id, 'source_user_id': user_id}, ensure_ascii=False)
            )
            db.session.add(hp_log_target)

        gi.is_broken = True
        gi.is_active = False
        events.append({
            'type': 'item_used',
            'user_id': user_id,
            'item_id': item_id,
            'meta': {'target_user_id': target_user_id}
        })

    # 10) team_will_amulet — Амулет командной воли (актив, игрок)
    elif item_id == 'team_will_amulet':
        players = GamePlayerState.query.filter_by(room_id=room.id).all()
        alive_players = [p for p in players if not p.is_dead]
        if not alive_players:
            return jsonify({'success': False, 'error': 'no_alive'}), 400

        for ps_target in alive_players:
            before = float(ps_target.score or 0.0)
            after = before + 1.0
            ps_target.score = after
            sl = ScoreLog(
                room_id=room.id,
                user_id=ps_target.user_id,
                delta=1.0,
                kind='item_team_will_amulet',
                meta=json.dumps({'item_id': item_id, 'source_user_id': user_id}, ensure_ascii=False)
            )
            db.session.add(sl)

        gi.is_broken = True
        gi.is_active = False
        events.append({
            'type': 'item_used',
            'user_id': user_id,
            'item_id': item_id,
            'meta': {'affected_count': len(alive_players)}
        })

    # 14) sacrifice_seal — Печать жертвы (актив, только ведущий)
    elif item_id == 'sacrifice_seal':
        target_user_id = extra.get('owner_user_id')  # кто жертвует HP (владелец печати)
        beneficiary_id = extra.get('beneficiary_user_id')  # кто получает очки
        if target_user_id is None or beneficiary_id is None:
            return jsonify({'success': False, 'error': 'two_targets_required'}), 400
        try:
            target_user_id = int(target_user_id)
            beneficiary_id = int(beneficiary_id)
        except Exception:
            return jsonify({'success': False, 'error': 'bad_target_id'}), 400

        ps_owner = GamePlayerState.query.filter_by(room_id=room.id, user_id=target_user_id).first()
        ps_benef = GamePlayerState.query.filter_by(room_id=room.id, user_id=beneficiary_id).first()
        if not ps_owner or not ps_benef:
            return jsonify({'success': False, 'error': 'player_not_found'}), 404
        if ps_owner.is_dead:
            return jsonify({'success': False, 'error': 'owner_dead'}), 400
        if ps_benef.is_dead:
            return jsonify({'success': False, 'error': 'benef_dead'}), 400

        before_owner_hp = ps_owner.hp or 0
        ps_owner.hp = before_owner_hp - 1
        if ps_owner.hp <= 0:
            ps_owner.hp = 0
            ps_owner.is_dead = True
        hp_log_owner = HpLog(
            room_id=room.id,
            user_id=target_user_id,
            hp_before=before_owner_hp,
            hp_after=ps_owner.hp,
            kind='item_sacrifice_seal_owner',
            meta=json.dumps({'item_id': item_id}, ensure_ascii=False)
        )
        db.session.add(hp_log_owner)

        before_score_benef = float(ps_benef.score or 0.0)
        ps_benef.score = before_score_benef + 3.0
        sl_benef = ScoreLog(
            room_id=room.id,
            user_id=beneficiary_id,
            delta=3.0,
            kind='item_sacrifice_seal_benef',
            meta=json.dumps({'item_id': item_id, 'from_user_id': target_user_id}, ensure_ascii=False)
        )
        db.session.add(sl_benef)

        gi.is_broken = True
        gi.is_active = False
        events.append({
            'type': 'item_used',
            'user_id': target_user_id,
            'item_id': item_id,
            'meta': {'beneficiary_user_id': beneficiary_id}
        })

    # 16) purifying_cup — Чаша очищения (актив, ведущий)
    elif item_id == 'purifying_cup':
        target_user_id = extra.get('target_user_id')
        debuff_id = extra.get('debuff_id')  # опционально: конкретный дебафф
        if target_user_id is None:
            return jsonify({'success': False, 'error': 'no_target'}), 400
        try:
            target_user_id = int(target_user_id)
        except Exception:
            return jsonify({'success': False, 'error': 'bad_target_id'}), 400

        ps_owner = GamePlayerState.query.filter_by(room_id=room.id, user_id=user_id).first()
        if not ps_owner:
            return jsonify({'success': False, 'error': 'owner_not_found'}), 404
        if ps_owner.is_dead:
            return jsonify({'success': False, 'error': 'owner_dead'}), 400

        # Снимаем дебафф: либо один указанный, либо любой (первый попавшийся)
        q = GameDebuff.query.filter_by(room_id=room.id, user_id=target_user_id)
        if debuff_id:
            q = q.filter_by(debuff_id=debuff_id)
        deb = q.first()
        removed_id = None
        if deb:
            removed_id = deb.debuff_id
            db.session.delete(deb)

        # Владелец теряет 1 очко
        before_score = float(ps_owner.score or 0.0)
        ps_owner.score = max(0.0, before_score - 1.0)
        sl = ScoreLog(
            room_id=room.id,
            user_id=user_id,
            delta=-1.0,
            kind='item_purifying_cup',
            meta=json.dumps({'item_id': item_id, 'target_user_id': target_user_id, 'removed_debuff_id': removed_id},
                            ensure_ascii=False)
        )
        db.session.add(sl)

        gi.is_broken = True
        gi.is_active = False
        events.append({
            'type': 'item_used',
            'user_id': user_id,
            'item_id': item_id,
            'meta': {'target_user_id': target_user_id, 'removed_debuff_id': removed_id}
        })

    # 20) doubt_shackles — Оковы сомнений (актив, игрок)
    elif item_id == 'doubt_shackles':
        target_user_id = extra.get('target_user_id')
        if target_user_id is None:
            return jsonify({'success': False, 'error': 'no_target'}), 400
        try:
            target_user_id = int(target_user_id)
        except Exception:
            return jsonify({'success': False, 'error': 'bad_target_id'}), 400

        # Реализуем как спец-дебафф, обрабатываемый на сервере при подсчёте очков
        deb = GameDebuff(room_id=room.id, user_id=target_user_id, debuff_id='doubt_shackles_active')
        db.session.add(deb)

        gi.is_broken = True
        gi.is_active = False
        events.append({
            'type': 'item_used',
            'user_id': user_id,
            'item_id': item_id,
            'meta': {'target_user_id': target_user_id}
        })

    # 21) phoenix_ash — Прах феникса (актив, игрок)
    elif item_id == 'phoenix_ash':
        dead_players = GamePlayerState.query.filter_by(room_id=room.id, is_dead=True).all()
        if not dead_players:
            return jsonify({'success': False, 'error': 'no_dead'}), 400

        target = random.choice(dead_players)
        before_hp = target.hp or 0
        target.hp = 1
        target.is_dead = False
        hp_log = HpLog(
            room_id=room.id,
            user_id=target.user_id,
            hp_before=before_hp,
            hp_after=1,
            kind='item_phoenix_ash',
            meta=json.dumps({'item_id': item_id, 'source_user_id': user_id}, ensure_ascii=False)
        )
        db.session.add(hp_log)

        # На владельца кладём спец-дебафф, что следующая его смерть не может быть предметами предотвращена
        deb = GameDebuff(room_id=room.id, user_id=user_id, debuff_id='phoenix_ash_block_resurrect')
        db.session.add(deb)

        gi.is_broken = True
        gi.is_active = False
        events.append({
            'type': 'item_used',
            'user_id': user_id,
            'item_id': item_id,
            'meta': {'revived_user_id': target.user_id}
        })

    # 22) harmony_crystal — Кристалл гармонии (актив, игрок)
    elif item_id == 'harmony_crystal':
        players = GamePlayerState.query.filter_by(room_id=room.id).all()
        alive_players = [p for p in players if not p.is_dead]
        if not alive_players:
            return jsonify({'success': False, 'error': 'no_alive'}), 400

        had_max_hp = any((p.hp or 0) >= 3 for p in alive_players)
        for ps_target in alive_players:
            before_hp = ps_target.hp or 0
            new_hp = min(3, before_hp + 1)
            if new_hp != before_hp:
                ps_target.hp = new_hp
                hp_log = HpLog(
                    room_id=room.id,
                    user_id=ps_target.user_id,
                    hp_before=before_hp,
                    hp_after=new_hp,
                    kind='item_harmony_crystal',
                    meta=json.dumps({'item_id': item_id}, ensure_ascii=False)
                )
                db.session.add(hp_log)

        # Если кто-то уже был с 3 HP — владелец теряет 1 очко
        ps_owner = GamePlayerState.query.filter_by(room_id=room.id, user_id=user_id).first()
        if ps_owner and had_max_hp:
            before_score = float(ps_owner.score or 0.0)
            ps_owner.score = max(0.0, before_score - 1.0)
            sl = ScoreLog(
                room_id=room.id,
                user_id=user_id,
                delta=-1.0,
                kind='item_harmony_crystal_penalty',
                meta=json.dumps({'item_id': item_id}, ensure_ascii=False)
            )
            db.session.add(sl)

        gi.is_broken = True
        gi.is_active = False
        events.append({
            'type': 'item_used',
            'user_id': user_id,
            'item_id': item_id,
            'meta': {'alive_count': len(alive_players), 'had_max_hp': had_max_hp}
        })

    # 28) fatigue_seal — Печать усталости (актив, игрок)
    elif item_id == 'fatigue_seal':
        if gs.phase != 'boss':
            return jsonify({'success': False, 'error': 'wrong_phase'}), 400

        stats = _load_round_stats(gs)
        team_flags = stats.get("team_flags", {})
        # Флаг ограничит урон каждого игрока до 15 в текущем круге
        team_flags["fatigue_seal_active_for_round"] = gs.boss_round or 0
        stats["team_flags"] = team_flags
        _save_round_stats(gs, stats)

        gi.is_broken = True
        gi.is_active = False
        events.append({
            'type': 'item_used',
            'user_id': user_id,
            'item_id': item_id,
            'meta': {'boss_round': gs.boss_round or 0}
        })

    # 35) crystal_charm — Хрустальный оберег (актив, вариант A)
    elif item_id == 'crystal_charm':
        # Активировать оберег: помечаем в meta, что он "заряжен"
        gi.is_active = True
        gi.is_broken = False
        # В дебаффах мы потом будем проверять наличие активированного оберега
        gi_meta = {'armed': True}
        gi.meta = json.dumps(gi_meta, ensure_ascii=False)
        events.append({
            'type': 'item_used',
            'user_id': user_id,
            'item_id': item_id,
            'meta': {'armed': True}
        })

    # 39) renounce_seal — Печать отречения (актив, игрок)
    elif item_id == 'renounce_seal':
        items_all = GameItem.query.filter_by(room_id=room.id, user_id=user_id, is_broken=False).all()
        destroyed = 0
        for it2 in items_all:
            if it2.id == gi.id:
                continue
            it2.is_broken = True
            it2.is_active = False
            destroyed += 1
        # Печать тоже ломается
        gi.is_broken = True
        gi.is_active = False

        gain = min(5, destroyed)
        if gain > 0:
            ps_owner = GamePlayerState.query.filter_by(room_id=room.id, user_id=user_id).first()
            if ps_owner:
                before_score = float(ps_owner.score or 0.0)
                ps_owner.score = before_score + gain
                sl = ScoreLog(
                    room_id=room.id,
                    user_id=user_id,
                    delta=gain,
                    kind='item_renounce_seal',
                    meta=json.dumps({'item_id': item_id, 'destroyed': destroyed}, ensure_ascii=False)
                )
                db.session.add(sl)

        events.append({
            'type': 'item_used',
            'user_id': user_id,
            'item_id': item_id,
            'meta': {'destroyed': destroyed, 'gain': gain}
        })

    else:
        # На всякий случай
        return jsonify({'success': False, 'error': 'unknown_item'}), 400

    db.session.commit()

    ps_list = GamePlayerState.query.filter_by(room_id=room.id).all()
    players_info = {
        ps.user_id: {'hp': ps.hp, 'score': ps.score, 'is_dead': ps.is_dead}
        for ps in ps_list
    }

    items = GameItem.query.filter_by(room_id=room.id).all()
    player_items = {}
    for it in items:
        player_items.setdefault(it.user_id, []).append({
            'item_id': it.item_id,
            'is_broken': bool(it.is_broken),
            'is_active': bool(it.is_active)
        })

    return jsonify({
        'success': True,
        'players_info': players_info,
        'player_items': player_items,
        'events': events
    })

@app.post('/api/rooms/<int:room_id>/shop/exchange')
@login_required
def api_shop_exchange(room_id: int):
    room = Room.query.get_or_404(room_id)
    if room.host_id != current_user.id:
        return jsonify({'success': False, 'error': 'forbidden'}), 403

    data = request.get_json(silent=True) or {}
    from_user_id = data.get('from_user_id')
    to_user_id = data.get('to_user_id')

    if from_user_id is None or to_user_id is None:
        return jsonify({'success': False, 'error': 'bad data'}), 400

    try:
        from_user_id = int(from_user_id)
        to_user_id = int(to_user_id)
    except Exception:
        return jsonify({'success': False, 'error': 'bad data types'}), 400

    if from_user_id == to_user_id:
        return jsonify({'success': False, 'error': 'same users'}), 400

    ps_from = GamePlayerState.query.filter_by(room_id=room.id, user_id=from_user_id).first()
    ps_to = GamePlayerState.query.filter_by(room_id=room.id, user_id=to_user_id).first()

    if not ps_from or not ps_to:
        return jsonify({'success': False, 'error': 'player not found'}), 404

    if ps_from.is_dead or ps_to.is_dead:
        return jsonify({'success': False, 'error': 'player dead'}), 400

    rate_from = 2.0
    rate_to = 1.0

    alive_user_ids = []
    if not ps_from.is_dead:
        alive_user_ids.append(from_user_id)
    if not ps_to.is_dead:
        alive_user_ids.append(to_user_id)

    has_book = False
    if alive_user_ids:
        has_book_item = GameItem.query.filter(
            GameItem.room_id == room.id,
            GameItem.user_id.in_(alive_user_ids),
            GameItem.item_id.in_(['book_of_fates'])
        ).first()
        has_book = bool(has_book_item)

    if has_book:
        rate_from = 1.0
        rate_to = 1.0

    if (ps_from.score or 0.0) < rate_from:
        return jsonify({'success': False, 'error': 'not enough score'}), 400

    ps_from.score = float(ps_from.score or 0.0) - rate_from
    ps_to.score = float(ps_to.score or 0.0) + rate_to

    log_from = ScoreLog(
        room_id=room.id,
        user_id=from_user_id,
        delta=-rate_from,
        kind='exchange_from',
        meta=json.dumps({'to_user_id': to_user_id, 'rate_from': rate_from, 'rate_to': rate_to}, ensure_ascii=False)
    )
    log_to = ScoreLog(
        room_id=room.id,
        user_id=to_user_id,
        delta=rate_to,
        kind='exchange_to',
        meta=json.dumps({'from_user_id': from_user_id, 'rate_from': rate_from, 'rate_to': rate_to}, ensure_ascii=False)
    )
    db.session.add(log_from)
    db.session.add(log_to)

    gs = GameState.query.filter_by(room_id=room.id).first()
    if gs:
        rs = _load_round_stats(gs)
        rs['exchanges_total'] = int(rs.get('exchanges_total', 0)) + 1
        _save_round_stats(gs, rs)

    db.session.commit()

    return jsonify({
        'success': True,
        'from': {'user_id': from_user_id, 'score': ps_from.score},
        'to': {'user_id': to_user_id, 'score': ps_to.score},
        'rate_from': rate_from,
        'rate_to': rate_to,
        'has_book': has_book
    })


@app.post('/api/rooms/<int:room_id>/players/update')
@login_required
def api_update_player_state(room_id: int):
    room = Room.query.get_or_404(room_id)
    if room.host_id != current_user.id:
        return jsonify({'success': False, 'error': 'forbidden'}), 403

    data = request.get_json(silent=True) or {}
    user_id = data.get('user_id')
    if user_id is None:
        return jsonify({'success': False, 'error': 'bad data'}), 400

    try:
        user_id = int(user_id)
    except Exception:
        return jsonify({'success': False, 'error': 'bad user_id'}), 400

    ps = GamePlayerState.query.filter_by(room_id=room.id, user_id=user_id).first()
    if not ps:
        return jsonify({'success': False, 'error': 'player not found'}), 404

    hp = data.get('hp')
    score = data.get('score')
    kill = bool(data.get('kill'))
    revive = bool(data.get('revive'))

    old_hp_for_log = ps.hp

    if hp is not None:
        try:
            hp = int(hp)
            ps.hp = max(0, hp)
        except Exception:
            return jsonify({'success': False, 'error': 'bad hp'}), 400

    if score is not None:
        try:
            score = float(score)
            ps.score = max(0.0, score)
        except Exception:
            return jsonify({'success': False, 'error': 'bad score'}), 400

    if kill:
        ps.hp = 0
        ps.is_dead = True
        hp_log = HpLog(
            room_id=room.id,
            user_id=user_id,
            hp_before=old_hp_for_log,
            hp_after=0,
            kind='manual_kill',
            meta=None
        )
        db.session.add(hp_log)
        apply_bonded_damage_if_needed(room.id, user_id)
        apply_debt_risk_if_needed(room.id, user_id)
        apply_shadow_contract_team_penalty_if_needed(room.id, user_id)
    elif revive:
        if ps.is_dead or ps.hp <= 0:
            ps.hp = 1
            ps.is_dead = False
            hp_log = HpLog(
                room_id=room.id,
                user_id=user_id,
                hp_before=old_hp_for_log,
                hp_after=ps.hp,
                kind='manual_revive',
                meta=None
            )
            db.session.add(hp_log)

    db.session.commit()

    return jsonify({
        'success': True,
        'user_id': user_id,
        'hp': ps.hp,
        'score': ps.score,
        'is_dead': ps.is_dead
    })


# ======== ГОЛОСОВАНИЕ ========

@app.get('/api/rooms/<int:room_id>/vote/map')
@login_required
def api_vote_map(room_id: int):
    room = Room.query.get_or_404(room_id)
    gs = GameState.query.filter_by(room_id=room.id).first()
    if not gs:
        return jsonify({'success': False, 'error': 'no game state'}), 400

    vd = normalize_vote_data(gs)
    return jsonify({
        'success': True,
        'votes': vd['votes'],
        'finished': vd['finished']
    })


@app.get('/api/rooms/<int:room_id>/vote/state')
@login_required
def api_vote_state(room_id: int):
    room = Room.query.get_or_404(room_id)
    gs = GameState.query.filter_by(room_id=room.id).first()
    if not gs:
        return jsonify({'success': False, 'error': 'no game state'}), 400

    vd = normalize_vote_data(gs)
    return jsonify({
        'success': True,
        'phase': gs.phase,
        'votes': vd['votes'],
        'victim_id': vd['victim_id'],
        'victim_source': vd.get('victim_source')
    })


@app.post('/api/rooms/<int:room_id>/vote')
@login_required
def api_vote(room_id: int):
    room = Room.query.get_or_404(room_id)
    gs = GameState.query.filter_by(room_id=room.id).first()
    if not gs:
        return jsonify({'success': False, 'error': 'no game state'}), 400

    if gs.phase != 'vote':
        return jsonify({'success': False, 'error': 'bad_phase'}), 400

    data = request.get_json(silent=True) or {}
    target_user_id = data.get('target_user_id')
    if target_user_id is None:
        return jsonify({'success': False, 'error': 'no target'}), 400

    try:
        target_user_id = int(target_user_id)
    except Exception:
        return jsonify({'success': False, 'error': 'bad target'}), 400

    voter_id = current_user.id

    vd = normalize_vote_data(gs)
    votes = vd['votes']

    if vd['finished']:
        return jsonify({'success': False, 'error': 'vote finished'}), 400

    if str(voter_id) in votes:
        return jsonify({'success': False, 'error': 'already voted'}), 400

    host_has_paranoia = bool(GameDebuff.query.filter_by(
        room_id=room.id,
        user_id=room.host_id,
        debuff_id='paranoia_allow_self_vote'
    ).first())

    if voter_id == target_user_id and not host_has_paranoia:
        return jsonify({'success': False, 'error': 'self_vote_not_allowed'}), 400

    target_state = GamePlayerState.query.filter_by(room_id=room.id, user_id=target_user_id).first()
    if not target_state or target_state.is_dead:
        return jsonify({'success': False, 'error': 'target_not_alive'}), 400

    votes[str(voter_id)] = str(target_user_id)
    vd['votes'] = votes
    gs.vote_data = json.dumps(vd, ensure_ascii=False)
    db.session.commit()

    if host_has_paranoia and voter_id == target_user_id:
        deb = GameDebuff(room_id=room.id, user_id=voter_id, debuff_id='self_vote_mark')
        db.session.add(deb)
        db.session.commit()

    return jsonify({'success': True, 'auto_finished': False})


# ========= ЛОКАЦИИ =========

@app.post('/api/rooms/<int:room_id>/location/apply')
@login_required
def api_location_apply(room_id: int):
    room = Room.query.get_or_404(room_id)
    if room.host_id != current_user.id:
        return jsonify({'success': False, 'error': 'forbidden'}), 403

    data = request.get_json(silent=True) or {}
    location_id = data.get('location_id')
    target_user_id = data.get('target_user_id')
    extra_target_user_id = data.get('extra_target_user_id')

    if not location_id:
        return jsonify({'success': False, 'error': 'no_location_id'}), 400

    locations_path = BASE_DIR / 'locations.json'
    if not locations_path.exists():
        return jsonify({'success': False, 'error': 'locations_file_not_found'}), 500

    with open(locations_path, 'r', encoding='utf-8') as f:
        locations = json.load(f)

    loc = next((l for l in locations if l.get('id') == location_id), None)
    if not loc:
        return jsonify({'success': False, 'error': 'location_not_found'}), 404

    players = GamePlayerState.query.filter_by(room_id=room.id).all()
    players_map = {p.user_id: p for p in players}
    alive_players = [p for p in players if not p.is_dead]
    dead_players = [p for p in players if p.is_dead]

    def give_item(uid: int, item_id: str):
        gi = GameItem(room_id=room.id, user_id=uid, item_id=item_id)
        db.session.add(gi)

    def add_effect(uid: int, eff_id: str):
        gd = GameDebuff(room_id=room.id, user_id=uid, debuff_id=eff_id)
        db.session.add(gd)

    def change_hp(uid: int, delta: int, kind: str, meta: dict | None = None):
        ps_local = players_map.get(uid)
        if not ps_local:
            return
        before = ps_local.hp or 0
        after = before + delta
        if after <= 0:
            after = 0
            ps_local.is_dead = True
        if after > 3:
            after = 3
        ps_local.hp = after
        hp_log_local = HpLog(
            room_id=room.id,
            user_id=uid,
            hp_before=before,
            hp_after=after,
            kind=kind,
            meta=json.dumps(meta, ensure_ascii=False) if meta else None
        )
        db.session.add(hp_log_local)
        if ps_local.is_dead:
            apply_bonded_damage_if_needed(room.id, uid)
            apply_debt_risk_if_needed(room.id, uid)
            apply_shadow_contract_team_penalty_if_needed(room.id, uid)

    def change_score(uid: int, delta: float, kind: str, meta: dict | None = None):
        ps_local = players_map.get(uid)
        if not ps_local:
            return
        before = float(ps_local.score or 0.0)
        after = max(0.0, before + float(delta))
        ps_local.score = after
        sl = ScoreLog(
            room_id=room.id,
            user_id=uid,
            delta=float(delta),
            kind=kind,
            meta=json.dumps(meta, ensure_ascii=False) if meta else None
        )
        db.session.add(sl)

    score_logs = ScoreLog.query.filter_by(room_id=room.id).all()
    gs = GameState.query.filter_by(room_id=room.id).first()
    vote_data = normalize_vote_data(gs)
    rs = _load_round_stats(gs)
    current_round_entry = _get_or_create_round_entry(rs, gs.current_round)
    team_flags = rs.setdefault("team_flags", {})

    # 1) Священный источник
    if location_id == 'holy_spring':
        total_players = len(players)
        alive_count = len(alive_players)
        # Явная проверка условия: в живых не менее половины команды
        if total_players == 0 or alive_count < (total_players + 1) // 2:
            return jsonify({'success': False, 'error': 'conditions_not_met'}), 400

        if len(alive_players) >= 2:
            random.shuffle(alive_players)
            for p in alive_players[:2]:
                add_effect(p.user_id, 'double_damage_wrong')

        if dead_players:
            victim = random.choice(dead_players)
            before = victim.hp or 0
            victim.is_dead = False
            victim.hp = 1
            hp_log = HpLog(
                room_id=room.id,
                user_id=victim.user_id,
                hp_before=before,
                hp_after=1,
                kind='location',
                meta=json.dumps({'location_id': 'holy_spring'}, ensure_ascii=False)
            )
            db.session.add(hp_log)

    # 2) Древняя библиотека
    elif location_id == 'ancient_library':
        total_team_score = sum(float(p.score or 0.0) for p in players)
        if total_team_score < 15:
            return jsonify({'success': False, 'error': 'conditions_not_met'}), 400

        if target_user_id is None:
            return jsonify({'success': False, 'error': 'target_required'}), 400
        try:
            target_user_id = int(target_user_id)
        except Exception:
            return jsonify({'success': False, 'error': 'bad_target_id'}), 400
        ps = players_map.get(target_user_id)
        if not ps or ps.is_dead:
            return jsonify({'success': False, 'error': 'bad_target_player'}), 400

        give_item(ps.user_id, 'book_of_fates')
        add_effect(ps.user_id, 'half_score_gain')

    # 3) Каменный алтарь
    elif location_id == 'stone_altar':
        alive_count = len(alive_players)
        if alive_count < 3:
            return jsonify({'success': False, 'error': 'conditions_not_met'}), 400

        if target_user_id is None:
            return jsonify({'success': False, 'error': 'target_required'}), 400
        try:
            target_user_id = int(target_user_id)
        except Exception:
            return jsonify({'success': False, 'error': 'bad_target_id'}), 400
        ps = players_map.get(target_user_id)
        if not ps:
            return jsonify({'success': False, 'error': 'bad_target_player'}), 400

        # Восстанавливаем или воскрешаем до максимального HP (3)
        before = ps.hp or 0
        ps.hp = 3
        ps.is_dead = False
        hp_log = HpLog(
            room_id=room.id,
            user_id=ps.user_id,
            hp_before=before,
            hp_after=3,
            kind='location',
            meta=json.dumps({'location_id': 'stone_altar'}, ensure_ascii=False)
        )
        db.session.add(hp_log)

        # Штрафной билет — личный -5 пунктов в конце игры
        give_item(ps.user_id, 'penalty_ticket')

    # 4) Лаборатория алхимии
    elif location_id == 'alchemy_lab':
        alive_count = len(alive_players)
        if alive_count < 4:
            return jsonify({'success': False, 'error': 'conditions_not_met'}), 400

        if target_user_id is None:
            return jsonify({'success': False, 'error': 'target_required'}), 400
        try:
            target_user_id = int(target_user_id)
        except Exception:
            return jsonify({'success': False, 'error': 'bad_target_id'}), 400
        ps = players_map.get(target_user_id)
        if not ps:
            return jsonify({'success': False, 'error': 'bad_target_player'}), 400

        before = ps.hp or 0
        ps.hp = 3
        ps.is_dead = False
        hp_log = HpLog(
            room_id=room.id,
            user_id=ps.user_id,
            hp_before=before,
            hp_after=3,
            kind='location',
            meta=json.dumps({'location_id': 'alchemy_lab'}, ensure_ascii=False)
        )
        db.session.add(hp_log)
        add_effect(ps.user_id, 'extra_damage_wrong_answer')

    # 5) Комната испытаний
    elif location_id == 'trial_chamber':
        alive_count = len(alive_players)
        if alive_count < 3:
            return jsonify({'success': False, 'error': 'conditions_not_met'}), 400

        if target_user_id is None:
            return jsonify({'success': False, 'error': 'target_required'}), 400
        try:
            target_user_id = int(target_user_id)
        except Exception:
            return jsonify({'success': False, 'error': 'bad_target_id'}), 400
        ps = players_map.get(target_user_id)
        if not ps or ps.is_dead:
            return jsonify({'success': False, 'error': 'bad_target_player'}), 400

        change_hp(ps.user_id, -1, 'location', {'location_id': 'trial_chamber'})
        change_score(ps.user_id, +7.0, 'location_effect', {'location_id': 'trial_chamber'})
        add_effect(ps.user_id, 'reckless_sacrifice')

        team_flags["trial_chamber_player_id"] = ps.user_id
        team_flags["trial_chamber_team_penalty_applied"] = False

    # 6) Бункер предателей
    elif location_id == 'traitor_bunker':
        if not _is_at_least_one_vote_done(rs):
            return jsonify({'success': False, 'error': 'conditions_not_met'}), 400

        victim_id = vote_data.get('victim_id')
        victim_source = vote_data.get('victim_source')

        # Эффект только если жертва выбрана большинством
        if victim_id is None or victim_source != 'majority':
            return jsonify({'success': False, 'error': 'conditions_not_met'}), 400

        votes = vote_data.get('votes', {})
        for voter_str, target in votes.items():
            try:
                voter_id = int(voter_str)
                target_id = int(target)
            except Exception:
                continue
            if target_id == victim_id:
                # Бафф повышенной награды
                add_effect(voter_id, 'traitor_bonus')
                # Дебафф +1 урон от босса
                add_effect(voter_id, 'traitor_mark')

    # 7) Казарма выживших
    elif location_id == 'survivors_barracks':
        if len(dead_players) > 1:
            return jsonify({'success': False, 'error': 'conditions_not_met'}), 400

        for ps in alive_players:
            change_hp(ps.user_id, +1, 'location', {'location_id': 'survivors_barracks'})

        team_flags["survivors_barracks_team_penalty_if_lose"] = True

    # 8) Комната Эхо
    elif location_id == 'echo_room':
        prev_round = gs.current_round - 1
        cond_ok = False
        if prev_round >= 1:
            prev_entry = rs.get("rounds", {}).get(str(prev_round), {})
            wa = prev_entry.get("wrong_answers_per_user", {}) or {}
            # суммарно ≥7 неверных ответов по команде
            sum_wrong = 0
            for v in wa.values():
                try:
                    sum_wrong += int(v)
                except Exception:
                    continue
            if sum_wrong >= 7:
                cond_ok = True
        if not cond_ok:
            return jsonify({'success': False, 'error': 'conditions_not_met'}), 400

        # Бафф на следующий раунд
        next_round = gs.current_round + 1
        team_flags["echo_room_buff_for_round"] = next_round
        for ps in alive_players:
            add_effect(ps.user_id, 'echo_room_buff')

    # 9) Трон лидера
    elif location_id == 'leader_throne':
        arr = [
            (p.user_id, float(p.score or 0.0))
            for p in alive_players
        ]
        arr.sort(key=lambda x: x[1], reverse=True)
        cond_ok = False
        if len(arr) >= 2:
            if arr[0][1] - arr[1][1] >= 5:
                cond_ok = True
        elif len(arr) == 1 and arr[0][1] >= 5:
            cond_ok = True
        if not cond_ok:
            return jsonify({'success': False, 'error': 'conditions_not_met'}), 400

        alive_sorted = sorted(alive_players, key=lambda p: float(p.score or 0.0), reverse=True)
        if alive_sorted:
            leader = alive_sorted[0]
            give_item(leader.user_id, 'leader_crown')
            add_effect(leader.user_id, 'leader_protected')

    # 10) Комната забытого долга
    elif location_id == 'forgotten_debt':
        if not _is_at_least_one_exchange(rs):
            return jsonify({'success': False, 'error': 'conditions_not_met'}), 400

        receive_counts = {}
        givers_by_receiver = {}
        for log in score_logs:
            if log.kind == 'exchange_to':
                receive_counts[log.user_id] = receive_counts.get(log.user_id, 0) + 1
                try:
                    meta = json.loads(log.meta) if log.meta else {}
                except Exception:
                    meta = {}
                from_uid = meta.get('from_user_id')
                if from_uid is not None:
                    givers_by_receiver.setdefault(log.user_id, set()).add(from_uid)

        if receive_counts:
            debtor_id = max(receive_counts, key=lambda uid: receive_counts[uid])
            if debtor_id in players_map:
                change_score(debtor_id, +3.0, 'location_effect', {'location_id': 'forgotten_debt'})
                for giver_id in givers_by_receiver.get(debtor_id, []):
                    add_effect(giver_id, 'debt_risk')

                team_flags = rs.setdefault("team_flags", {})
                team_flags["forgotten_debt_debtor_id"] = debtor_id

    # 11) Расколотый обелиск
    elif location_id == 'shattered_obelisk':
        total_team_score = sum(float(p.score or 0.0) for p in players)
        if total_team_score <= 10:
            return jsonify({'success': False, 'error': 'conditions_not_met'}), 400

        if target_user_id is None:
            return jsonify({'success': False, 'error': 'target_required'}), 400
        try:
            target_user_id = int(target_user_id)
        except Exception:
            return jsonify({'success': False, 'error': 'bad_target_id'}), 400
        ps_target = players_map.get(target_user_id)
        if not ps_target or ps_target.is_dead:
            return jsonify({'success': False, 'error': 'bad_target_player'}), 400

        change_score(ps_target.user_id, +8.0, 'location_effect', {'location_id': 'shattered_obelisk'})
        for ps in alive_players:
            if ps.user_id == ps_target.user_id:
                continue
            if float(ps.score or 0.0) > 0.0:
                change_score(ps.user_id, -1.0, 'location_effect', {'location_id': 'shattered_obelisk'})

    # 12) Башня молчания
    elif location_id == 'silent_tower':
        prev_round = gs.current_round - 1
        cond_ok = False
        if prev_round >= 1:
            prev_entry = rs.get("rounds", {}).get(str(prev_round), {})
            se = prev_entry.get("score_earned_this_round", {}) or {}
            if sum(float(v) for v in se.values()) == 0.0:
                cond_ok = True
        if not cond_ok:
            return jsonify({'success': False, 'error': 'conditions_not_met'}), 400

        # Эффект только на следующий раунд
        next_round = gs.current_round + 1
        team_flags["silent_tower_effect_round"] = next_round

        for ps in alive_players:
            add_effect(ps.user_id, 'silent_tower_buff')
            add_effect(ps.user_id, 'silent_tower_debuff')

    # 13) Лагерь разбойников
    elif location_id == 'bandit_camp':
        alive_count = len(alive_players)
        rich = [p for p in alive_players if float(p.score or 0.0) >= 3.0]
        if alive_count < 3 or len(rich) < 3:
            return jsonify({'success': False, 'error': 'conditions_not_met'}), 400

        # Выбираем "богатого" донора
        giver = random.choice(rich)

        # "Бедные" — те, у кого <3 очков (или, если таковых нет, просто не-дающие)
        poor = [p for p in alive_players if float(p.score or 0.0) < 3.0 and p.user_id != giver.user_id]
        if not poor:
            poor = [p for p in alive_players if p.user_id != giver.user_id]

        if not poor:
            return jsonify({'success': False, 'error': 'conditions_not_met'}), 400

        taker = random.choice(poor)
        amount = min(3.0, float(giver.score or 0.0))
        if amount > 0:
            change_score(giver.user_id, -amount, 'location_effect',
                         {'location_id': 'bandit_camp', 'role': 'giver'})
            change_score(taker.user_id, +amount, 'location_effect',
                         {'location_id': 'bandit_camp', 'role': 'taker'})
            # Награда за то, что потерял больше всего очков
            give_item(giver.user_id, 'bandit_bonus')

    # 14) Обитель паранойи
    elif location_id == 'paranoia_den':
        if not _is_at_least_two_votes_done(rs):
            return jsonify({'success': False, 'error': 'conditions_not_met'}), 400
        add_effect(room.host_id, 'paranoia_allow_self_vote')

    # 15) Хранилище тайн
    elif location_id == 'secrets_vault':
        votes = vote_data.get('votes', {})
        targets = set()
        for _, t in votes.items():
            try:
                tid = int(t)
            except Exception:
                continue
            targets.add(tid)

        candidates = [p for p in alive_players if p.user_id not in targets]
        if not candidates:
            return jsonify({'success': False, 'error': 'conditions_not_met'}), 400

        chosen = random.choice(candidates)
        give_item(chosen.user_id, 'secret_charm')

    # 16) Пещера отголосков
    elif location_id == 'echo_cave':
        prev_round = gs.current_round - 1
        cond_ok = False
        if prev_round >= 1:
            prev_entry = rs.get("rounds", {}).get(str(prev_round), {})
            if int(prev_entry.get("correct_answers", 0)) >= 6:
                cond_ok = True
        if not cond_ok:
            return jsonify({'success': False, 'error': 'conditions_not_met'}), 400

        # Бафф действует в следующем раунде и имеет 3 "усиленных" ответа
        next_round = gs.current_round + 1
        team_flags["echo_cave_round"] = next_round
        team_flags["echo_cave_remaining_bonus"] = 3

        for ps in alive_players:
            add_effect(ps.user_id, 'echo_cave_buff')

    # 17) Зал отчаяния
    elif location_id == 'despair_hall':
        total_team_score = sum(float(p.score or 0.0) for p in players)
        initial_players = len(players)
        alive_count = len(alive_players)
        if initial_players == 0:
            return jsonify({'success': False, 'error': 'conditions_not_met'}), 400
        if not (total_team_score < 15 and alive_count <= initial_players / 2):
            return jsonify({'success': False, 'error': 'conditions_not_met'}), 400

        for ps in alive_players:
            if float(ps.score or 0.0) > 0.0:
                change_score(ps.user_id, -float(ps.score or 0.0), 'location_effect',
                             {'location_id': 'despair_hall', 'reset': True})
            give_item(ps.user_id, 'despair_mark')

        team_flags = rs.setdefault("team_flags", {})
        team_flags["despair_hall_team_big_penalty_if_lose"] = True

    # 18) Круг посвящения
    elif location_id == 'initiation_circle':
        # Условие: есть хотя бы один живой, который ни разу не умирал и имеет ≥5 очков
        cond_ok = False
        for p in alive_players:
            if float(p.score or 0.0) >= 5.0:
                # проверим, что не умирал
                has_death_log = HpLog.query.filter(
                    HpLog.room_id == room.id,
                    HpLog.user_id == p.user_id,
                    HpLog.hp_before > 0,
                    HpLog.hp_after <= 0
                ).first()
                if not has_death_log:
                    cond_ok = True
                    break
        if not cond_ok:
            return jsonify({'success': False, 'error': 'conditions_not_met'}), 400

        if target_user_id is None or extra_target_user_id is None:
            return jsonify({'success': False, 'error': 'two_targets_required'}), 400
        try:
            target_user_id = int(target_user_id)
            extra_target_user_id = int(extra_target_user_id)
        except Exception:
            return jsonify({'success': False, 'error': 'bad_target_id'}), 400

        donor = players_map.get(target_user_id)
        revived = players_map.get(extra_target_user_id)
        if not donor or donor.is_dead or not revived or not revived.is_dead:
            return jsonify({'success': False, 'error': 'bad_players'}), 400

        # Дополнительная проверка: у донора ≥5 очков и он не умирал ранее
        if float(donor.score or 0.0) < 5.0:
            return jsonify({'success': False, 'error': 'conditions_not_met'}), 400
        has_death_log = HpLog.query.filter(
            HpLog.room_id == room.id,
            HpLog.user_id == donor.user_id,
            HpLog.hp_before > 0,
            HpLog.hp_after <= 0
        ).first()
        if has_death_log:
            return jsonify({'success': False, 'error': 'conditions_not_met'}), 400

        amount = min(4.0, float(donor.score or 0.0))
        if amount > 0:
            change_score(donor.user_id, -amount, 'location_effect',
                         {'location_id': 'initiation_circle', 'role': 'donor'})

        before = revived.hp or 0
        revived.is_dead = False
        revived.hp = 1
        hp_log = HpLog(
            room_id=room.id,
            user_id=revived.user_id,
            hp_before=before,
            hp_after=1,
            kind='location',
            meta=json.dumps({'location_id': 'initiation_circle'}, ensure_ascii=False)
        )
        db.session.add(hp_log)

        add_effect(donor.user_id, 'bonded')
        add_effect(revived.user_id, 'bonded')

    # 19) Теневой базар
    elif location_id == 'shadow_bazaar':
        if not _is_at_least_two_shop_buys(rs):
            return jsonify({'success': False, 'error': 'conditions_not_met'}), 400

        if target_user_id is None or extra_target_user_id is None:
            return jsonify({'success': False, 'error': 'two_targets_required'}), 400
        try:
            target_user_id = int(target_user_id)
            extra_target_user_id = int(extra_target_user_id)
        except Exception:
            return jsonify({'success': False, 'error': 'bad_target_id'}), 400

        donor = players_map.get(target_user_id)
        owner = players_map.get(extra_target_user_id)
        if not donor or donor.is_dead or not owner or owner.is_dead:
            return jsonify({'success': False, 'error': 'bad_players'}), 400

        amount = min(5.0, float(donor.score or 0.0))
        if amount > 0:
            change_score(donor.user_id, -amount, 'location_effect',
                         {'location_id': 'shadow_bazaar', 'role': 'donor'})
        give_item(owner.user_id, 'shadow_contract')

        team_flags = rs.setdefault("team_flags", {})
        team_flags["shadow_bazaar_team_big_penalty_owner_die"] = False
        rs["shadow_contract_owner_id"] = owner.user_id

    # 20) Лавка
    elif location_id == 'shop':
        pass

    rs["team_flags"] = team_flags
    _save_round_stats(gs, rs)
    db.session.commit()

    items = GameItem.query.filter_by(room_id=room.id).all()
    debuffs = GameDebuff.query.filter_by(room_id=room.id).all()
    player_items = {}
    player_debuffs = {}
    for it in items:
        player_items.setdefault(it.user_id, []).append(it.item_id)
    for d in debuffs:
        player_debuffs.setdefault(d.user_id, []).append(d.debuff_id)

    return jsonify({
        'success': True,
        'player_items': player_items,
        'player_debuffs': player_debuffs
    })


# ======== ПАУЗА ТАЙМЕРА ========

@app.post('/api/rooms/<int:room_id>/toggle-pause')
@login_required
def api_toggle_pause(room_id: int):
    room = Room.query.get_or_404(room_id)

    if room.host_id != current_user.id:
        return jsonify({'success': False, 'error': 'forbidden'}), 403

    gs = GameState.query.filter_by(room_id=room.id).first()
    if not gs:
        return jsonify({'success': False, 'error': 'no game state'}), 400

    if gs.phase not in ('questions', 'boss'):
        return jsonify({'success': False, 'error': 'pause_not_allowed'}), 400

    if not gs.is_paused:
        remaining = compute_time_left(gs)
        gs.is_paused = True
        gs.round_duration = remaining
        gs.round_started_at = None
    else:
        gs.is_paused = False
        gs.round_started_at = datetime.utcnow()

    db.session.commit()

    return jsonify({
        'success': True,
        'is_paused': gs.is_paused,
        'phase': gs.phase,
        'time_left': gs.round_duration if gs.is_paused else compute_time_left(gs)
    })


# ======== БОСС: СОСТОЯНИЕ И РАУНДЫ ========

@app.post('/api/rooms/<int:room_id>/boss/state')
@login_required
def api_update_boss_state(room_id: int):
    room = Room.query.get_or_404(room_id)
    if room.host_id != current_user.id:
        return jsonify({'success': False, 'error': 'forbidden'}), 403

    gs = GameState.query.filter_by(room_id=room.id).first()
    if not gs:
        return jsonify({'success': False, 'error': 'no game state'}), 400

    data = request.get_json(silent=True) or {}
    stage = data.get('stage')
    if not isinstance(stage, str):
        return jsonify({'success': False, 'error': 'bad_stage'}), 400

    boss_hp = data.get('boss_hp')
    boss_round = data.get('boss_round')

    if boss_hp is not None:
        try:
            gs.boss_hp = int(boss_hp)
        except Exception:
            pass

    if boss_round is not None:
        try:
            gs.boss_round = int(boss_round)
        except Exception:
            pass

    boss_state = normalize_boss_state(gs)
    boss_state['stage'] = stage

    for key in ('last_round_damage', 'damage_by_player', 'attack_results', 'vote_victim_id'):
        if key in data:
            boss_state[key] = data[key]

    gs.boss_state = json.dumps(boss_state, ensure_ascii=False)
    db.session.commit()

    return jsonify({
        'success': True,
        'stage': boss_state['stage'],
        'boss_hp': gs.boss_hp,
        'boss_round': gs.boss_round,
        'boss_state': boss_state
    })


@app.post('/api/rooms/<int:room_id>/round-end')
@login_required
def api_round_end(room_id: int):
    room = Room.query.get_or_404(room_id)
    if room.host_id != current_user.id:
        return jsonify({'success': False, 'error': 'forbidden'}), 403

    gs = GameState.query.filter_by(room_id=room.id).first()
    if not gs:
        return jsonify({'success': False, 'error': 'no game state'}), 400

    if gs.phase != 'questions':
        return jsonify({'success': False, 'error': 'bad_phase'}), 400

    if compute_time_left(gs) > 0 and not gs.is_paused:
        return jsonify({'success': False, 'error': 'too_early'}), 400

    rs = _load_round_stats(gs)
    entry = _get_or_create_round_entry(rs, gs.current_round)
    players = GamePlayerState.query.filter_by(room_id=room.id).all()
    entry['alive_count_end'] = len([p for p in players if not p.is_dead])
    entry['dead_count_end'] = len([p for p in players if p.is_dead])
    entry['total_team_score_end'] = sum(float(p.score or 0.0) for p in players)
    _save_round_stats(gs, rs)

    # Снимаем временные эффекты оков сомнений в конце раунда
    GameDebuff.query.filter_by(room_id=room.id, debuff_id='doubt_shackles_active').delete()

    if gs.current_round < 7:
        r = random.random()
        if r < 1 / 3:
            gs.phase = 'vote'
        else:
            gs.phase = 'location'
    else:
        gs.phase = 'location'
        gs.current_location_id = None
        gs.is_shop_location = False

    gs.round_started_at = None
    gs.is_paused = False
    db.session.commit()

    return jsonify({
        'success': True,
        'phase': gs.phase
    })


@app.post('/api/rooms/<int:room_id>/boss/round-end')
@login_required
def api_boss_round_end(room_id: int):
    room = Room.query.get_or_404(room_id)
    if room.host_id != current_user.id:
        return jsonify({'success': False, 'error': 'forbidden'}), 403

    gs = GameState.query.filter_by(room_id=room.id).first()
    if not gs:
        return jsonify({'success': False, 'error': 'no game state'}), 400

    if gs.phase != 'boss':
        return jsonify({'success': False, 'error': 'bad_phase'}), 400

    bs = normalize_boss_state(gs)
    if bs.get('stage') != 'players_questions':
        return jsonify({'success': False, 'error': 'bad_stage'}), 400

    if compute_time_left(gs) > 0 and not gs.is_paused:
        return jsonify({'success': False, 'error': 'too_early'}), 400

    player_states = GamePlayerState.query.filter_by(room_id=room.id).all()
    players_info = {ps.user_id: ps for ps in player_states}

    slots = PlayerSlot.query.filter_by(room_id=room.id).all()
    slots_map = {s.user_id: s.slot_number for s in slots if s.user_id}

    damage_by_player = []
    total_score = 0.0

    for uid, ps in players_info.items():
        if ps.is_dead:
            continue
        score = float(ps.score or 0.0)
        dmg = int(score * 5)
        total_score += score
        damage_by_player.append({
            'user_id': uid,
            'slot': slots_map.get(uid),
            'score': score,
            'damage': dmg
        })

        if score > 0:
            dmg_log = BossDamageLog(
                room_id=room.id,
                user_id=uid,
                boss_round=gs.boss_round or 0,
                damage=dmg,
                score_used=score
            )
            db.session.add(dmg_log)

    # Пассивный предмет tactician_mark: +3 урона за круг, если владелец набрал >=1 очко
    extra_damage_from_tacticians = 0
    for entry in damage_by_player:
        uid = entry['user_id']
        score = entry['score']
        if score >= 1.0:
            if 'tactician_mark' in get_user_item_ids(room.id, uid):
                extra_damage_from_tacticians += 3

    total_damage = int(total_score * 5) + extra_damage_from_tacticians
    gs.boss_hp = max(0, gs.boss_hp - total_damage)

    bs['stage'] = 'players_results'
    bs['last_round_damage'] = total_damage
    bs['damage_by_player'] = damage_by_player

    for ps in player_states:
        ps.score = 0.0

    gs.round_started_at = None
    gs.is_paused = False

    gs.boss_state = json.dumps(bs, ensure_ascii=False)
    db.session.commit()

    return jsonify({
        'success': True,
        'boss_hp': gs.boss_hp,
        'boss_round': gs.boss_round,
        'boss_state': bs
    })


@app.post('/api/rooms/<int:room_id>/boss/attack')
@login_required
def api_boss_attack(room_id: int):
    room = Room.query.get_or_404(room_id)
    if room.host_id != current_user.id:
        return jsonify({'success': False, 'error': 'forbidden'}), 403

    gs = GameState.query.filter_by(room_id=room.id).first()
    if not gs:
        return jsonify({'success': False, 'error': 'no game state'}), 400

    if gs.phase != 'boss':
        return jsonify({'success': False, 'error': 'bad_phase'}), 400

    if gs.boss_hp <= 0:
        bs = normalize_boss_state(gs)
        bs['attack_results'] = []
        gs.boss_state = json.dumps(bs, ensure_ascii=False)
        db.session.commit()
        return jsonify({
            'success': True,
            'attack_results': [],
            'all_dead': False
        })

    bs = normalize_boss_state(gs)
    if bs.get('stage') != 'players_damage_summary':
        return jsonify({'success': False, 'error': 'bad_stage'}), 400

    player_states = GamePlayerState.query.filter_by(room_id=room.id).all()
    alive = [ps for ps in player_states if not ps.is_dead]

    # night_drop: если у кого-то есть предмет, и живых > 3, уменьшаем число целей на 1
    max_targets = 4
    if len(alive) > 3:
        # проверяем наличие night_drop у кого-либо
        has_night_drop = GameItem.query.filter_by(
            room_id=room.id,
            item_id='night_drop',
            is_broken=False
        ).first() is not None
        if has_night_drop:
            max_targets = max(1, max_targets - 1)

    slots = PlayerSlot.query.filter_by(room_id=room.id).all()
    slots_map = {s.user_id: s.slot_number for s in slots if s.user_id}

    if not alive:
        bs['attack_results'] = []
        gs.boss_state = json.dumps(bs, ensure_ascii=False)
        db.session.commit()
        return jsonify({
            'success': True,
            'attack_results': [],
            'all_dead': True
        })

    alive_ids = [ps.user_id for ps in alive]
    if len(alive_ids) > max_targets:
        random.shuffle(alive_ids)
        targets_ids = alive_ids[:max_targets]
    else:
        targets_ids = alive_ids

    results = []
    for uid in targets_ids:
        ps = next((p for p in player_states if p.user_id == uid), None)
        if not ps or ps.is_dead:
            continue
        before = ps.hp or 0

        base_dmg = 1
        dmg = apply_damage_modifiers(room.id, uid, base_dmg, source="boss")

        after = before - dmg
        is_dead = False
        if after <= 0:
            after = 0
            is_dead = True

        ps.hp = after
        ps.is_dead = is_dead

        hp_log = HpLog(
            room_id=room.id,
            user_id=uid,
            hp_before=before,
            hp_after=after,
            kind='boss_attack',
            meta=None
        )
        db.session.add(hp_log)

        if is_dead:
            apply_bonded_damage_if_needed(room.id, uid)
            apply_debt_risk_if_needed(room.id, uid)
            apply_shadow_contract_team_penalty_if_needed(room.id, uid)

        results.append({
            'user_id': uid,
            'slot': slots_map.get(uid),
            'hp_before': before,
            'hp_after': after,
            'is_dead': is_dead
        })

    bs['stage'] = 'boss_attack_table'
    bs['attack_results'] = results

    gs.boss_state = json.dumps(bs, ensure_ascii=False)
    db.session.commit()

    all_dead = all(ps.is_dead for ps in player_states)

    return jsonify({
        'success': True,
        'attack_results': results,
        'all_dead': all_dead
    })


@app.post('/api/rooms/<int:room_id>/boss/finish')
@login_required
def api_boss_finish(room_id: int):
    room = Room.query.get_or_404(room_id)
    if room.host_id != current_user.id:
        return jsonify({'success': False, 'error': 'forbidden'}), 403

    gs = GameState.query.filter_by(room_id=room.id).first()
    if not gs:
        return jsonify({'success': False, 'error': 'no game state'}), 400

    if gs.phase != 'boss':
        return jsonify({'success': False, 'error': 'bad_phase'}), 400

    bs = normalize_boss_state(gs)

    player_states = GamePlayerState.query.filter_by(room_id=room.id).all()
    any_alive = any(not ps.is_dead for ps in player_states)

    if not any_alive:
        gs.phase = 'ended'
        gs.round_started_at = None
        gs.is_paused = False
        db.session.commit()
        return jsonify({'success': True, 'ended': True, 'boss_killed': False})

    if gs.boss_hp <= 0:
        gs.phase = 'ended'
        gs.round_started_at = None
        gs.is_paused = False
        db.session.commit()
        return jsonify({'success': True, 'ended': True, 'boss_killed': True})

    gs.boss_round = (gs.boss_round or 0) + 1
    bs['stage'] = 'intro'
    gs.boss_state = json.dumps(bs, ensure_ascii=False)
    gs.round_started_at = None
    gs.is_paused = False

    db.session.commit()
    return jsonify({
        'success': True,
        'ended': False,
        'boss_round': gs.boss_round,
        'boss_hp': gs.boss_hp
    })


@app.post('/api/rooms/<int:room_id>/vote/finish')
@login_required
def api_vote_finish(room_id: int):
    room = Room.query.get_or_404(room_id)
    if room.host_id != current_user.id:
        return jsonify({'success': False, 'error': 'forbidden'}), 403

    gs = GameState.query.filter_by(room_id=room.id).first()
    if not gs:
        return jsonify({'success': False, 'error': 'no game state'}), 400

    if gs.phase != 'vote':
        return jsonify({'success': False, 'error': 'bad_phase'}), 400

    data_obj = normalize_vote_data(gs)
    votes_map = data_obj.get('votes', {})

    counts = {}
    for _, target_id in votes_map.items():
        try:
            tid = int(target_id)
        except Exception:
            continue
        counts[tid] = counts.get(tid, 0) + 1

    victim_id = None
    victim_source = None

    if counts:
        max_votes = max(counts.values())
        leaders = [tid for tid, c in counts.items() if c == max_votes]
        if len(leaders) == 1:
            victim_id = leaders[0]
            victim_source = 'majority'
        else:
            victim_id = random.choice(leaders)
            victim_source = 'tie_random'
    else:
        player_states = GamePlayerState.query.filter_by(room_id=room.id, is_dead=False).all()
        if player_states:
            victim_id = random.choice(player_states).user_id
            victim_source = 'no_votes_random'

    rs = _load_round_stats(gs)
    rs['votes_total'] = int(rs.get('votes_total', 0)) + 1
    rs['last_vote_had_majority'] = (victim_source == 'majority')
    _save_round_stats(gs, rs)

    if victim_id is not None:
        charm_item = GameItem.query.filter_by(room_id=room.id, user_id=victim_id, item_id='secret_charm').first()
        if charm_item:
            db.session.delete(charm_item)
            revealed = GameDebuff(room_id=room.id, user_id=victim_id, debuff_id='revealed')
            db.session.add(revealed)

    if victim_id is not None:
        ps = GamePlayerState.query.filter_by(room_id=room.id, user_id=victim_id).first()
        if ps:
            old_hp = ps.hp or 0
            ps.hp = 0
            ps.is_dead = True

            hp_log = HpLog(
                room_id=room.id,
                user_id=victim_id,
                hp_before=old_hp,
                hp_after=0,
                kind='vote_kill',
                meta=None
            )
            db.session.add(hp_log)

            apply_bonded_damage_if_needed(room.id, victim_id)
            apply_debt_risk_if_needed(room.id, victim_id)
            apply_shadow_contract_team_penalty_if_needed(room.id, victim_id)

    data_obj['finished'] = True
    data_obj['victim_id'] = victim_id
    data_obj['victim_source'] = victim_source
    gs.vote_data = json.dumps(data_obj, ensure_ascii=False)
    gs.phase = 'vote_results'
    db.session.commit()

    # снимаем paranoia_allow_self_vote после использования (только на одно голосование)
    GameDebuff.query.filter_by(
        room_id=room.id,
        user_id=room.host_id,
        debuff_id='paranoia_allow_self_vote'
    ).delete()
    db.session.commit()

    return jsonify({
        'success': True,
        'victim_id': victim_id,
        'victim_source': victim_source
    })


@app.post('/api/rooms/<int:room_id>/vote/continue')
@login_required
def api_vote_continue(room_id: int):
    room = Room.query.get_or_404(room_id)
    if room.host_id != current_user.id:
        return jsonify({'success': False, 'error': 'forbidden'}), 403

    gs = GameState.query.filter_by(room_id=room.id).first()
    if not gs:
        return jsonify({'success': False, 'error': 'no game state'}), 400

    if gs.phase != 'vote_results':
        return jsonify({'success': False, 'error': 'bad_phase'}), 400

    data_obj = normalize_vote_data(gs)
    data_obj['results_confirmed'] = True
    gs.vote_data = json.dumps(data_obj, ensure_ascii=False)

    gs.round_started_at = None
    gs.is_paused = False
    gs.phase = 'location'
    db.session.commit()

    return jsonify({
        'success': True,
        'phase': gs.phase,
        'results_confirmed': True,
        'current_answering_user_id': gs.current_answering_user_id,
        'time_left': compute_time_left(gs)
    })


# ======== ЛАВКА: ИНИЦИАЛИЗАЦИЯ АССОРТИМЕНТА ========

@app.post('/api/rooms/<int:room_id>/shop/init-stock')
@login_required
def api_shop_init_stock(room_id: int):
    room = Room.query.get_or_404(room_id)
    if room.host_id != current_user.id:
        return jsonify({'success': False, 'error': 'forbidden'}), 403

    gs = GameState.query.filter_by(room_id=room.id).first()
    if not gs:
        return jsonify({'success': False, 'error': 'no game state'}), 400

    if gs.shop_stock:
        try:
            stock = json.loads(gs.shop_stock)
        except Exception:
            stock = []
        return jsonify({'success': True, 'stock': stock})

    shop_path = BASE_DIR / 'shop_items.json'
    if not shop_path.exists():
        return jsonify({'success': False, 'error': 'shop_items_file_not_found'}), 500

    with open(shop_path, 'r', encoding='utf-8') as f:
        items = json.load(f)

    stock = []
    for item in items:
        min_count = int(item.get('min_count', 0))
        max_count = int(item.get('max_count', 0))
        if max_count < min_count:
            max_count = min_count
        if max_count < 0:
            max_count = 0
        if min_count < 0:
            min_count = 0
        count = random.randint(min_count, max_count) if max_count > 0 else 0
        stock.append({
            'id': item.get('id'),
            'name': item.get('name'),
            'description': item.get('description'),
            'price': item.get('price'),
            'count': count
        })

    gs.shop_stock = json.dumps(stock, ensure_ascii=False)
    db.session.commit()

    return jsonify({'success': True, 'stock': stock})


@app.post('/rooms/<int:room_id>/close-from-index')
@login_required
def close_room_from_index(room_id: int):
    room = Room.query.get_or_404(room_id)
    if room.host_id != current_user.id:
        flash('Вы не являетесь ведущим этой комнаты', 'error')
        return redirect(url_for('index'))

    room.is_closed = True
    room.status = 'finished'
    db.session.commit()
    flash('Комната закрыта', 'success')
    return redirect(url_for('index'))


# ==================== ИНИЦИАЛИЗАЦИЯ БАЗЫ ====================

def init_db():
    with app.app_context():
        db.create_all()


if __name__ == '__main__':
    init_db()
    app.run(host='127.0.0.1', port=5000, debug=True)