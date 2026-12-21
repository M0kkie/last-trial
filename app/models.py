from datetime import datetime
from flask_login import UserMixin
from app.extensions import db


class User(UserMixin, db.Model):
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(40), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)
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
    team_score = db.Column(db.Float, nullable=True)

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

