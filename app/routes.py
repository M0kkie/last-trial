import json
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
from app.realtime import build_room_state
from app.game.results import compute_game_stats, persist_team_score, team_leaderboard

bp = Blueprint("main", __name__)

@bp.route('/', methods=['GET', 'POST'])
def index():
    if request.method == 'POST':
        # Регистрация
        if 'username_register' in request.form:
            username = request.form.get('username_register', '').strip()
            password = request.form.get('password_register', '').strip()

            if not username or not password:
                flash('Заполните все поля регистрации', 'error')
                return redirect(url_for('main.index'))

            if User.query.filter_by(username=username).first():
                flash('Такой ник уже занят', 'error')
                return redirect(url_for('main.index'))

            user = User(username=username,
                        password=generate_password_hash(password))
            db.session.add(user)
            db.session.commit()
            login_user(user)
            return redirect(url_for('main.index'))

        # Логин
        if 'username_login' in request.form:
            username = request.form.get('username_login', '').strip()
            password = request.form.get('password_login', '').strip()

            user = User.query.filter_by(username=username).first()
            if not user or not check_password_hash(user.password, password):
                flash('Неверный ник или пароль', 'error')
                return redirect(url_for('main.index'))

            login_user(user)
            return redirect(url_for('main.index'))

    rooms = get_open_rooms()
    own_rooms = []
    if current_user.is_authenticated:
        own_rooms = get_own_rooms(current_user.id)

    return render_template(
        'index.html',
        rooms=rooms,
        own_rooms=own_rooms,
        team_ranks=team_leaderboard(),
    )


@bp.route('/classic')
def index_classic():
    rooms = get_open_rooms()
    own_rooms = []
    if current_user.is_authenticated:
        own_rooms = get_own_rooms(current_user.id)
    return render_template('index_classic.html', rooms=rooms, own_rooms=own_rooms)


@bp.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('main.index'))


# ==================== МАРШРУТЫ: КОМНАТЫ ====================

@bp.route('/create-room', methods=['POST'])
def create_room():
    if not current_user.is_authenticated:
        flash('Для создания комнаты нужно войти', 'error')
        return redirect(url_for('main.index'))

    room_name = request.form.get('room_name', '').strip() or 'Новая комната'
    room = Room(name=room_name, host_id=current_user.id)
    db.session.add(room)
    db.session.commit()

    for i in range(1, 9):
        slot = PlayerSlot(room_id=room.id, slot_number=i)
        db.session.add(slot)
    db.session.commit()
    invalidate_rooms_cache()

    return redirect(url_for('main.room_page', room_id=room.id))


@bp.route('/rooms/<int:room_id>', methods=['GET', 'POST'])
def room_page(room_id: int):
    room = Room.query.get_or_404(room_id)

    if request.method == 'GET' and room.status == 'playing':
        return redirect(url_for('main.game_page', room_id=room.id))

    if request.method == 'POST':
        action = request.form.get('action', '')

        # Изменение названия команды (ведущий)
        if 'team_name' in request.form and current_user.is_authenticated and current_user.id == room.host_id:
            new_name = request.form.get('team_name', '').strip() or 'Безымянная команда'
            room.team_name = new_name
            db.session.commit()
            return redirect(url_for('main.room_page', room_id=room.id))

        # Занять слот
        if action == 'take_slot' and current_user.is_authenticated and not room.is_closed:
            if current_user.id == room.host_id:
                flash('Ведущий не может занимать слоты игроков', 'error')
                return redirect(url_for('main.room_page', room_id=room.id))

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
            return redirect(url_for('main.room_page', room_id=room.id))

        # Игрок: готов/не готов
        if action == 'toggle_ready' and current_user.is_authenticated and not room.is_closed:
            my_slot = PlayerSlot.query.filter_by(room_id=room.id, user_id=current_user.id).first()
            if my_slot:
                my_slot.is_ready = not my_slot.is_ready
                db.session.commit()
            return redirect(url_for('main.room_page', room_id=room.id))

        # Игрок: освободить слот
        if action == 'free_slot' and current_user.is_authenticated and not room.is_closed:
            my_slot = PlayerSlot.query.filter_by(room_id=room.id, user_id=current_user.id).first()
            if my_slot:
                my_slot.user_id = None
                my_slot.is_ready = False
                db.session.commit()
            return redirect(url_for('main.room_page', room_id=room.id))

        # Игрок: выйти из комнаты
        if action == 'leave_room' and current_user.is_authenticated:
            my_slot = PlayerSlot.query.filter_by(room_id=room.id, user_id=current_user.id).first()
            if my_slot:
                my_slot.user_id = None
                my_slot.is_ready = False
                db.session.commit()
            return redirect(url_for('main.index'))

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
                    invalidate_rooms_cache()

                    for slot in taken_slots:
                        existing_state = GamePlayerState.query.filter_by(
                            room_id=room.id, user_id=slot.user_id
                        ).first()
                        if not existing_state:
                            ps = GamePlayerState(room_id=room.id, user_id=slot.user_id, hp=3, score=0.0)
                            db.session.add(ps)
                    db.session.commit()

                    return redirect(url_for('main.game_page', room_id=room.id))
                else:
                    flash('Не все игроки готовы', 'error')
                    return redirect(url_for('main.room_page', room_id=room.id))

            if host_action == 'close':
                room.is_closed = True
                room.status = 'finished'
                db.session.commit()
                flash('Ведущий закрыл комнату', 'error')
                return redirect(url_for('main.index'))

    slots = PlayerSlot.query.filter_by(room_id=room.id).order_by(PlayerSlot.slot_number).all()
    return render_template('room.html', room=room, slots=slots)


@bp.route('/join/<int:room_id>')
def join_room_or_game(room_id: int):
    room = Room.query.get_or_404(room_id)

    if room.status == 'playing':
        return redirect(url_for('main.game_page', room_id=room.id))
    else:
        return redirect(url_for('main.room_page', room_id=room.id))


# ==================== ИГРОВАЯ КОМНАТА ====================

@bp.route('/game/<int:room_id>')
def game_page(room_id: int):
    room = Room.query.get_or_404(room_id)

    # вопросы
    questions_path = DATA_DIR / 'questions.json'
    if questions_path.exists():
        with open(questions_path, 'r', encoding='utf-8') as f:
            questions = json.load(f)
    else:
        questions = []

    # локации
    locations_path = DATA_DIR / 'locations.json'
    if locations_path.exists():
        with open(locations_path, 'r', encoding='utf-8') as f:
            locations = json.load(f)
    else:
        locations = []

    # лавка
    shop_path = DATA_DIR / 'shop_items.json'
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

@bp.route('/game/results/<int:room_id>')
@login_required
def game_results(room_id: int):
    room = Room.query.get_or_404(room_id)
    player_states, stats, team_stats = compute_game_stats(room)
    if room.team_score is None and player_states:
        persist_team_score(room)
        db.session.commit()
    return render_template(
        'game_results.html',
        room=room,
        player_states=player_states,
        stats=stats,
        team_stats=team_stats
    )


# ==================== ПРОСТЫЕ СТРАНИЦЫ ====================

@bp.route('/rules')
def rules():
    return render_template('rules.html')


@bp.route('/rating')
def rating():
    users = User.query.order_by(User.games_played.desc()).all()
    return render_template('rating.html', users=users)


@bp.route('/privacy')
def privacy():
    return render_template('legal.html', legal_title='Политика конфиденциальности')


@bp.route('/terms')
def terms():
    return render_template('legal.html', legal_title='Пользовательское соглашение')


@bp.route('/contacts')
def contacts():
    return render_template('legal.html', legal_title='Контакты')


# ==================== API: СОСТОЯНИЕ КОМНАТЫ (POLLING) ====================

@bp.get('/api/rooms/<int:room_id>/state')
@login_required
def api_room_state(room_id: int):
    Room.query.get_or_404(room_id)
    payload = build_room_state(room_id)
    if not payload.get('success'):
        return jsonify(payload), 400
    return jsonify(payload)


# ==================== API: ФАЗЫ/ВОПРОСЫ/ЛОКАЦИИ ====================

@bp.post('/api/rooms/<int:room_id>/start-round')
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


@bp.post('/api/rooms/<int:room_id>/next-round')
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


@bp.post('/api/rooms/<int:room_id>/set-phase')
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


@bp.post('/api/rooms/<int:room_id>/used-questions')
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


@bp.post('/api/rooms/<int:room_id>/current-question')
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


@bp.post('/api/rooms/<int:room_id>/current-location')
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

@bp.post('/api/rooms/<int:room_id>/answer')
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


@bp.post('/api/rooms/<int:room_id>/shop/buy')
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

@bp.post('/api/rooms/<int:room_id>/items/use')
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

@bp.post('/api/rooms/<int:room_id>/shop/exchange')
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


@bp.post('/api/rooms/<int:room_id>/players/update')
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

@bp.get('/api/rooms/<int:room_id>/vote/map')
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


@bp.get('/api/rooms/<int:room_id>/vote/state')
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


@bp.post('/api/rooms/<int:room_id>/vote')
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

@bp.post('/api/rooms/<int:room_id>/location/apply')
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

    locations_path = DATA_DIR / 'locations.json'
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

@bp.post('/api/rooms/<int:room_id>/toggle-pause')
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

@bp.post('/api/rooms/<int:room_id>/boss/state')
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


@bp.post('/api/rooms/<int:room_id>/round-end')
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


@bp.post('/api/rooms/<int:room_id>/boss/round-end')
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
        dmg = boss_damage_from_score(score)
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

    total_damage = boss_damage_from_score(total_score) + extra_damage_from_tacticians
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


@bp.post('/api/rooms/<int:room_id>/boss/attack')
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


@bp.post('/api/rooms/<int:room_id>/boss/finish')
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
        persist_team_score(room)
        db.session.commit()
        return jsonify({'success': True, 'ended': True, 'boss_killed': False})

    if gs.boss_hp <= 0:
        gs.phase = 'ended'
        gs.round_started_at = None
        gs.is_paused = False
        persist_team_score(room)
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


@bp.post('/api/rooms/<int:room_id>/vote/finish')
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


@bp.post('/api/rooms/<int:room_id>/vote/continue')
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

@bp.post('/api/rooms/<int:room_id>/shop/init-stock')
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

    shop_path = DATA_DIR / 'shop_items.json'
    if not shop_path.exists():
        return jsonify({'success': False, 'error': 'shop_items_file_not_found'}), 500

    with open(shop_path, 'r', encoding='utf-8') as f:
        items = json.load(f)

    if not isinstance(items, list):
        items = []
    shop_slot_count = min(5, len(items))
    picked = random.sample(items, shop_slot_count) if shop_slot_count else []

    stock = []
    for item in picked:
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


@bp.post('/rooms/<int:room_id>/close-from-index')
@login_required
def close_room_from_index(room_id: int):
    room = Room.query.get_or_404(room_id)
    if room.host_id != current_user.id:
        flash('Вы не являетесь ведущим этой комнаты', 'error')
        return redirect(url_for('main.index'))

    room.is_closed = True
    room.status = 'finished'
    db.session.commit()
    invalidate_rooms_cache()
    flash('Комната закрыта', 'success')
    return redirect(url_for('main.index'))

