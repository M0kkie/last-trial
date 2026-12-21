// ======== БАЗОВОЕ СОСТОЯНИЕ И ДАННЫЕ ИЗ ШАБЛОНА ========

const gameState = window.gameState || {};

gameState.isHost = !!gameState.isHost;
gameState.isPlayer = !!gameState.isPlayer;
const MY_USER_ID = gameState.currentUserId || null;

gameState.currentRound = gameState.serverCurrentRound || 1;
gameState.totalRounds  = gameState.totalRounds || 7;
gameState.phase        = gameState.serverPhase || 'wait';
gameState.timer        = null;
gameState.timeLeft     = gameState.serverTimeLeft ?? 60;
gameState.isPaused     = !!gameState.serverIsPaused;

// roundStats и voteData будут приходить с сервера через /state
gameState.roundStats   = gameState.serverRoundStats || {};
gameState.voteData     = gameState.serverVoteData   || {};

const questions = Array.isArray(gameState.questions) ? gameState.questions : [];
let usedQuestionIndices = Array.isArray(gameState.usedQuestionIndices)
    ? gameState.usedQuestionIndices.slice()
    : [];

let playersInfo = gameState.playersInfo || {};
let playerItems = gameState.playerItems || {};

let playerBuffs = {};
let playerDebuffs = {};

let slotsMap = gameState.slotsMap || {};

let hasVoted = false;
let votedTargetId = null;
let hostVoteMap = {};

let currentUserId = MY_USER_ID;
document.addEventListener('DOMContentLoaded', () => {
    if (!currentUserId) {
        const meCard = document.querySelector('.player-card.me');
        if (meCard) {
            const uidStr = meCard.getAttribute('data-user-id');
            if (uidStr) {
                const uid = parseInt(uidStr, 10);
                if (!isNaN(uid)) currentUserId = uid;
            }
        }
    }
});

const locations = Array.isArray(gameState.locations) ? gameState.locations : [];
const shopItems = Array.isArray(gameState.shopItems) ? gameState.shopItems : [];

// ======== СПРАВОЧНИК ЭФФЕКТОВ/ПРЕДМЕТОВ ДЛЯ ПОПОВЕРА С ТОЧНЫМИ ЧИСЛАМИ ========

const EFFECTS_META = {
    // Предметы лавки
    eye_of_foresight: {
        type: 'item',
        name: 'Глаз Предвидения',
        description: 'Открывает точный ответ на ближайший вопрос.',
        icon: 'eye_of_foresight'
    },
    heart_of_courage: {
        type: 'item',
        name: 'Сердце Храбрости',
        description: 'Восстанавливает 1 единицу здоровья (HP).',
        icon: 'heart_of_courage'
    },
    resurrection_potion: {
        type: 'item',
        name: 'Зелье воскрешения',
        description: 'Воскрешает одного случайного мёртвого игрока с 1 HP.',
        icon: 'resurrection_potion'
    },
    mask_of_invisibility: {
        type: 'item',
        name: 'Маска Незаметности',
        description: 'Один раз полностью игнорирует атаку босса по владельцу.',
        icon: 'mask_of_invisibility'
    },
    legendary_blade: {
        type: 'item',
        name: 'Легендарный Клинок',
        description: 'Мгновенно наносит боссу 10 единиц урона.',
        icon: 'legendary_blade'
    },
    otherworldly_stone: {
        type: 'item',
        name: 'Потусторонний камень',
        description: 'Один раз блокирует отрицательное событие или наносит боссу 5 единиц урона (по решению ведущего).',
        icon: 'otherworldly_stone'
    },

    // Предметы из локаций
    book_of_fates: {
        type: 'item',
        name: 'Книга Судеб',
        description: 'Пока владелец жив, обмен очков идёт по курсу 1:1 вместо 2:1.',
        icon: 'book_of_fates'
    },
    leader_crown: {
        type: 'item',
        name: 'Корона лидера',
        description: 'Даёт +5 Баллов в финальном рейтинге.',
        icon: 'leader_crown'
    },
    penalty_ticket: {
        type: 'item',
        name: 'Штрафной билет',
        description: 'Даёт -5 Баллов в финальном рейтинге.',
        icon: 'penalty_ticket'
    },
    bandit_bonus: {
        type: 'item',
        name: 'Награда разбойников',
        description: 'Даёт +3 Балла в рейтинге.',
        icon: 'bandit_bonus'
    },
    secret_charm: {
        type: 'item',
        name: 'Талисман тайн',
        description: 'Пока игрок ни разу не был целью голосования, даёт +5 скрытых Баллов в финальном рейтинге.',
        icon: 'secret_charm'
    },
    despair_mark: {
        type: 'item',
        name: 'Метка отчаяния',
        description: 'Даёт +5 Баллов в финальном рейтинге.',
        icon: 'despair_mark'
    },
    shadow_contract: {
        type: 'item',
        name: 'Теневой контракт',
        description: 'Даёт владельцу +15 Баллов в финальном рейтинге. Если владелец умирает, команда получает -15 Баллов.',
        icon: 'shadow_contract'
    },

    // Дебаффы / эффекты
    double_damage_wrong: {
        type: 'debuff',
        name: 'Уязвимость',
        description: 'Игрок получает +1 к любому входящему урону до конца игры.',
        icon: 'double_damage_wrong'
    },
    extra_damage_wrong_answer: {
        type: 'debuff',
        name: 'Наказание за ошибку',
        description: 'До боя с боссом за каждый неверный ответ игрок теряет 1 HP.',
        icon: 'extra_damage_wrong_answer'
    },
    half_score_gain: {
        type: 'debuff',
        name: 'Половина очков',
        description: 'За каждый правильный ответ игрок получает в 2 раза меньше очков.',
        icon: 'half_score_gain'
    },
    traitor_mark: {
        type: 'debuff',
        name: 'Метка предателя',
        description: 'Игрок получает +1 дополнительный урон при атаке босса.',
        icon: 'traitor_mark'
    },
    traitor_bonus: {
        type: 'buff',
        name: 'Награда предателя',
        description: 'После Бункера предателей даёт повышенную награду за правильные ответы (+1 очко к базовой награде).',
        icon: 'traitor_bonus'
    },
    reckless_sacrifice: {
        type: 'debuff',
        name: 'Безрассудная жертва',
        description: 'Если игрок с этим эффектом будет мёртв в конце игры, он получает -15 Баллов в личном рейтинге.',
        icon: 'reckless_sacrifice'
    },
    self_vote_mark: {
        type: 'debuff',
        name: 'Метка паранойи',
        description: 'Игрок, проголосовавший за себя, получает -3 Балла в итоговом рейтинге.',
        icon: 'self_vote_mark'
    },
    revealed: {
        type: 'debuff',
        name: 'Раскрытый талисман',
        description: 'Игрок потерял Талисман тайн и вместо +5 скрытых Баллов получает -5 Баллов в финальном рейтинге.',
        icon: 'revealed'
    },
    bonded: {
        type: 'debuff',
        name: 'Связанные судьбой',
        description: 'Если один из пары «связанных» умирает, второй немедленно теряет 1 HP.',
        icon: 'bonded'
    },
    silent_tower_buff: {
        type: 'buff',
        name: 'Сила молчания',
        description: 'В одном конкретном раунде каждый правильный ответ этого игрока даёт 3 очка.',
        icon: 'silent_tower_buff'
    },
    silent_tower_debuff: {
        type: 'debuff',
        name: 'Риск молчания',
        description: 'В том же раунде за каждый неверный ответ игрок теряет 1 HP.',
        icon: 'silent_tower_debuff'
    },
    echo_room_buff: {
        type: 'buff',
        name: 'Отголоски ошибок',
        description: 'В следующем раунде правильный ответ даёт 2 очка (для игроков, у которых было ≥2 ошибок в предыдущем раунде).',
        icon: 'echo_room_buff'
    },
    echo_cave_buff: {
        type: 'buff',
        name: 'Пещера отголосков: бонус',
        description: 'В следующем раунде первые три правильных ответа команды дают 2 очка.',
        icon: 'echo_cave_buff'
    },
    echo_cave_nerf: {
        type: 'debuff',
        name: 'Пещера отголосков: усталость',
        description: 'После первых трёх правильных ответов команды в этом раунде последующие ответы дают пониженное количество очков.',
        icon: 'echo_cave_nerf'
    },
    debt_risk: {
        type: 'debuff',
        name: 'Риск должника',
        description: 'Если выбранный в «Комнате забытого долга» игрок‑должник погибнет, владелец эффекта потеряет 1 HP.',
        icon: 'debt_risk'
    },
    leader_protected: {
        type: 'buff',
        name: 'Защита лидера',
        description: 'Игрок не может быть целью голосования и обмена очков.',
        icon: 'leader_protected'
    },
    paranoia_allow_self_vote: {
        type: 'buff',
        name: 'Обитель паранойи',
        description: 'Следующее голосование разрешает игрокам голосовать за самих себя (эффект действует только на один раунд голосования).',
        icon: 'paranoia_allow_self_vote'
    }
};

gameState.effectsMeta = EFFECTS_META;

// ======== ВСПОМОГАТЕЛЬНОЕ: ПРОВЕРКА leader_protected НА ФРОНТЕ ========

function isLeaderProtected(userId) {
    const debuffs = playerDebuffs[userId] || [];
    return debuffs.includes('leader_protected');
}

let currentLocationId = gameState.serverCurrentLocationId || null;
let isShopLocation    = !!gameState.serverIsShopLocation;
let roundRandomLocationId = gameState.serverRoundRandomLocationId || null;

let currentShopStock = Array.isArray(gameState.serverShopStock)
    ? gameState.serverShopStock.slice()
    : null;

let answeringOrder = [];
let currentAnsweringIndex = 0;
let currentAnsweringUserId = null;
if (typeof gameState.serverCurrentAnsweringUserId === 'number') {
    currentAnsweringUserId = gameState.serverCurrentAnsweringUserId;
}
let currentQuestionIndex = (typeof gameState.serverCurrentQuestionIndex === 'number')
    ? gameState.serverCurrentQuestionIndex
    : null;

let globalAnswerStartOffset = -1;

let bossHp    = gameState.serverBossHp ?? 100;
let bossRound = gameState.serverBossRound ?? 0;
let bossPhase = 'players';
let bossLog   = [];
let bossState = gameState.serverBossState || { stage: 'intro' };

let canSendAnswer = true; // защита от спама ответами

const BOSS_MAX_HP = 100;
const STATE_POLL_INTERVAL_MS = 4000;
let roomSocket = null;

let roundNumberEl, roundTotalEl, timerDisplayEl, gameContentEl;
let btnStartRound, btnCorrect, btnWrong, btnFinishVote, btnPause;

let btnHostPanel;
let playerSelectModalEl, playerSelectListEl, playerSelectTitleEl,
    playerSelectDescEl, playerSelectCancelBtn;
let playerSelectCallback = null;

let playerExchangeModalEl, exchangeFromListEl, exchangeToListEl,
    exchangeCancelBtn, exchangeSubmitBtn, exchangeHintEl;
let exchangeFromUserId = null;
let exchangeToUserId   = null;

let playerManageModalEl, playerManageListEl, playerManageCloseBtn;

let bossRoundIndicatorEl, bossRoundNumberEl, turnIndicatorEl, turnLabelEl;

let bossHpContainerEl, bossHpBarFillEl, bossHpBarTextEl;

document.addEventListener('DOMContentLoaded', () => {
    if (!currentUserId) {
        const meCard = document.querySelector('.player-card.me');
        if (meCard) {
            const uidStr = meCard.getAttribute('data-user-id');
            if (uidStr) {
                const uid = parseInt(uidStr, 10);
                if (!isNaN(uid)) currentUserId = uid;
            }
        }
    }

    roundNumberEl   = document.getElementById('round-number');
    roundTotalEl    = document.getElementById('round-total');
    timerDisplayEl  = document.getElementById('timer-display');
    gameContentEl   = document.getElementById('game-content');

    bossRoundIndicatorEl = document.getElementById('boss-round-indicator');
    bossRoundNumberEl    = document.getElementById('boss-round-number');
    turnIndicatorEl      = document.getElementById('turn-indicator');
    turnLabelEl          = document.getElementById('turn-label');

    bossHpContainerEl = document.getElementById('boss-hp-container');
    bossHpBarFillEl   = document.getElementById('boss-hp-bar-fill');
    bossHpBarTextEl   = document.getElementById('boss-hp-bar-text');

    btnStartRound   = document.getElementById('btn-start-round');
    btnCorrect      = document.getElementById('btn-correct');
    btnWrong        = document.getElementById('btn-wrong');
    btnFinishVote   = document.getElementById('btn-finish-vote');
    btnPause        = document.getElementById('btn-pause');

    playerSelectModalEl   = document.getElementById('player-select-modal');
    playerSelectListEl    = document.getElementById('player-select-list');
    playerSelectTitleEl   = document.getElementById('player-select-title');
    playerSelectDescEl    = document.getElementById('player-select-description');
    playerSelectCancelBtn = document.getElementById('player-select-cancel');

    playerExchangeModalEl = document.getElementById('player-exchange-modal');
    exchangeFromListEl    = document.getElementById('exchange-from-list');
    exchangeToListEl      = document.getElementById('exchange-to-list');
    exchangeCancelBtn     = document.getElementById('exchange-cancel');
    exchangeSubmitBtn     = document.getElementById('exchange-submit');
    exchangeHintEl        = document.getElementById('exchange-hint');

    btnHostPanel         = document.getElementById('btn-host-panel');
    playerManageModalEl  = document.getElementById('player-manage-modal');
    playerManageListEl   = document.getElementById('player-manage-list');
    playerManageCloseBtn = document.getElementById('player-manage-close');

    if (btnPause && gameState.isHost) {
        btnPause.addEventListener('click', onPauseClick);
        updatePauseButtonText();
    }

    if (playerSelectCancelBtn) {
        playerSelectCancelBtn.addEventListener('click', hidePlayerSelectModal);
    }

    if (exchangeCancelBtn) {
        exchangeCancelBtn.addEventListener('click', hideExchangeModal);
    }
    if (exchangeSubmitBtn) {
        exchangeSubmitBtn.addEventListener('click', submitExchange);
    }

    if (playerManageCloseBtn) {
        playerManageCloseBtn.addEventListener('click', hideManagePlayersModal);
    }

    updateRoundDisplay();
    updateTimerDisplay();
    setRoundBackground(gameState.currentRound);
    updateBossHpBar();

    updatePlayerCardsFromState();
    updateAllPlayerItemsFromState();
    updateEffectsPillsFromState();
    initEffectsPopoverHandlers();

    setPhase(gameState.phase);

    if (btnStartRound)   btnStartRound.addEventListener('click', onStartRoundClick);
    if (btnCorrect)      btnCorrect.addEventListener('click', onCorrectClick);
    if (btnWrong)        btnWrong.addEventListener('click', onWrongClick);
    if (btnHostPanel)    btnHostPanel.addEventListener('click', showManagePlayersModal);

    initVoteResultsContinueButton();
    startStatePolling();
});


// ======== СИНХРОНИЗАЦИЯ СОСТОЯНИЯ (WebSocket, HTTP fallback) ========

function startStatePolling() {
    if (typeof io === 'function') {
        roomSocket = io({ transports: ['websocket', 'polling'] });
        roomSocket.on('connect', () => {
            roomSocket.emit('join_game', { room_id: gameState.roomId });
        });
        roomSocket.on('room_state', applyRoomStatePayload);
        return;
    }
    fetchAndApplyRoomState();
    setInterval(fetchAndApplyRoomState, STATE_POLL_INTERVAL_MS);
}

function fetchAndApplyRoomState() {
    fetch(`/api/rooms/${gameState.roomId}/state`, {
        method: 'GET',
        headers: { 'Content-Type': 'application/json' }
    })
        .then(r => r.json())
        .then(applyRoomStatePayload)
        .catch(err => {
            console.error('Ошибка /state:', err);
        });
}

function applyRoomStatePayload(data) {
    if (!data || !data.success) {
        if (data && data.error) console.warn('Ошибка /state:', data.error);
        return;
    }

    const oldPhase = gameState.phase;
    const oldBossStage = bossState.stage;

    gameState.phase        = data.phase;
    gameState.currentRound = data.current_round;
    gameState.timeLeft     = data.time_left;
    gameState.isPaused     = data.is_paused;

    currentAnsweringUserId = data.current_answering_user_id;
    currentQuestionIndex   = data.current_question_index;
    currentLocationId      = data.current_location_id;
    isShopLocation         = data.is_shop_location;
    roundRandomLocationId  = data.round_random_location_id;

    bossHp    = data.boss_hp;
    bossRound = data.boss_round;
    bossState = data.boss_state || bossState;

    playersInfo  = data.players_info || playersInfo;
    playerItems  = data.player_items || playerItems;
    slotsMap     = data.slots_map || slotsMap;

    playerDebuffs = data.player_debuffs || playerDebuffs;
    updateEffectsPillsFromState();
    currentShopStock = Array.isArray(data.shop_stock) ? data.shop_stock : currentShopStock;

    gameState.voteData   = data.vote_data   || gameState.voteData || {};
    gameState.roundStats = data.round_stats || gameState.roundStats || {};

    updateTimerDisplay();
    updateRoundDisplay();
    updateBossHpBar();

    updatePlayerCardsFromState();
    updateAllPlayerItemsFromState();

    if (currentAnsweringUserId) {
        const info = playersInfo[currentAnsweringUserId];
        if (info && info.is_dead) {
            moveToNextAnswering();
            if (gameState.isHost) {
                saveCurrentAnsweringOnServer();
            }
        }
    }

    if (oldPhase !== gameState.phase) {
        setPhase(gameState.phase);
    } else if (gameState.phase === 'boss' && oldBossStage !== bossState.stage) {
        setPhase('boss');
    } else if (gameState.phase === 'vote_results' && oldPhase === 'vote_results') {
        if (!gameState.isHost) {
            fetchVoteStateAndRenderResults();
        }
    }
}


// ======== ПОПОВЕР ЭФФЕКТОВ ========

let effectsPopoverEl;
let effectsPopoverTitleEl;
let effectsPopoverListEl;
let effectsPopoverHideTimeout = null;

function initEffectsPopoverHandlers() {
    effectsPopoverEl      = document.getElementById('effects-popover');
    effectsPopoverTitleEl = document.getElementById('effects-popover-title');
    effectsPopoverListEl  = document.getElementById('effects-popover-list');

    if (!effectsPopoverEl || !effectsPopoverTitleEl || !effectsPopoverListEl) return;

    document.querySelectorAll('.player-effects-pill, .team-effects-debuffs').forEach(pill => {
        pill.addEventListener('mouseenter', onEffectsPillEnter);
        pill.addEventListener('mouseleave', onEffectsPillLeave);
    });

    effectsPopoverEl.addEventListener('mouseenter', () => {
        if (effectsPopoverHideTimeout) {
            clearTimeout(effectsPopoverHideTimeout);
            effectsPopoverHideTimeout = null;
        }
    });

    effectsPopoverEl.addEventListener('mouseleave', () => {
        hideEffectsPopover();
    });
}

function onEffectsPillEnter(e) {
    const pill = e.currentTarget;

    // Командная пилюля без user_id
    const isTeamPill = pill.classList.contains('team-effects-debuffs');

    let list = [];
    let title = '';

    if (isTeamPill) {
        title = 'Дебаффы команды';

        // Для команды покажем все "командно значимые" эффекты в игре
        const teamRelevantIds = ['reckless_sacrifice', 'self_vote_mark', 'revealed', 'despair_mark', 'shadow_contract'];
        const collected = new Set();
        Object.values(playerDebuffs || {}).forEach(arr => {
            if (!Array.isArray(arr)) return;
            arr.forEach(id => {
                if (teamRelevantIds.includes(id)) {
                    collected.add(id);
                }
            });
        });
        list = Array.from(collected).map(id => buildEffectMeta(id, 'debuff'));
    } else {
        const uidStr = pill.getAttribute('data-user-id');
        if (!uidStr) return;
        const uid = parseInt(uidStr, 10);
        if (isNaN(uid)) return;

        if (pill.classList.contains('player-effects-items')) {
            title = 'Предметы';
            const items = playerItems[uid] || [];
            list = items.map(id => buildEffectMeta(id, 'item'));
        } else if (pill.classList.contains('player-effects-buffs')) {
            title = 'Баффы';
            const buffs = playerBuffs[uid] || [];
            list = buffs.map(id => buildEffectMeta(id, 'buff'));
        } else if (pill.classList.contains('player-effects-debuffs')) {
            title = 'Дебаффы';
            const debuffs = playerDebuffs[uid] || [];
            list = debuffs.map(id => buildEffectMeta(id, 'debuff'));
        }
    }

    // Если список пустой — показываем поповер с "Пусто"
    if (!list.length) {
        renderEffectsPopover(title || 'Эффекты', []);
    } else {
        renderEffectsPopover(title || 'Эффекты', list);
    }

    const rect = pill.getBoundingClientRect();
    positionEffectsPopover(rect);
}

function onEffectsPillLeave() {
    hideEffectsPopover();
}

function buildEffectMeta(id, fallbackType) {
    const meta = EFFECTS_META[id] || {};
    return {
        id,
        type: meta.type || fallbackType,
        name: meta.name || id,
        description: meta.description || '',
        icon: meta.icon || id
    };
}

function renderEffectsPopover(title, list) {
    if (!effectsPopoverEl || !effectsPopoverTitleEl || !effectsPopoverListEl) return;

    effectsPopoverTitleEl.textContent = title || 'Эффекты';
    effectsPopoverListEl.innerHTML = '';

    if (!list || !list.length) {
        const row = document.createElement('div');
        row.className = 'effects-popover-item';
        const textWrap = document.createElement('div');
        textWrap.className = 'effects-popover-text';
        const nameEl = document.createElement('div');
        nameEl.className = 'effects-popover-name';
        nameEl.textContent = 'Пусто';
        textWrap.appendChild(nameEl);
        row.appendChild(textWrap);
        effectsPopoverListEl.appendChild(row);
    } else {
        list.forEach(effect => {
            const row = document.createElement('div');
            row.className = 'effects-popover-item';

            const iconWrap = document.createElement('div');
            iconWrap.className = 'effects-popover-icon';
            const img = document.createElement('img');
            img.src = `/static/icons/${effect.icon}.png`;
            img.alt = effect.name;
            iconWrap.appendChild(img);

            const textWrap = document.createElement('div');
            textWrap.className = 'effects-popover-text';

            const nameEl = document.createElement('div');
            nameEl.className = 'effects-popover-name';
            nameEl.textContent = effect.name;

            const descEl = document.createElement('div');
            descEl.className = 'effects-popover-desc';
            descEl.textContent = effect.description;

            textWrap.appendChild(nameEl);
            textWrap.appendChild(descEl);

            row.appendChild(iconWrap);
            row.appendChild(textWrap);

            effectsPopoverListEl.appendChild(row);
        });
    }

    effectsPopoverEl.style.display = 'block';
}

function positionEffectsPopover(anchorRect) {
    if (!effectsPopoverEl) return;

    const popRect = effectsPopoverEl.getBoundingClientRect();
    const margin = 6;

    let top = anchorRect.bottom + margin;
    let left = anchorRect.left;

    if (top + popRect.height > window.innerHeight) {
        top = anchorRect.top - margin - popRect.height;
    }
    if (left + popRect.width > window.innerWidth - 4) {
        left = window.innerWidth - 4 - popRect.width;
    }
    if (left < 4) left = 4;

    effectsPopoverEl.style.top = `${top}px`;
    effectsPopoverEl.style.left = `${left}px`;
}

function hideEffectsPopover() {
    if (!effectsPopoverEl) return;
    if (effectsPopoverHideTimeout) {
        clearTimeout(effectsPopoverHideTimeout);
    }
    effectsPopoverHideTimeout = setTimeout(() => {
        effectsPopoverEl.style.display = 'none';
    }, 80);
}


// ======== КНОПКА "ПРОДОЛЖИТЬ" ========

function initVoteResultsContinueButton() {
    const btn = document.getElementById('btn-vote-results-continue-footer');
    if (!btn || !gameState.isHost) return;
    btn.onclick = null;
    btn.addEventListener('click', onVoteResultsContinueClick);
}


// ======== ФОН / РАУНД / HP БОССА ========

function setRoundBackground(roundNumber) {
    const bg = document.getElementById('game-background');
    if (!bg) return;

    bg.className = 'game-background';
    const n = Math.max(1, Math.min(7, roundNumber));
    bg.classList.add(`game-bg-round-${n}`);
}

function updateBossHpBar() {
    if (!bossHpContainerEl || !bossHpBarFillEl || !bossHpBarTextEl) return;

    const inBoss = (gameState.phase === 'boss');
    bossHpContainerEl.style.display = inBoss ? 'flex' : 'none';

    const hp = Math.max(0, bossHp);
    const percent = Math.max(0, Math.min(100, (hp / BOSS_MAX_HP) * 100));

    bossHpBarFillEl.style.width = `${percent}%`;
    bossHpBarTextEl.textContent = `${hp}/${BOSS_MAX_HP}`;
}

function updateRoundDisplay() {
    const roundIndicator        = document.getElementById('round-indicator');
    const bossTitleIndicatorEl  = document.getElementById('boss-round-indicator');
    const bossCircleIndicatorEl = document.getElementById('boss-circle-indicator');

    if (roundTotalEl) {
        roundTotalEl.textContent = gameState.totalRounds;
    }

    if (gameState.phase === 'boss' || gameState.phase === 'ended') {
        if (roundIndicator) {
            roundIndicator.style.display = 'none';
        }
        if (bossTitleIndicatorEl) {
            bossTitleIndicatorEl.style.display = 'inline-flex';
        }
        if (bossCircleIndicatorEl) {
            bossCircleIndicatorEl.style.display = 'inline-flex';
        }
    } else {
        if (roundIndicator) {
            roundIndicator.style.display = 'inline-flex';
            roundIndicator.innerHTML =
                'Раунд:&nbsp;<span id="round-number">' + gameState.currentRound + '</span> / ' +
                '<span id="round-total">' + gameState.totalRounds + '</span>';
            roundNumberEl = document.getElementById('round-number');
            roundTotalEl  = document.getElementById('round-total');
        }
        if (bossTitleIndicatorEl)  bossTitleIndicatorEl.style.display  = 'none';
        if (bossCircleIndicatorEl) bossCircleIndicatorEl.style.display = 'none';
    }

    if (bossCircleIndicatorEl) {
        bossCircleIndicatorEl.style.display = (gameState.phase === 'boss') ? 'inline-flex' : 'none';
    }
    if (turnIndicatorEl) {
        turnIndicatorEl.style.display = (gameState.phase === 'boss') ? 'inline-flex' : 'none';
    }

    if (bossRoundNumberEl) {
        bossRoundNumberEl.textContent = bossRound;
    }

    updateTurnLabel();
    updateBossHpBar();
}

function updateTurnLabel() {
    if (!turnLabelEl) return;
    if (gameState.phase !== 'boss') {
        turnLabelEl.textContent = '';
        return;
    }
    turnLabelEl.textContent = (bossPhase === 'players') ? 'Ваш ход' : 'Ход босса';
}


// ======== ТАЙМЕР ========

function startLocalDisplayTimer(seconds) {
    clearTimer();
    gameState.timeLeft = seconds;
    updateTimerDisplay();

    gameState.timer = setInterval(() => {
        if (gameState.isPaused) {
            clearTimer();
            return;
        }
        gameState.timeLeft -= 1;

        if (gameState.timeLeft <= 0) {
            gameState.timeLeft = 0;
            updateTimerDisplay();
            clearTimer();
            tryFinishRoundOnTimerEnd();
            return;
        }

        updateTimerDisplay();
    }, 1000);
}

function tryFinishRoundOnTimerEnd() {
    if (!gameState.isHost) return;

    // Сначала синхронизируемся с сервером, чтобы не дергать round-end слишком рано
    if (gameState.phase === 'questions') {
        fetch(`/api/rooms/${gameState.roomId}/state`, {
            method: 'GET',
            headers: { 'Content-Type': 'application/json' }
        })
            .then(r => r.json())
            .then(state => {
                if (!state.success) {
                    console.warn('Ошибка /state перед round-end:', state.error);
                    return;
                }

                // Обновляем локальное состояние
                gameState.timeLeft = state.time_left;
                gameState.phase = state.phase;

                // Если сервер тоже считает, что время вышло и мы всё ещё в фазе вопросов —
                // только тогда завершаем раунд
                if (state.phase === 'questions' && state.time_left === 0) {
                    fetch(`/api/rooms/${gameState.roomId}/round-end`, {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' }
                    })
                        .then(r => r.json())
                        .then(data => {
                            console.log('round-end response:', data);
                            if (!data.success) {
                                if (data.error && data.error !== 'too_early') {
                                    console.warn('Ошибка /round-end:', data.error);
                                }
                                return;
                            }

                            gameState.phase = data.phase;
                            setPhase(data.phase);
                        })
                        .catch(err => {
                            console.error('Ошибка /round-end:', err);
                        });
                } else {
                    // Если сервер считает, что время ещё не вышло — просто обновим таймер на экране
                    updateTimerDisplay();
                }
            })
            .catch(err => {
                console.error('Ошибка /state перед round-end:', err);
            });

        return;
    }

    if (gameState.phase === 'boss' && bossState.stage === 'players_questions') {
        // Для босса можно сделать аналогичную синхронизацию, но пока оставим как есть
        fetch(`/api/rooms/${gameState.roomId}/boss/round-end`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' }
        })
            .then(r => r.json())
            .then(data => {
                console.log('boss/round-end response:', data, 'phase=', gameState.phase, 'bossState=', bossState);
                if (!data.success) {
                    if (data.error && data.error !== 'too_early') {
                        console.warn('Ошибка /boss/round-end:', data.error);
                    }
                    return;
                }

                bossHp    = data.boss_hp ?? bossHp;
                bossRound = data.boss_round ?? bossRound;
                bossState = data.boss_state || bossState;

                updateBossHpBar();

                gameState.phase = 'boss';
                setPhase('boss');
            })
            .catch(err => {
                console.error('Ошибка /boss/round-end:', err);
            });
    }
}

function onPauseClick() {
    if (!gameState.isHost) return;
    if (!['questions', 'boss'].includes(gameState.phase)) return;

    fetch(`/api/rooms/${gameState.roomId}/toggle-pause`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' }
    })
        .then(r => r.json())
        .then(data => {
            if (!data.success) {
                if (data.error === 'pause_not_allowed') {
                    alert('Пауза доступна только во время вопросов и боя с боссом.');
                    return;
                }
                console.warn('Ошибка /toggle-pause:', data.error);
                return;
            }

            gameState.isPaused = !!data.is_paused;
            gameState.timeLeft = data.time_left ?? gameState.timeLeft;

            if (gameState.isPaused) {
                clearTimer();
            } else {
                startLocalDisplayTimer(gameState.timeLeft);
            }

            updatePauseButtonText();
            updateTimerDisplay();
        })
        .catch(err => {
            console.error('Ошибка /toggle-pause:', err);
            alert('Не удалось переключить паузу.');
        });
}

function updatePauseButtonText() {
    if (!btnPause) return;

    btnPause.classList.remove('is-pause', 'is-start');

    if (gameState.isPaused) {
        btnPause.classList.add('is-start');
    } else {
        btnPause.classList.add('is-pause');
    }
}

function clearTimer() {
    if (gameState.timer) {
        clearInterval(gameState.timer);
        gameState.timer = null;
    }
}

function updateTimerDisplay() {
    if (!timerDisplayEl) return;
    const total = gameState.timeLeft || 0;
    const m = Math.floor(total / 60);
    const s = total % 60;
    timerDisplayEl.textContent = `${m}:${s.toString().padStart(2, '0')}`;
}


// ======== СОХРАНЕНИЕ НА СЕРВЕР ========

function saveUsedQuestionsOnServer() {
    if (!gameState.isHost) return;

    fetch(`/api/rooms/${gameState.roomId}/used-questions`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ used_indices: usedQuestionIndices })
    }).catch(err => console.error('Ошибка сохранения использованных вопросов:', err));
}

function saveCurrentQuestionOnServer(index) {
    if (!gameState.isHost) return;
    if (index == null) return;

    fetch(`/api/rooms/${gameState.roomId}/current-question`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question_index: index })
    }).catch(err => console.error('Ошибка сохранения текущего вопроса:', err));
}

function saveCurrentLocationOnServer(locationId, isShop, roundRandomLocationId) {
    if (!gameState.isHost) return;

    const payload = isShop
        ? { is_shop: true }
        : { location_id: locationId };

    if (roundRandomLocationId) {
        payload.round_random_location_id = roundRandomLocationId;
    }

    fetch(`/api/rooms/${gameState.roomId}/current-location`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
    }).catch(err => console.error('Ошибка сохранения текущей локации:', err));
}

function saveBossStateOnServer(payload) {
    if (!gameState.isHost) return;
    fetch(`/api/rooms/${gameState.roomId}/boss/state`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
    })
        .then(r => r.json())
        .then(data => {
            if (!data.success) {
                console.warn('Ошибка /boss/state:', data.error);
                return;
            }
            bossState = data.boss_state || bossState;
            bossHp    = data.boss_hp ?? bossHp;
            bossRound = data.boss_round ?? bossRound;
            updateBossHpBar();
        })
        .catch(err => {
            console.error('Ошибка /boss/state:', err);
        });
}

function saveCurrentAnsweringOnServer() {
    if (!gameState.isHost) return;

    fetch(`/api/rooms/${gameState.roomId}/set-phase`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            phase: null,
            current_answering_user_id: currentAnsweringUserId
        })
    }).catch(err => console.error('Ошибка сохранения текущего отвечающего:', err));
}


// ======== КНОПКА "ПРОДОЛЖИТЬ" (ГОЛОСОВАНИЕ + БОСС) ========

function onVoteResultsContinueClick() {
    if (!gameState.isHost) return;

    if (gameState.phase === 'vote_results') {
        handleVoteResultsContinue();
    } else if (gameState.phase === 'boss') {
        handleBossContinue();
    }
}

function handleVoteResultsContinue() {
    if (!gameState.isHost) return;

    fetch(`/api/rooms/${gameState.roomId}/vote/continue`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' }
    })
        .then(r => r.json())
        .then(data => {
            if (!data.success) {
                console.warn('Ошибка /vote/continue:', data.error);
                return;
            }
        })
        .catch(err => {
            console.error('Ошибка /vote/continue:', err);
        });
}


// ======== ФАЗЫ ========

function setPhase(phase) {
    gameState.phase = phase;

    const bg = document.getElementById('game-background');
    if (bg) {
        if (phase === 'boss') {
            bg.className = 'game-background game-bg-boss';
        } else if (phase === 'vote' || phase === 'vote_results') {
            bg.className = 'game-background game-bg-vote';
        } else if (phase === 'location' && isShopLocation) {
            bg.className = 'game-background game-bg-shop';
        } else if (phase === 'location' && currentLocationId) {
            const loc = locations.find(l => l.id === currentLocationId);
            if (loc && loc.background) {
                bg.className = 'game-background game-bg-' + loc.background;
            } else {
                bg.className = 'game-background';
                setRoundBackground(gameState.currentRound);
            }
        } else {
            bg.className = 'game-background';
            setRoundBackground(gameState.currentRound);
        }
    }

    updateRoundDisplay();

    if (phase !== 'questions') {
        clearAnsweringHighlight();
    }

    switch (phase) {
        case 'wait':
            clearTimer();
            renderWaitStage();
            toggleHostButtons({ start: true, qa: false, voteFinish: false, voteResultsContinue: false });
            break;
        case 'questions':
            if (!answeringOrder.length) {
                initAnsweringOrder();
            }
            renderQuestionsStage();
            toggleHostButtons({ start: false, qa: true, voteFinish: false, voteResultsContinue: false });
            break;
        case 'vote':
            clearTimer();
            toggleHostButtons({ start: false, qa: false, voteFinish: true, voteResultsContinue: false });

            if (gameState.isHost) {
                if (!btnFinishVote) {
                    btnFinishVote = document.getElementById('btn-finish-vote');
                }
                if (btnFinishVote) {
                    btnFinishVote.onclick = null;
                    btnFinishVote.addEventListener('click', onFinishVoteClick);
                }
                fetchHostVoteMap().then(() => {
                    renderVoteStage();
                });
            } else {
                restoreVoteStateFromServer().then(() => {
                    renderVoteStage();
                });
            }
            break;
        case 'vote_results':
            clearTimer();
            renderVoteResultsStageFromServer();
            toggleHostButtons({ start: false, qa: false, voteFinish: false, voteResultsContinue: true });
            initVoteResultsContinueButton();
            break;
        case 'location':
            clearTimer();
            renderLocationStage();
            toggleHostButtons({ start: false, qa: false, voteFinish: false, voteResultsContinue: false });
            break;
        case 'boss':
            renderBossByStage();
            toggleHostButtons({
                start: bossState.stage === 'intro',
                qa: bossState.stage === 'players_questions',
                voteFinish: false,
                voteResultsContinue: bossState.stage !== 'players_questions' && bossState.stage !== 'intro'
            });
            initVoteResultsContinueButton();
            break;
        case 'ended':
            clearTimer();
            renderEndedFromState();
            toggleHostButtons({ start: false, qa: false, voteFinish: false, voteResultsContinue: false });
            break;
    }

    if (phase === 'questions') {
        if (!gameState.isPaused && gameState.timeLeft > 0) {
            startLocalDisplayTimer(gameState.timeLeft);
        } else {
            clearTimer();
            updateTimerDisplay();
        }
    } else if (phase === 'boss') {
        if (bossState && bossState.stage === 'players_questions' &&
            !gameState.isPaused && gameState.timeLeft > 0) {
            startLocalDisplayTimer(gameState.timeLeft);
        } else {
            clearTimer();
            gameState.timeLeft = 0;
            updateTimerDisplay();
        }
    } else {
        clearTimer();
        gameState.timeLeft = 0;
        updateTimerDisplay();
    }

    if (!btnCorrect) {
        btnCorrect = document.getElementById('btn-correct');
    }
    if (!btnWrong) {
        btnWrong = document.getElementById('btn-wrong');
    }

    if (btnCorrect) {
        btnCorrect.onclick = null;
        btnCorrect.addEventListener('click', onCorrectClick);
    }
    if (btnWrong) {
        btnWrong.onclick = null;
        btnWrong.addEventListener('click', onWrongClick);
    }
}

function renderBossByStage() {
    switch (bossState.stage) {
        case 'intro':
            renderBossIntro();
            break;
        case 'players_questions':
            bossPhase = 'players';
            renderBossStage();
            break;
        case 'players_results':
            renderBossPlayersResults();
            break;
        case 'players_damage_summary':
            renderBossPlayersDamageSummary();
            break;
        case 'boss_attack_table':
            renderBossAttackTable();
            break;
        default:
            renderBossIntro();
            break;
    }
}

function toggleHostButtons({ start, qa, voteFinish, voteResultsContinue }) {
    if (btnStartRound)  btnStartRound.style.display  = start ? 'inline-block' : 'none';
    if (btnCorrect)     btnCorrect.style.display     = qa ? 'inline-block' : 'none';
    if (btnWrong)       btnWrong.style.display       = qa ? 'inline-block' : 'none';
    if (btnFinishVote)  btnFinishVote.style.display  = voteFinish ? 'inline-block' : 'none';

    const btnVoteResultsFooter = document.getElementById('btn-vote-results-continue-footer');
    if (btnVoteResultsFooter) {
        btnVoteResultsFooter.style.display = voteResultsContinue ? 'inline-block' : 'none';
    }
}

function renderWaitStage() {
    if (!gameContentEl) return;
    gameContentEl.innerHTML = `
        <div class="stage stage-wait">
            <h1>Подготовка к раунду</h1>
            <p>Ведущий может начать раунд. Игроки ожидают вопрос.</p>
        </div>
    `;
}

function renderBossIntro() {
    if (!gameContentEl) return;

    gameContentEl.innerHTML = `
        <div class="stage stage-boss-intro">
            <div style="margin-bottom:12px; font-size:22px; font-weight:700;">
                Последнее испытание | БОСС
            </div>
            <p style="font-size:14px; opacity:0.9; margin-bottom:12px;">
                Нанесите достаточно урона боссу, чтобы убить его, иначе команда погибнет.
            </p>
            <div style="margin-top:16px; font-size:18px; opacity:0.85;">
                Ожидание ведущего...
            </div>
        </div>
    `;
}

function renderQuestionsStage() {
    if (!gameContentEl) return;

    if (!questions.length) {
        gameContentEl.innerHTML = `
            <div class="stage stage-questions">
                <div class="question-title">Вопросы</div>
                <div class="question-text">
                    Список вопросов пуст. Добавьте вопросы в questions.json.
                </div>
            </div>
        `;
        return;
    }

    if (!currentAnsweringUserId) {
        initAnsweringOrder();
    }

    let targetName = 'неизвестному игроку';
    if (currentAnsweringUserId) {
        const card = document.querySelector(
            '.player-card.occupied[data-user-id="' + currentAnsweringUserId + '"]'
        );
        if (card) {
            const nameEl = card.querySelector('.player-slot-name');
            if (nameEl) {
                targetName = nameEl.textContent.trim();
            }
        }
    }

    let qIndex = null;

    if (typeof currentQuestionIndex === 'number' &&
        currentQuestionIndex >= 0 &&
        currentQuestionIndex < questions.length) {
        qIndex = currentQuestionIndex;
    } else {
        const allIndices = questions.map((_, idx) => idx);
        const available = allIndices.filter(idx => !usedQuestionIndices.includes(idx));

        if (!available.length) {
            gameContentEl.innerHTML = `
                <div class="stage stage-questions">
                    <div class="question-title">Вопросы</div>
                    <div class="question-text">
                        Все вопросы для этой комнаты уже использованы.
                    </div>
                </div>
            `;
            return;
        }

        qIndex = available[Math.floor(Math.random() * available.length)];
        currentQuestionIndex = qIndex;
        usedQuestionIndices.push(qIndex);
        saveUsedQuestionsOnServer();
        saveCurrentQuestionOnServer(qIndex);
    }

    const q = questions[qIndex];
    const isHost = !!gameState.isHost;

    gameContentEl.innerHTML = `
        <div class="stage stage-questions">
            <div class="question-title">Вопрос игроку: <strong>${targetName}</strong></div>
            <div class="question-text">${q.question}</div>
            ${
                isHost
                    ? `
                    <div class="question-answer" id="question-answer"
                         style="margin-top: 10px; font-size: 14px; opacity: 0.8;">
                        <span style="opacity:0.7; font-size:12px;">(Ответ виден только ведущему)</span><br>
                        Ответ: ${q.answer}
                    </div>
                    `
                    : ''
            }
        </div>
    `;
    highlightCurrentAnswering();
    if (gameState.isHost && currentAnsweringUserId) {
        saveCurrentAnsweringOnServer();
    }
}


// ======== ГОЛОСОВАНИЕ ========

function updateHostVoteMarks() {
    if (!gameState.isHost) return;

    document.querySelectorAll('.player-card').forEach(card => {
        card.classList.remove('voted-by-player');
    });

    Object.entries(hostVoteMap || {}).forEach(([voterIdStr, _targetId]) => {
        const voterId = parseInt(voterIdStr, 10);
        if (isNaN(voterId)) return;
        const card = document.querySelector('.player-card.occupied[data-user-id="' + voterId + '"]');
        if (!card) return;
        card.classList.add('voted-by-player');
    });
}

function fetchHostVoteMap() {
    if (!gameState.isHost) return Promise.resolve();

    return fetch(`/api/rooms/${gameState.roomId}/vote/map`, {
        method: 'GET',
        headers: { 'Content-Type': 'application/json' }
    })
        .then(r => r.json())
        .then(data => {
            if (!data.success) {
                console.warn('Ошибка получения карты голосов:', data.error);
                return;
            }
            hostVoteMap = data.votes || {};
            updateHostVoteMarks();

            if (data.finished) {
                gameState.phase = 'vote_results';
                setPhase('vote_results');
            }
        })
        .catch(err => {
            console.error('Ошибка /vote/map:', err);
        });
}

function restoreVoteStateFromServer() {
    return fetch(`/api/rooms/${gameState.roomId}/vote/map`, {
        method: 'GET',
        headers: { 'Content-Type': 'application/json' }
    })
        .then(r => r.json())
        .then(data => {
            if (!data.success) {
                console.warn('Ошибка получения карты голосов:', data.error);
                return;
            }

            const votes = data.votes || {};
            const finished = !!data.finished;

            if (gameState.isHost) {
                hostVoteMap = votes;
                updateHostVoteMarks();
            } else if (MY_USER_ID) {
                const key = String(MY_USER_ID);
                if (key in votes) {
                    hasVoted = true;
                    votedTargetId = votes[key];
                } else {
                    hasVoted = false;
                    votedTargetId = null;
                }
            }

            if (finished) {
                // результаты придут через /vote/state
            }
        })
        .catch(err => {
            console.error('Ошибка восстановления голосования с сервера:', err);
        });
}

function fetchVoteStateAndRenderResults() {
    fetch(`/api/rooms/${gameState.roomId}/vote/state`, {
        method: 'GET',
        headers: { 'Content-Type': 'application/json' }
    })
        .then(r => r.json())
        .then(data => {
            if (!data.success) {
                console.warn('Ошибка /vote/state:', data.error);
                setPhase('wait');
                return;
            }

            gameState.phase = data.phase || 'vote_results';
            const votesMap = data.votes || {};
            const victimId = data.victim_id;
            const victimSource = data.victim_source;

            if (gameState.isHost) {
                hostVoteMap = votesMap;
                updateHostVoteMarks();
            }

            renderVoteResultsFromVotesMap(votesMap, victimId, victimSource);

            if (gameState.isHost) {
                toggleHostButtons({ start: false, qa: false, voteFinish: false, voteResultsContinue: true });
                initVoteResultsContinueButton();
            } else {
                toggleHostButtons({ start: false, qa: false, voteFinish: false, voteResultsContinue: false });
            }
        })
        .catch(err => {
            console.error('Ошибка /vote/state:', err);
        });
}

function renderVoteResultsFromVotesMap(votesMap, victimIdFromServer, victimSource) {
    const counts = {};
    Object.values(votesMap || {}).forEach(targetId => {
        const tid = parseInt(targetId, 10);
        if (isNaN(tid)) return;
        counts[tid] = (counts[tid] || 0) + 1;
    });

    const entries = Object.entries(counts).map(([tidStr, count]) => ({
        targetId: parseInt(tidStr, 10),
        count
    }));

    const victimId = (typeof victimIdFromServer === 'number') ? victimIdFromServer : null;
    const hasVotes = entries.length > 0;
    const victimName = victimId != null ? getPlayerNameById(victimId) : null;

    let headerHtml = '';
    let centerHtml = '';
    let tableHtml = '';

    if (hasVotes) {
        const rows = entries.map(e => {
            const name = getPlayerNameById(e.targetId);
            return `
                <tr>
                    <td style="padding:4px 8px;">${name}</td>
                    <td style="padding:4px 8px; text-align:center;">${e.count}</td>
                </tr>
            `;
        }).join('');

        tableHtml = `
            <table style="margin:10px auto 0; font-size:14px; border-collapse:collapse; min-width:260px;">
                <thead>
                    <tr>
                        <th style="border-bottom:1px solid rgba(255,255,255,0.3); padding:4px 8px; text-align:left;">Игрок</th>
                        <th style="border-bottom:1px solid rgba(255,255,255,0.3); padding:4px 8px; text-align:center;">Голоса</th>
                    </tr>
                </thead>
                <tbody>
                    ${rows}
                </tbody>
            </table>
        `;
    }

    if (!hasVotes && victimSource === 'no_votes_random') {
        headerHtml = `
            <p style="margin-top:8px; font-size:15px; font-weight:600;">
                Никто не проголосовал, поэтому выбирается случайный игрок.
            </p>
        `;

        if (victimName) {
            centerHtml = `
                <div style="margin-top:20px; font-size:18px; font-weight:600; text-align:center;">
                    Случайный игрок — <span style="color:#ffeb3b;">${victimName}</span>, к сожалению, мы с ним прощаемся.
                </div>
            `;
        }
    } else if (hasVotes && victimSource === 'majority') {
        const victimCount = counts[victimId] || 0;
        headerHtml = `
            <p style="margin-top:8px; font-size:15px; font-weight:600;">
                Большинство голосов у ${victimName ? victimName : ('игрока ' + victimId)} — ${victimCount}.
                Этот игрок нас покидает.
            </p>
        `;
    } else if (hasVotes && victimSource === 'tie_random') {
        headerHtml = `
            <p style="margin-top:8px; font-size:14px; font-weight:600;">
                Равное количество голосов, в таком случае выбирается случайный игрок из тех, у кого больше всего голосов.
            </p>
        `;

        if (victimName) {
            centerHtml = `
                <div style="margin-top:12px; font-size:16px; text-align:center;">
                    Случайный игрок — <span style="color:#ffeb3b;">${victimName}</span>, скоро увидимся!
                </div>
            `;
        }
    } else {
        if (!hasVotes) {
            headerHtml = `
                <p style="margin-top:8px; font-size:14px; opacity:0.9;">
                    Не было отдано ни одного голоса.
                </p>
            `;
        } else {
            headerHtml = `
                <p style="margin-top:8px; font-size:14px; opacity:0.9;">
                    Итоги голосования:
                </p>
            `;
        }
    }

    if (!gameContentEl) return;

    gameContentEl.innerHTML = `
        <div class="stage stage-vote-result">
            <h2>Результаты голосования</h2>
            ${headerHtml}
            ${tableHtml}
            ${centerHtml}
        </div>
    `;
}

function renderVoteStage() {
    if (!gameContentEl) return;

    if (gameState.isHost) {
        gameContentEl.innerHTML = `
            <div class="stage stage-vote">
                <h2>Голосование</h2>
                <p class="vote-warning">
                    Переголосовать нельзя! Делайте выбор с умом.
                </p>
                <p style="font-size:14px; opacity:0.85; margin-top:8px;">
                    Игроки голосуют за изгнание. Вы можете завершить голосование кнопкой
                    <strong>"Завершить голосование"</strong> ниже.
                </p>
                <p style="font-size:13px; opacity:0.8; margin-top:8px;">
                    У карточек игроков, которые уже отдали голос, слева видна зелёная полоса.
                </p>
            </div>
        `;
        updateHostVoteMarks();
        return;
    }

    if (hasVoted && votedTargetId !== null) {
        const targetName = getPlayerNameById(votedTargetId);
        gameContentEl.innerHTML = `
            <div class="stage stage-vote">
                <h2>Голосование</h2>
                <p style="margin-top:10px; font-size:16px;">
                    Вы проголосовали за: <strong>${targetName}</strong>.
                </p>
                <p style="margin-top:8px; font-size:14px; opacity:0.85;">
                    Ожидайте, пока остальные игроки проголосуют.
                </p>
            </div>
        `;
        return;
    }

    const aliveIds = Object.keys(playersInfo || {})
        .map(id => parseInt(id, 10))
        .filter(id => {
            const info = playersInfo[id];
            if (!info || info.is_dead) return false;
            // лидер с защитой не может быть целью голосования
            if (isLeaderProtected(id)) return false;
            return true;
        });

    let rowsHtml = '';

    if (aliveIds.length) {
        aliveIds.forEach(id => {
            const info = playersInfo[id];
            if (!info || info.is_dead) return;
            if (MY_USER_ID && id === MY_USER_ID) return;

            const name = getPlayerNameById(id);

            rowsHtml += `
                <div class="vote-row-container">
                    <div class="vote-row">
                        <span class="vote-player-name">${name}</span>
                        <button type="button"
                                class="btn btn-danger btn-small vote-kill-btn"
                                data-target-id="${id}">
                            Убить
                        </button>
                    </div>
                </div>
            `;
        });
    }

    if (!rowsHtml) {
        rowsHtml = '<p style="margin-top:8px;">Нет живых игроков, за которых можно проголосовать.</p>';
    }

    gameContentEl.innerHTML = `
        <div class="stage stage-vote">
            <h2>Голосование</h2>
            <p class="vote-warning">
                Переголосовать нельзя! Делайте выбор с умом.
            </p>
            <p style="font-size:14px; opacity:0.85;">
                Выберите одного игрока, за которого хотите проголосовать.
                После отправки голос изменить нельзя.
            </p>
            <div class="vote-list">
                ${rowsHtml}
            </div>
        </div>
    `;

    if (!gameState.isHost && MY_USER_ID && !hasVoted) {
        document.querySelectorAll('.vote-kill-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                if (hasVoted) return;

                const targetIdStr = btn.getAttribute('data-target-id');
                if (!targetIdStr) return;
                const targetId = parseInt(targetIdStr, 10);
                if (isNaN(targetId)) return;

                fetch(`/api/rooms/${gameState.roomId}/vote`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ target_user_id: targetId })
                })
                    .then(r => r.json())
                    .then(data => {
                        if (!data.success) {
                            if (data.error === 'already voted') {
                                hasVoted = true;
                                return restoreVoteStateFromServer().then(() => {
                                    renderVoteStage();
                                });
                            }
                            if (data.error === 'vote finished') {
                                fetchVoteStateAndRenderResults();
                                return;
                            }
                            if (data.error === 'self_vote_not_allowed') {
                                alert('Голосовать за себя нельзя.');
                                return;
                            }
                            alert('Голос не принят: ' + (data.error || 'ошибка'));
                            return;
                        }

                        hasVoted = true;
                        votedTargetId = targetId;

                        if (data.auto_finished) {
                            fetchVoteStateAndRenderResults();
                            return;
                        }

                        renderVoteStage();
                    })
                    .catch(err => {
                        console.error('Ошибка /vote:', err);
                        alert('Ошибка при голосовании. Попробуйте ещё раз.');
                    });
            });
        });
    }
}

function renderVoteResultsStageFromServer() {
    fetchVoteStateAndRenderResults();
}

function getPlayerNameById(userId) {
    const card = document.querySelector('.player-card.occupied[data-user-id="' + userId + '"]');
    if (card) {
        const nameEl = card.querySelector('.player-slot-name');
        if (nameEl) return nameEl.textContent.trim();
    }
    return `Игрок ${userId}`;
}


// ======== ЛОКАЦИИ ========

function ensureRoundRandomLocation() {
    if (gameState.currentRound >= gameState.totalRounds) {
        roundRandomLocationId = null;
        return;
    }

    if (roundRandomLocationId) return;

    const used = Array.isArray(gameState.usedLocations)
        ? gameState.usedLocations.map(String)
        : [];

    // Берём все эффект‑локации, которые ещё не были выбраны через "Перейти в локацию"
    const effectLocations = locations.filter(loc =>
        loc.type === 'effect' && !used.includes(String(loc.id))
    );

    if (!effectLocations.length) {
        roundRandomLocationId = null;
        return;
    }

    // Отфильтруем по условиям, которые фронт умеет проверить
    const available = effectLocations.filter(loc => checkLocationConditions(loc));

    if (!available.length) {
        roundRandomLocationId = null;
        return;
    }

    const randomLocation = available[Math.floor(Math.random() * available.length)];
    roundRandomLocationId = randomLocation.id;

    if (gameState.isHost) {
        saveCurrentLocationOnServer(null, false, roundRandomLocationId);
    }
}

function checkLocationConditions(loc) {
    if (!loc) return false;
    const id = loc.id;

    const alive = Object.entries(playersInfo || {}).map(([uid, p]) => ({
        user_id: parseInt(uid, 10),
        ...p
    })).filter(p => p && !p.is_dead);
    const dead  = Object.values(playersInfo || {}).filter(p => p && p.is_dead);

    const aliveCount = alive.length;
    const deadCount  = dead.length;
    const totalPlayers = aliveCount + deadCount;

    const totalScore = Object.values(playersInfo || {}).reduce((sum, p) => sum + (p.score || 0), 0);

    const rs = gameState.roundStats || {};
    const rounds = rs.rounds || {};

    switch (id) {
        case 'holy_spring':
            // В живых не менее половины команды
            return totalPlayers > 0 && aliveCount >= Math.ceil(totalPlayers / 2);

        case 'stone_altar':
            // В живых не менее трёх игроков
            return aliveCount >= 3;

        case 'alchemy_lab':
            // В живых не менее четырёх игроков
            return aliveCount >= 4;

        case 'ancient_library': {
            // У команды суммарно не менее 15 очков (считаем только живых игроков)
            const teamScoreAlive = alive.reduce((sum, p) => sum + (p.score || 0), 0);
            return teamScoreAlive >= 15;
        }

        case 'trial_chamber':
            // В живых не менее трёх игроков
            return aliveCount >= 3;

        case 'survivors_barracks':
            // Погиб не более одного игрока
            return deadCount <= 1;

        case 'leader_throne': {
            // Явный лидер по очкам: отрыв ≥5 (или единственный с ≥5)
            const arr = alive.map(p => ({
                uid: p.user_id,
                score: p.score || 0
            }));
            if (!arr.length) return false;
            arr.sort((a, b) => b.score - a.score);
            if (arr.length === 1) {
                return arr[0].score >= 5;
            }
            return (arr[0].score - arr[1].score) >= 5;
        }

        case 'despair_hall': {
            // Командные очки <15 и живых не более половины игроков
            if (totalPlayers === 0) return false;
            const half = totalPlayers / 2;
            return totalScore < 15 && aliveCount <= half;
        }

        case 'initiation_circle':
            // Есть хотя бы один живой игрок с ≥5 очков (проверка "ни разу не умирал" — на бэке)
            return alive.some(p => (p.score || 0) >= 5);

        // ===== Локации, завязанные на round_stats / логи =====

        case 'echo_room': {
            // В предыдущем раунде суммарно ≥7 неверных ответов по команде
            const prev = gameState.currentRound - 1;
            if (prev < 1) return false;
            const prevEntry = rounds[String(prev)] || {};
            const wa = prevEntry.wrong_answers_per_user || {};
            let sumWrong = 0;
            Object.values(wa).forEach(v => {
                const n = parseInt(v, 10);
                if (!isNaN(n)) sumWrong += n;
            });
            return sumWrong >= 7;
        }

        case 'forgotten_debt': {
            // Был хотя бы один обмен
            return (rs.exchanges_total || 0) >= 1;
        }

        case 'shattered_obelisk': {
            // total_team_score > 10
            return totalScore > 10;
        }

        case 'silent_tower': {
            // В предыдущем раунде никто не заработал очков за правильные ответы
            const prev = gameState.currentRound - 1;
            if (prev < 1) return false;
            const prevEntry = rounds[String(prev)] || {};
            const se = prevEntry.score_earned_this_round || {};
            const sumEarned = Object.values(se).reduce((s, v) => s + (parseFloat(v) || 0), 0);
            return sumEarned === 0;
        }

        case 'bandit_camp': {
            // живых ≥3 и хотя бы у трёх игроков ≥3 очков
            if (aliveCount < 3) return false;
            const richCount = alive.filter(p => (p.score || 0) >= 3).length;
            return richCount >= 3;
        }

        case 'paranoia_den': {
            // прошло не менее двух голосований
            return (rs.votes_total || 0) >= 2;
        }

        case 'secrets_vault': {
            // есть живой игрок, который ещё ни разу не был целью голосования
            const vd = gameState.voteData || {};
            const votes = vd.votes || {};
            const targets = new Set(
                Object.values(votes)
                    .map(v => parseInt(v, 10))
                    .filter(id2 => !isNaN(id2))
            );
            return alive.some(p => !targets.has(p.user_id));
        }

        case 'echo_cave': {
            // В предыдущем раунде ≥6 правильных ответов
            const prev = gameState.currentRound - 1;
            if (prev < 1) return false;
            const prevEntry = rounds[String(prev)] || {};
            const correct = prevEntry.correct_answers || 0;
            return correct >= 6;
        }

        case 'shadow_bazaar': {
            // В лавке было не менее двух покупок
            return (rs.shop_buys_total || 0) >= 2;
        }

        case 'traitor_bunker':
            // Бункер предателей — было хотя бы одно голосование
            return (rs.votes_total || 0) >= 1;

        case 'shop':
            return true;

        default:
            return true;
    }
}

function renderLocationStage() {
    if (!gameContentEl) return;
    const isHost = !!gameState.isHost;

    if (gameState.currentRound >= gameState.totalRounds) {
        if (isShopLocation) {
            enterShopLocation();
            return;
        }

        const shopBlockHtml = `
            <div style="flex:1; min-width:260px; background:rgba(0,0,0,0.5); border-radius:14px; padding:12px 14px;">
                <div style="font-size:18px; font-weight:600; margin-bottom:8px;">
                    Локация: Лавка (обязательная)
                </div>
                <p><strong>Описание:</strong> Перед боем с боссом команда может покупать артефакты за очки.</p>
                ${isHost ? `
                    <button id="btn-choose-shop" class="btn btn-primary" style="margin-top:10px;">
                        Перейти в лавку
                    </button>
                ` : `
                    <p style="margin-top:8px; font-size:13px; opacity:0.8;">
                        Ожидаем решения ведущего...
                    </p>
                `}
            </div>
        `;

        gameContentEl.innerHTML = `
            <div class="stage stage-location">
                <h2>Выбор локации перед боссом</h2>
                <div style="display:flex; gap:16px; margin-top:14px; flex-wrap:wrap;">
                    ${shopBlockHtml}
                </div>
            </div>
        `;
        if (isHost) {
            const btnShop = document.getElementById('btn-choose-shop');
            if (btnShop) {
                btnShop.addEventListener('click', () => {
                    isShopLocation    = true;
                    currentLocationId = null;
                    saveCurrentLocationOnServer(null, true, null);
                    enterShopLocation();
                });
            }
        }
        return;
    }

    if (isShopLocation) {
        enterShopLocation();
        return;
    }

    if (currentLocationId && !isShopLocation) {
        const loc = locations.find(l => l.id === currentLocationId) || null;
        if (loc) {
            enterLocation(loc);
            return;
        }
    }

    ensureRoundRandomLocation();
    let randomLocation = null;
    if (roundRandomLocationId) {
        randomLocation = locations.find(loc => loc.id === roundRandomLocationId) || null;
    }

    let locationBlockHtml = '';
    if (randomLocation) {
        const conditionsText = randomLocation.conditions || 'Нет специальных условий.';
        const conditionsOk = checkLocationConditions(randomLocation);

        const disabledAttr = isHost && !conditionsOk ? 'disabled' : '';
        const disabledClass = isHost && !conditionsOk ? 'btn-disabled' : '';

        locationBlockHtml = `
            <div style="flex:1; min-width:260px; background:rgba(0,0,0,0.5); border-radius:14px; padding:12px 14px;">
                <div style="font-size:18px; font-weight:600; margin-bottom:4px;">
                    ${randomLocation.name}
                </div>
                <div style="font-size:13px; opacity:0.9; margin-top:2px;">
                    <strong>Условия входа:</strong> ${conditionsText}
                </div>
                <div style="font-size:14px; opacity:0.85; margin-top:6px;">
                    Выберите эту локацию, чтобы узнать её эффект.
                </div>
                ${isHost ? `
                    <button id="btn-choose-location"
                            class="btn btn-primary ${disabledClass}"
                            style="margin-top:10px;"
                            ${disabledAttr}>
                        Перейти в локацию
                    </button>
                    ${!conditionsOk ? `
                        <div style="margin-top:6px; font-size:12px; color:#ffb74d;">
                            Условия входа не выполнены, войти нельзя.
                        </div>` : ''}
                ` : `
                    <p style="margin-top:8px; font-size:13px; opacity:0.8;">
                        Ожидаем решения ведущего...
                    </p>
                `}
            </div>
        `;
    } else {
        locationBlockHtml = `
            <div style="flex:1; min-width:260px; background:rgba(0,0,0,0.5); border-radius:14px; padding:12px 14px;">
                <div style="font-size:18px; font-weight:600; margin-bottom:8px;">
                    Локации недоступны
                </div>
                <p>Файл locations.json пуст или в нём нет effect-локаций.</p>
            </div>
        `;
    }

    const shopBlockHtml = `
        <div style="flex:1; min-width:260px; background:rgba(0,0,0,0.5); border-radius:14px; padding:12px 14px;">
            <div style="font-size:18px; font-weight:600; margin-bottom:8px;">
                Локация: Лавка
            </div>
            <p><strong>Описание:</strong> Игроки могут покупать артефакты за очки и передавать очки.</p>
            <p><strong>Примеры артефактов:</strong> Глаз Предвидения, Сердце Храбрости,
                Зелье воскрешения, Маска Незаметности, Легендарный Клинок.</p>
            ${isHost ? `
                <button id="btn-choose-shop" class="btn btn-primary" style="margin-top:10px;">
                    Перейти в лавку
                </button>
            ` : `
                <p style="margin-top:8px; font-size:13px; opacity:0.8;">
                    Ожидаем решения ведущего...
                </p>
            `}
        </div>
    `;

    gameContentEl.innerHTML = `
        <div class="stage stage-location">
            <h2>Выбор: локация или лавка</h2>
            <div style="display:flex; gap:16px; margin-top:14px; flex-wrap:wrap;">
                ${locationBlockHtml}
                ${shopBlockHtml}
            </div>
        </div>
    `;

    if (isHost) {
        const btnLoc  = document.getElementById('btn-choose-location');
        const btnShop = document.getElementById('btn-choose-shop');

        if (btnLoc && randomLocation) {
            const conditionsOk = checkLocationConditions(randomLocation);
            if (conditionsOk) {
                btnLoc.addEventListener('click', () => {
                    isShopLocation    = false;
                    currentLocationId = randomLocation.id;

                    // помечаем локацию как использованную (мы в неё зашли)
                    if (!Array.isArray(gameState.usedLocations)) {
                        gameState.usedLocations = [];
                    }
                    const locIdStr = String(randomLocation.id);
                    if (!gameState.usedLocations.map(String).includes(locIdStr)) {
                        gameState.usedLocations.push(locIdStr);
                    }

                    saveCurrentLocationOnServer(currentLocationId, false, roundRandomLocationId);
                    enterLocation(randomLocation);
                });
            }
        }

        if (btnShop) {
            btnShop.addEventListener('click', () => {
                isShopLocation    = true;
                currentLocationId = null;
                saveCurrentLocationOnServer(null, true, null);
                enterShopLocation();
            });
        }
    }
}

function enterLocation(locationObj) {
    const isHost = !!gameState.isHost;

    gameContentEl.innerHTML = `
        <div class="stage stage-location-detail">
            <h2>${locationObj.name}</h2>
            <p style="margin-top:8px;"><strong>Условия входа:</strong> ${locationObj.conditions}</p>
            <p><strong>Преимущества:</strong> ${locationObj.benefit}</p>
            <p><strong>Штраф:</strong> ${locationObj.penalty}</p>
            <p style="margin-top:12px; font-size:13px; opacity:0.85;">
                Игроки обсуждают, стоит ли принимать эффект этой локации.
            </p>
            ${isHost ? `
                <div style="margin-top:16px; display:flex; gap:8px; justify-content:center; flex-wrap:wrap;">
                    <button id="btn-location-take" class="btn btn-success">Взять</button>
                    <button id="btn-location-skip" class="btn btn-danger">Пропустить</button>
                </div>
            ` : `
                <p style="margin-top:12px; font-size:13px; opacity:0.8;">
                    Ожидаем решения ведущего...
                </p>
            `}
        </div>
    `;

    if (isHost) {
        const btnTake = document.getElementById('btn-location-take');
        const btnSkip = document.getElementById('btn-location-skip');

        btnTake.addEventListener('click', () => {
            const id = locationObj.id;

            // определяем требования к целям для конкретных локаций
            if (['ancient_library', 'trial_chamber', 'shattered_obelisk'].includes(id)) {
                // одна цель — только живой игрок, не лидер с защитой
                showPlayerSelectModal({
                    title: `Выбор игрока для: ${locationObj.name}`,
                    description: 'Выберите живого игрока для применения эффекта локации.',
                    filterFn: (uid, info) => !info.is_dead && !isLeaderProtected(uid),
                    onSelect: (uid) => applyLocationEffects(id, uid)
                });
            } else if (id === 'stone_altar' || id === 'alchemy_lab') {
                // Каменный алтарь и Лаборатория алхимии: можно выбрать И живого, И мёртвого (но не лидера под защитой)
                showPlayerSelectModal({
                    title: `${locationObj.name} — выбор игрока`,
                    description: 'Выберите живого или мёртвого игрока для восстановления или воскрешения.',
                    filterFn: (uid, info) => !isLeaderProtected(uid),
                    onSelect: (uid) => applyLocationEffects(id, uid)
                });
            } else if (id === 'initiation_circle') {
                // два игрока: донор (живой, score>=5, не лидер_protected) и воскрешаемый (мёртвый)
                chooseInitiationCircleTargets(id);
            } else if (id === 'shadow_bazaar') {
                // два живых игрока, оба не leader_protected
                chooseShadowBazaarTargets(id);
            } else {
                // локации без выбора или с чисто командным эффектом
                applyLocationEffects(id, null);
            }
        });

        btnSkip.addEventListener('click', () => {
            goToNextRound();
        });
    }
}

// вспомогательная функция выбора двух целей для Круга посвящения
function chooseInitiationCircleTargets(locationId) {
    const donors = [];
    const revivedCandidates = [];
    Object.entries(playersInfo || {}).forEach(([idStr, info]) => {
        const uid = parseInt(idStr, 10);
        if (!info) return;
        if (!info.is_dead && (info.score || 0) >= 5 && !isLeaderProtected(uid)) {
            donors.push({ uid, info });
        }
        if (info.is_dead) {
            revivedCandidates.push({ uid, info });
        }
    });

    if (!donors.length || !revivedCandidates.length) {
        alert('Недостаточно подходящих игроков для Круга посвящения (нужен живой с ≥5 очков и мёртвый).');
        return;
    }

    let chosenDonorId = null;
    let chosenRevivedId = null;

    showPlayerSelectModal({
        title: 'Круг посвящения — выбор донора',
        description: 'Выберите живого игрока с ≥5 очков, который пожертвует очки.',
        filterFn: (uid, info) => {
            return !info.is_dead && (info.score || 0) >= 5 && !isLeaderProtected(uid);
        },
        onSelect: (donorUid) => {
            chosenDonorId = donorUid;
            showPlayerSelectModal({
                title: 'Круг посвящения — выбор воскресаемого',
                description: 'Выберите мёртвого игрока, которого воскресим с 1 HP.',
                filterFn: (uid, info) => info.is_dead,
                onSelect: (revUid) => {
                    chosenRevivedId = revUid;
                    applyLocationEffects(locationId, chosenDonorId, chosenRevivedId);
                }
            });
        }
    });
}

// вспомогательная функция выбора двух целей для Теневого базара
function chooseShadowBazaarTargets(locationId) {
    let donorId = null;
    let ownerId = null;

    showPlayerSelectModal({
        title: 'Теневой базар — донор очков',
        description: 'Выберите живого игрока, который отдаст до 5 своих очков.',
        filterFn: (uid, info) => !info.is_dead && !isLeaderProtected(uid),
        onSelect: (uid) => {
            donorId = uid;
            showPlayerSelectModal({
                title: 'Теневой базар — владелец контракта',
                description: 'Выберите живого игрока, который получит Теневой контракт.',
                filterFn: (uid2, info2) => !info2.is_dead && !isLeaderProtected(uid2),
                onSelect: (uid2) => {
                    ownerId = uid2;
                    fetch(`/api/rooms/${gameState.roomId}/location/apply`, {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            location_id: locationId,
                            target_user_id: donorId,
                            extra_target_user_id: ownerId
                        })
                    })
                        .then(r => r.json())
                        .then(data => {
                            if (!data.success) {
                                if (data.error === 'conditions_not_met') {
                                    alert('Условия входа в эту локацию не выполнены. Выберите другую локацию или лавку.');
                                } else {
                                    alert('Не удалось применить эффект локации: ' + (data.error || 'ошибка'));
                                }
                                return;
                            }
                            if (data.player_items) {
                                playerItems = data.player_items;
                                updateAllPlayerItemsFromState();
                            }
                            if (data.player_debuffs) {
                                playerDebuffs = data.player_debuffs;
                                updateEffectsPillsFromState();
                            }
                            fetchAndApplyRoomState();
                            goToNextRound();
                        })
                        .catch(err => {
                            console.error('Ошибка /location/apply (shadow_bazaar):', err);
                            alert('Ошибка при применении локации.');
                        });
                }
            });
        }
    });
}

function applyLocationEffects(locationId, targetUserId, extraTargetUserId = null) {
    if (!gameState.isHost) return;

    const payload = { location_id: locationId };
    if (targetUserId != null) {
        payload.target_user_id = targetUserId;
    }
    if (extraTargetUserId != null) {
        payload.extra_target_user_id = extraTargetUserId;
    }

    fetch(`/api/rooms/${gameState.roomId}/location/apply`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
    })
        .then(r => r.json())
        .then(data => {
            if (!data.success) {
                if (data.error === 'conditions_not_met') {
                    alert('Условия входа в эту локацию не выполнены. Выберите другую локацию или лавку.');
                } else {
                    alert('Не удалось применить эффект локации: ' + (data.error || 'ошибка'));
                }
                return;
            }

            if (data.player_items) {
                playerItems = data.player_items;
                updateAllPlayerItemsFromState();
            }
            if (data.player_debuffs) {
                playerDebuffs = data.player_debuffs;
                updateEffectsPillsFromState();
            }

            fetchAndApplyRoomState();
            goToNextRound();
        })
        .catch(err => {
            console.error('Ошибка /location/apply:', err);
            alert('Ошибка при применении локации. Попробуйте ещё раз.');
        });
}

function enterShopLocation() {
    const isHost = !!gameState.isHost;

    const renderShop = () => {
        const shopStock = currentShopStock || [];
        let itemsHtml = '';

        if (!shopStock.length) {
            itemsHtml = '<p>В лавке сейчас нет доступных товаров.</p>';
        } else {
            itemsHtml = shopStock.map(item => `
                <div class="shop-item" data-item-id="${item.id}">
                    <div class="shop-item-main">
                        <div class="shop-item-name">${item.name}</div>
                        <div class="shop-item-desc">${item.description}</div>
                        <div class="shop-item-meta">
                            <span>Цена: ${item.price} очков</span>
                            <span>Кол-во: <span class="shop-item-count">${item.count}</span></span>
                        </div>
                    </div>
                    ${isHost ? `
                        <button class="btn btn-secondary btn-small shop-buy-btn">
                            Купить
                        </button>
                    ` : ''}
                </div>
            `).join('');
        }

        gameContentEl.innerHTML = `
            <div class="stage stage-shop-location">
                <h2>Локация: Лавка</h2>
                <p style="margin-top:8px; font-size:13px; opacity:0.85;">
                    Ведущий может покупать предметы и раздавать их игрокам.
                </p>
                <div class="shop-items-list">
                    ${itemsHtml}
                </div>
                ${isHost ? `
                    <div style="margin-top:14px; display:flex; gap:8px; justify-content:center; flex-wrap:wrap;">
                        <button id="btn-shop-exchange" class="btn btn-primary">
                            Обмен очков
                        </button>
                        <button id="btn-shop-next-round" class="btn btn-success">
                            Продолжить (следующий раунд)
                        </button>
                    </div>
                ` : `
                    <p style="margin-top:12px; font-size:13px; opacity:0.8;">
                        Ожидаем действий ведущего...
                    </p>
                `}
            </div>
        `;

        if (isHost) {
            document.querySelectorAll('.shop-item').forEach(itemEl => {
                const countSpan = itemEl.querySelector('.shop-item-count');
                const btn = itemEl.querySelector('.shop-buy-btn');
                if (!countSpan || !btn) return;

                const count = parseInt(countSpan.textContent, 10);
                if (!isNaN(count) && count <= 0) {
                    btn.disabled = true;
                    itemEl.classList.add('shop-item-empty');
                }
            });

            document.querySelectorAll('.shop-buy-btn').forEach(btn => {
                btn.addEventListener('click', () => {
                    const itemEl = btn.closest('.shop-item');
                    if (!itemEl) return;
                    const itemId = itemEl.getAttribute('data-item-id');
                    const item = currentShopStock.find(i => i.id === itemId);
                    if (!item) return;

                    showPlayerSelectModal({
                        title: `Купить: ${item.name}`,
                        description: `Выберите игрока, который купит и получит "${item.name}".`,
                        filterFn: (uid, info) => !info.is_dead, // лидер может покупать
                        onSelect: (uid) => {
                            const info = playersInfo[uid];
                            if (!info) {
                                alert('Не найдено состояние игрока.');
                                return;
                            }
                            if (info.score < item.price) {
                                alert(`У игрока недостаточно очков (нужно ${item.price}).`);
                                return;
                            }

                            fetch(`/api/rooms/${gameState.roomId}/shop/buy`, {
                                method: 'POST',
                                headers: { 'Content-Type': 'application/json' },
                                body: JSON.stringify({
                                    item_id: item.id,
                                    user_id: uid,
                                    price: item.price
                                })
                            })
                                .then(r => r.json())
                                .then(data => {
                                    if (!data.success) {
                                        alert('Покупка не удалась: ' + (data.error || 'ошибка'));
                                        return;
                                    }

                                    playersInfo[uid] = playersInfo[uid] || {};
                                    playersInfo[uid].score = data.score;
                                    updatePlayerCardsFromState();

                                    playerItems[uid] = playerItems[uid] || [];
                                    playerItems[uid].push(item.id);
                                    updateAllPlayerItemsFromState();

                                    const stockItem = currentShopStock.find(s => s.id === item.id);
                                    if (stockItem) {
                                        stockItem.count = data.count_left;
                                    }

                                    const countSpan = itemEl.querySelector('.shop-item-count');
                                    if (countSpan) {
                                        countSpan.textContent = data.count_left;
                                        if (data.count_left <= 0) {
                                            btn.disabled = true;
                                            itemEl.classList.add('shop-item-empty');
                                        }
                                    }
                                })
                                .catch(err => {
                                    console.error('Ошибка запроса /shop/buy:', err);
                                    alert('Ошибка при покупке. Попробуйте ещё раз.');
                                });
                        }
                    });
                });
            });

            const btnNext = document.getElementById('btn-shop-next-round');
            if (btnNext) {
                btnNext.addEventListener('click', () => {
                    goToNextRound();
                });
            }

            const btnExchange = document.getElementById('btn-shop-exchange');
            if (btnExchange) {
                btnExchange.addEventListener('click', () => {
                    showExchangeModal();
                });
            }
        }
    };

    if (currentShopStock) {
        renderShop();
        return;
    }

    if (isHost) {
        fetch(`/api/rooms/${gameState.roomId}/shop/init-stock`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' }
        })
            .then(r => r.json())
            .then(data => {
                if (!data.success) {
                    console.warn('Ошибка инициализации лавки:', data.error);
                    gameContentEl.innerHTML = '<p>Ошибка загрузки ассортимента лавки.</p>';
                } else {
                    currentShopStock = Array.isArray(data.stock) ? data.stock : [];
                    renderShop();
                }
            })
            .catch(err => {
                console.error('Ошибка /shop/init-stock:', err);
                gameContentEl.innerHTML = '<p>Ошибка загрузки ассортимента лавки.</p>';
            });

    } else {
        gameContentEl.innerHTML = `
            <div class="stage stage-shop-location">
                <h2>Локация: Лавка</h2>
                <p style="margin-top:8px; font-size:13px; opacity:0.85;">
                    Ожидаем, пока ведущий откроет лавку и создаст ассортимент...
                </p>
            </div>
        `;
    }
}

function goToNextRound() {
    clearTimer();

    currentLocationId     = null;
    isShopLocation        = false;
    roundRandomLocationId = null;
    currentShopStock      = null;

    if (!gameState.isHost) {
        gameState.phase = 'wait';
        setPhase('wait');
        return;
    }

    fetch(`/api/rooms/${gameState.roomId}/next-round`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' }
    })
        .then(r => r.json())
        .then(data => {
            if (!data.success) {
                console.warn('Ошибка при переходе к следующему раунду:', data.error);
                return;
            }

            gameState.currentRound = data.current_round;
            gameState.phase        = data.phase;

            updateRoundDisplay();
            setRoundBackground(gameState.currentRound);

            if (data.phase === 'wait') {
                setPhase('wait');
            } else if (data.phase === 'boss') {
                resetScoresForBossRound();
                gameState.timeLeft = 60;
                bossState.stage = 'intro';
                setPhase('boss');
            }
        })
        .catch(err => console.error('Ошибка /next-round:', err));
}


// ======== БОСС: ПОДФАЗЫ ========

function handleBossContinue() {
    if (!gameState.isHost) return;

    switch (bossState.stage) {
        case 'players_results':
            bossState.stage = 'players_damage_summary';
            saveBossStateOnServer({
                stage: 'players_damage_summary',
                boss_hp: bossHp,
                boss_round: bossRound,
                last_round_damage: bossState.last_round_damage || 0
            });
            renderBossPlayersDamageSummary();
            break;

        case 'players_damage_summary': {
            if (bossHp <= 0) {
                fetch(`/api/rooms/${gameState.roomId}/boss/finish`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' }
                })
                    .then(r => r.json())
                    .then(data => {
                        if (!data.success) {
                            console.warn('Ошибка /boss/finish:', data.error);
                            return;
                        }

                        if (data.ended) {
                            gameState.phase = 'ended';
                            setPhase('ended');
                        } else {
                            bossRound = data.boss_round;
                            bossHp    = data.boss_hp;
                            bossState.stage = 'intro';
                            gameState.phase = 'boss';
                            gameState.timeLeft = 60;
                            updateBossHpBar();
                            setPhase('boss');
                        }
                    })
                    .catch(err => {
                        console.error('Ошибка /boss/finish:', err);
                    });
                break;
            }

            fetch(`/api/rooms/${gameState.roomId}/boss/attack`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' }
            })
                .then(r => r.json())
                .then(data => {
                    if (!data.success) {
                        console.warn('Ошибка /boss/attack:', data.error);
                        return;
                    }

                    const results = data.attack_results || [];
                    results.forEach(r2 => {
                        const info = playersInfo[r2.user_id] || {};
                        info.hp = r2.hp_after;
                        info.is_dead = r2.is_dead;
                        playersInfo[r2.user_id] = info;
                    });
                    updatePlayerCardsFromState();

                    bossState.stage = 'boss_attack_table';
                    bossState.attack_results = results;
                    renderBossAttackTable();
                })
                .catch(err => {
                    console.error('Ошибка /boss/attack:', err);
                });
            break;
        }

        case 'boss_attack_table':
            fetch(`/api/rooms/${gameState.roomId}/boss/finish`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' }
            })
                .then(r => r.json())
                .then(data => {
                    if (!data.success) {
                        console.warn('Ошибка /boss/finish:', data.error);
                        return;
                    }

                    if (data.ended) {
                        gameState.phase = 'ended';
                        setPhase('ended');
                    } else {
                        bossRound = data.boss_round;
                        bossHp    = data.boss_hp;
                        bossState.stage = 'intro';
                        gameState.phase = 'boss';
                        gameState.timeLeft = 60;
                        updateBossHpBar();
                        setPhase('boss');
                    }
                })
                .catch(err => {
                    console.error('Ошибка /boss/finish:', err);
                });
            break;
    }
}

function renderBossStage() {
    if (!gameContentEl) return;

    gameContentEl.innerHTML = `
        <div class="stage stage-boss">
            <div id="boss-question-container"></div>
        </div>
    `;

    const bossQuestionContainer = document.getElementById('boss-question-container');
    if (!bossQuestionContainer) return;

    const savedGameContent = gameContentEl;
    gameContentEl = bossQuestionContainer;
    renderQuestionsStage();
    gameContentEl = savedGameContent;
}

function renderBossPlayersResults() {
    if (!gameContentEl) return;

    const list = bossState.damage_by_player || [];

    let rows = '';
    if (list.length) {
        rows = list.map(item => {
            const name = getPlayerNameById(item.user_id);
            const slotText = item.slot ? `${item.slot}` : '';
            return `
                <tr>
                    <td style="padding:4px 8px; text-align:center;">${slotText}</td>
                    <td style="padding:4px 8px;">${name}</td>
                    <td style="padding:4px 8px; text-align:center;">${item.score}</td>
                </tr>
            `;
        }).join('');
    } else {
        rows = `
            <tr>
                <td colspan="3" style="padding:6px 8px; text-align:center; opacity:0.8;">
                    Нет живых игроков.
                </td>
            </tr>
        `;
    }

    gameContentEl.innerHTML = `
        <div class="stage stage-boss-players-results">
            <h2>Результаты круга</h2>
            <table style="margin:10px auto 0; border-collapse:collapse; min-width:260px; font-size:13px;">
                <thead>
                    <tr>
                        <th style="border-bottom:1px solid rgba(255,255,255,0.3); padding:4px 8px; text-align:center;">№</th>
                        <th style="border-bottom:1px solid rgba(255,255,255,0.3); padding:4px 8px; text-align:left;">Ник</th>
                        <th style="border-bottom:1px solid rgba(255,255,255,0.3); padding:4px 8px; text-align:center;">Баллы</th>
                    </tr>
                </thead>
                <tbody>
                    ${rows}
                </tbody>
            </table>
        </div>
    `;
}

function renderBossPlayersDamageSummary() {
    if (!gameContentEl) return;

    const totalDamage = bossState.last_round_damage || 0;
    const hpLeft = bossHp;

    updateBossHpBar();

    gameContentEl.innerHTML = `
        <div class="stage stage-boss-damage-summary">
            <h2>Итоги атаки игроков</h2>
            <p style="margin-top:10px; font-size:15px;">
                Игроки нанесли боссу <strong>${totalDamage}</strong> урона.
            </p>
            <p style="margin-top:10px; font-size:15px;">
                У босса осталось <strong>${hpLeft}</strong> HP.
            </p>
        </div>
    `;
}

function renderBossAttackTable() {
    if (!gameContentEl) return;

    const list = bossState.attack_results || [];

    let rows = '';
    if (list.length) {
        rows = list.map(item => {
            const name = getPlayerNameById(item.user_id);
            const slotText = item.slot ? `${item.slot}` : '';
            const hpStr = `${item.hp_before} → ${item.hp_after}`;
            const statusStr = item.is_dead ? 'Живой → Умер' : 'Живой';

            return `
                <tr>
                    <td style="padding:4px 8px; text-align:center;">${slotText}</td>
                    <td style="padding:4px 8px;">${name}</td>
                    <td style="padding:4px 8px; text-align:center;">${hpStr}</td>
                    <td style="padding:4px 8px; text-align:center;">${statusStr}</td>
                </tr>
            `;
        }).join('');
    } else {
        rows = `
            <tr>
                <td colspan="4" style="padding:6px 8px; text-align:center; opacity:0.8;">
                    Босс никого не атаковал.
                </td>
            </tr>
        `;
    }

    gameContentEl.innerHTML = `
        <div class="stage stage-boss-attack-table">
            <h2>Атака босса</h2>
            <table style="margin:10px auto 0; border-collapse:collapse; min-width:380px; font-size:13px;">
                <thead>
                    <tr>
                        <th style="border-bottom:1px solid rgba(255,255,255,0.3); padding:4px 8px; text-align:center;">№</th>
                        <th style="border-bottom:1px solid rgba(255,255,255,0.3); padding:4px 8px; text-align:left;">Ник</th>
                        <th style="border-bottom:1px solid rgba(255,255,255,0.3); padding:4px 8px; text-align:center;">HP</th>
                        <th style="border-bottom:1px solid rgba(255,255,255,0.3); padding:4px 8px; text-align:center;">Статус</th>
                    </tr>
                </thead>
                <tbody>
                    ${rows}
                </tbody>
            </table>
        </div>
    `;
}


// ======== ОЧЕРЕДЬ ОТВЕТЧИКОВ ========

function initAnsweringOrder() {
    answeringOrder = [];
    currentAnsweringIndex = 0;

    const cards = Array.from(document.querySelectorAll('.player-card.occupied'))
        .sort((a, b) => {
            const slotA = parseInt(a.querySelector('.player-slot-label')?.textContent.replace(/\D+/g, ''), 10) || 0;
            const slotB = parseInt(b.querySelector('.player-slot-label')?.textContent.replace(/\D+/g, ''), 10) || 0;
            return slotA - slotB;
        });

    cards.forEach(card => {
        const uidStr = card.getAttribute('data-user-id');
        if (!uidStr) return;
        const uid = parseInt(uidStr, 10);
        if (isNaN(uid)) return;
        const info = playersInfo[uid];
        if (info && info.is_dead) return;
        answeringOrder.push(uid);
    });

    if (!answeringOrder.length) {
        currentAnsweringUserId = null;
        clearAnsweringHighlight();
        return;
    }

    if (currentAnsweringUserId && answeringOrder.includes(currentAnsweringUserId)) {
        currentAnsweringIndex = answeringOrder.indexOf(currentAnsweringUserId);
        highlightCurrentAnswering();
        return;
    }

    currentAnsweringIndex = 0;
    currentAnsweringUserId = answeringOrder[currentAnsweringIndex];
    highlightCurrentAnswering();
}

function updateEffectsPillsFromState() {
    document.querySelectorAll('.player-card.occupied').forEach(card => {
        const uidStr = card.getAttribute('data-user-id');
        if (!uidStr) return;
        const uid = parseInt(uidStr, 10);
        if (isNaN(uid)) return;

        const items   = playerItems[uid]   || [];
        const buffs   = playerBuffs[uid]   || [];
        const debuffs = playerDebuffs[uid] || [];

        const itemsPill   = card.querySelector('.player-effects-items');
        const buffsPill   = card.querySelector('.player-effects-buffs');
        const debuffsPill = card.querySelector('.player-effects-debuffs');

        if (itemsPill) {
            togglePillHasEffects(itemsPill, items.length > 0);
        }
        if (buffsPill) {
            togglePillHasEffects(buffsPill, buffs.length > 0);
        }
        if (debuffsPill) {
            togglePillHasEffects(debuffsPill, debuffs.length > 0);
        }
    });

    // обновляем ещё и карточку "Дебаффы команды"
    const teamPill = document.getElementById('team-debuffs-pill');
    if (teamPill) {
        const anyTeamEffect = Object.values(playerDebuffs || {}).some(arr =>
            Array.isArray(arr) && (arr.includes('reckless_sacrifice') ||
                                   arr.includes('self_vote_mark') ||
                                   arr.includes('revealed') ||
                                   arr.includes('despair_mark') ||
                                   arr.includes('shadow_contract'))
        );
        if (anyTeamEffect) {
            teamPill.classList.add('has-effects');
        } else {
            teamPill.classList.remove('has-effects');
        }
    }
}

function togglePillHasEffects(pillEl, has) {
    if (!pillEl) return;
    if (has) {
        pillEl.classList.add('has-effects');
    } else {
        pillEl.classList.remove('has-effects');
    }
}

function clearAnsweringHighlight() {
    document.querySelectorAll('.player-card').forEach(card => {
        const badge = card.querySelector('.player-card-answering-badge');
        if (badge) badge.remove();
    });
}

function highlightCurrentAnswering() {
    clearAnsweringHighlight();

    if (!currentAnsweringUserId) return;

    const card = document.querySelector('.player-card.occupied[data-user-id="' + currentAnsweringUserId + '"]');
    if (card) {
        const badge = document.createElement('div');
        badge.className  = 'player-card-answering-badge';
        badge.textContent = '✔';
        card.appendChild(badge);
    }
}

function updatePlayerCardsFromState() {
    document.querySelectorAll('.player-card.occupied').forEach(card => {
        const uidStr = card.getAttribute('data-user-id');
        if (!uidStr) return;
        const uid = parseInt(uidStr, 10);
        if (isNaN(uid)) return;

        const info = playersInfo[uid];
        const hpScoreEl = card.querySelector('.player-hp-score');
        if (hpScoreEl && info) {
            hpScoreEl.textContent = `HP: ${info.hp ?? '?'} | Очки: ${info.score ?? 0}`;
        }

        if (info && info.is_dead) {
            card.classList.add('dead');
        } else {
            card.classList.remove('dead');
        }
    });
}

function updateAllPlayerItemsFromState() {
    document.querySelectorAll('.player-card.occupied').forEach(card => {
        const uidStr = card.getAttribute('data-user-id');
        if (!uidStr) return;
        const uid = parseInt(uidStr, 10);
        if (isNaN(uid)) return;

        const itemsContainer = card.querySelector('.player-items');
        if (!itemsContainer) return;

        itemsContainer.textContent = '';
    });

    updateEffectsPillsFromState();
}

function renderGameOverStage(options) {
    const {
        bossKilled = false,
        survivors = []
    } = options || {};

    if (!gameContentEl) return;

    let title, text, extraHtml = '';

    if (!bossKilled) {
        title = 'Игра окончена';
        text  = 'Вся команда погибла. Вы не смогли убить босса.';
    } else {
        title = 'Ваша команда победила!';
        text  = 'Босс убит. Выжившие:';

        if (survivors.length) {
            const rows = survivors.map(s => {
                const name = getPlayerNameById(s.user_id);
                const slotNum = slotsMap[s.user_id] || '';
                return `
                    <tr>
                        <td style="padding:4px 8px; text-align:center;">${slotNum}</td>
                        <td style="padding:4px 8px;">${name}</td>
                        <td style="padding:4px 8px; text-align:center;">${s.hp}</td>
                    </tr>
                `;
            }).join('');

            extraHtml = `
                <table style="margin:10px auto 0; border-collapse:collapse; min-width:260px; font-size:13px;">
                    <thead>
                        <tr>
                            <th style="border-bottom:1px solid rgba(255,255,255,0.3); padding:4px 8px; text-align:center;">№</th>
                            <th style="border-bottom:1px solid rgba(255,255,255,0.3); padding:4px 8px; text-align:left;">Ник</th>
                            <th style="border-bottom:1px solid rgba(255,255,255,0.3); padding:4px 8px; text-align:center;">HP</th>
                        </tr>
                    </thead>
                    <tbody>
                        ${rows}
                    </tbody>
                </table>
            `;
        } else {
            extraHtml = `
                <p style="margin-top:8px; font-size:13px; opacity:0.9;">
                    Не осталось ни одного выжившего игрока.
                </p>
            `;
        }
    }

    const isHost = !!gameState.isHost;
    const resultsBtnHtml = isHost
        ? `
            <div style="margin-top:18px; display:flex; justify-content:center;">
                <button id="btn-game-results" class="btn btn-primary">
                    Результаты игры
                </button>
            </div>
        `
        : '';

    gameContentEl.innerHTML = `
        <div class="stage stage-game-over">
            <h2>${title}</h2>
            <p style="margin-top:8px; font-size:14px; opacity:0.9;">
                ${text}
            </p>
            ${extraHtml}
            ${resultsBtnHtml}
        </div>
    `;

    if (isHost) {
        const btn = document.getElementById('btn-game-results');
        if (btn) {
            btn.addEventListener('click', () => {
                window.location.href = `/game/results/${gameState.roomId}`;
            });
        }
    }
}

function renderEndedFromState() {
    const survivors = Object.entries(playersInfo || {})
        .filter(([_, info]) => info && !info.is_dead)
        .map(([id, info]) => ({
            user_id: parseInt(id, 10),
            hp: info.hp ?? 0
        }));
    const bossKilled = bossHp <= 0;
    renderGameOverStage({ bossKilled, survivors });
}

function checkAllPlayersDeadAndEndGameLocalOnly() {
    const entries = Object.entries(playersInfo || {});
    if (!entries.length) return false;

    const anyAlive = entries.some(([_, info]) => info && !info.is_dead);
    if (anyAlive) return false;

    clearTimer();
    gameState.phase = 'ended';
    clearAnsweringHighlight();
    updateRoundDisplay();

    renderGameOverStage({ bossKilled: false, survivors: [] });

    toggleHostButtons({ start: false, qa: false, voteFinish: false, voteResultsContinue: false });
    return true;
}

function moveToNextAnswering() {
    if (!answeringOrder.length) return;

    let attempts = answeringOrder.length;
    do {
        currentAnsweringIndex = (currentAnsweringIndex + 1) % answeringOrder.length;
        currentAnsweringUserId = answeringOrder[currentAnsweringIndex];
        const info = playersInfo[currentAnsweringUserId];
        if (!info || !info.is_dead) break;
        attempts -= 1;
    } while (attempts > 0);

    highlightCurrentAnswering();
}

function resetScoresForBossRound() {
    Object.keys(playersInfo || {}).forEach(id => {
        const uid = parseInt(id, 10);
        if (!playersInfo[uid]) return;
        playersInfo[uid].score = 0;
    });
    updatePlayerCardsFromState();
}


// ======== КНОПКИ ВЕДУЩЕГО ========

function onStartRoundClick() {
    if (!gameState.isHost) return;

    if (gameState.phase === 'boss') {
        bossPhase = 'players';

        answeringOrder = [];
        currentAnsweringIndex = 0;
        currentAnsweringUserId = null;

        initAnsweringOrder();

        saveBossStateOnServer({
            stage: 'players_questions',
            boss_hp: bossHp,
            boss_round: bossRound
        });

        fetch(`/api/rooms/${gameState.roomId}/set-phase`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                phase: 'boss',
                current_answering_user_id: currentAnsweringUserId
            })
        })
            .then(r => r.json())
            .then(data => {
                if (!data.success) {
                    console.warn('Ошибка /set-phase для boss:', data.error);
                    return;
                }

                gameState.phase = data.phase || 'boss';
                gameState.timeLeft = 60;

                updateRoundDisplay();
                setPhase('boss');
            })
            .catch(err => {
                console.error('Ошибка /set-phase (boss):', err);
            });

        return;
    }

    fetch(`/api/rooms/${gameState.roomId}/start-round`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' }
    })
        .then(r => r.json())
        .then(data => {
            if (!data.success) {
                console.warn('Ошибка при старте раунда:', data.error);
                return;
            }

            gameState.phase    = data.phase || 'questions';
            gameState.timeLeft = data.time_left ?? 60;

            updateRoundDisplay();

            initAnsweringOrder();
            setPhase('questions');
            startLocalDisplayTimer(gameState.timeLeft);
        })
        .catch(err => console.error('Ошибка запроса /start-round:', err));
}

function onCorrectClick() {
    if (!gameState.isHost) return;

    if (!currentAnsweringUserId) {
        return;
    }

    if (!['questions', 'boss'].includes(gameState.phase)) {
        return;
    }

    if (!canSendAnswer) return;
    canSendAnswer = false;
    setTimeout(() => { canSendAnswer = true; }, 1500);

    sendAnswerResult(true);
}

function onWrongClick() {
    if (!gameState.isHost) return;

    if (!currentAnsweringUserId) {
        return;
    }

    if (!['questions', 'boss'].includes(gameState.phase)) {
        return;
    }

    if (!canSendAnswer) return;
    canSendAnswer = false;
    setTimeout(() => { canSendAnswer = true; }, 1500);

    sendAnswerResult(false);
}

function sendAnswerResult(isCorrect) {
    if (!gameState.isHost) return;

    if (!currentAnsweringUserId) {
        initAnsweringOrder();
    }

    if (!currentAnsweringUserId) {
        return;
    }

    fetch(`/api/rooms/${gameState.roomId}/answer`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ user_id: currentAnsweringUserId, is_correct: isCorrect })
    })
        .then(r => r.json())
        .then(data => {
            if (!data.success) {
                console.warn('Ошибка при обработке ответа:', data.error);
                return;
            }

            const uid = data.user_id;
            playersInfo[uid] = playersInfo[uid] || {};
            playersInfo[uid].hp      = data.hp;
            playersInfo[uid].score   = data.score;
            playersInfo[uid].is_dead = data.is_dead;

            updatePlayerCardsFromState();

            if (checkAllPlayersDeadAndEndGameLocalOnly()) {
                return;
            }

            moveToNextAnswering();
            saveCurrentAnsweringOnServer();

            currentQuestionIndex = null;

            if (gameState.phase === 'boss') {
                renderBossStage();
            } else if (gameState.phase === 'questions') {
                renderQuestionsStage();
            }
        })
        .catch(err => console.error('Ошибка запроса /answer:', err));
}

function onFinishVoteClick() {
    if (!gameState.isHost) return;

    if (btnFinishVote) {
        btnFinishVote.style.display = 'none';
    }

    fetch(`/api/rooms/${gameState.roomId}/vote/finish`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' }
    })
        .then(r => r.json())
        .then(data => {
            if (!data.success) {
                console.warn('Ошибка /vote/finish:', data.error);
                return;
            }
        })
        .catch(err => {
            console.error('Ошибка /vote/finish:', err);
            alert('Не удалось завершить голосование.');
        });
}


// ======== МОДАЛКА ВЫБОРА ИГРОКА ========

function showPlayerSelectModal(options) {
    if (!playerSelectModalEl || !playerSelectListEl) return;

    const {
        title = 'Выбор игрока',
        description = 'Выберите игрока для применения эффекта.',
        filterFn = null,
        onSelect = null
    } = options || {};

    playerSelectCallback = onSelect || null;
    playerSelectTitleEl.textContent = title;
    playerSelectDescEl.textContent  = description;
    playerSelectListEl.innerHTML    = '';

    const entries = Object.entries(playersInfo || {});
    const suitable = entries.filter(([id, info]) => {
        const uid = parseInt(id, 10);
        if (!info) return false;
        if (typeof filterFn === 'function') return filterFn(uid, info);
        return true;
    });

    if (!suitable.length) {
        const empty = document.createElement('div');
        empty.textContent = 'Нет подходящих игроков.';
        empty.style.fontSize = '13px';
        empty.style.opacity = '0.8';
        playerSelectListEl.appendChild(empty);
    } else {
        suitable.forEach(([id, info]) => {
            const uid = parseInt(id, 10);
            const name = getPlayerNameById(uid);

            const row = document.createElement('div');
            row.className = 'player-select-item';

            const left = document.createElement('div');
            const nameSpan = document.createElement('span');
            nameSpan.className = 'player-select-name';
            nameSpan.textContent = name;

            const infoSpan = document.createElement('span');
            infoSpan.className = 'player-select-info';
            infoSpan.textContent = `HP: ${info.hp ?? '?'} | Очки: ${info.score ?? 0}`;

            left.appendChild(nameSpan);
            left.appendChild(infoSpan);

            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'btn btn-secondary btn-small';
            btn.textContent = 'Выбрать';
            btn.addEventListener('click', () => {
                if (typeof playerSelectCallback === 'function') {
                    playerSelectCallback(uid);
                }
                hidePlayerSelectModal();
            });

            row.appendChild(left);
            row.appendChild(btn);
            playerSelectListEl.appendChild(row);
        });
    }

    playerSelectModalEl.classList.add('show');
}

function hidePlayerSelectModal() {
    if (!playerSelectModalEl) return;
    playerSelectModalEl.classList.remove('show');
    playerSelectCallback = null;
}


// ======== ОБМЕН ОЧКОВ ========

function showExchangeModal() {
    if (!playerExchangeModalEl || !exchangeFromListEl || !exchangeToListEl) return;

    exchangeFromListEl.innerHTML = '';
    exchangeToListEl.innerHTML   = '';
    exchangeFromUserId = null;
    exchangeToUserId   = null;
    if (exchangeSubmitBtn) exchangeSubmitBtn.disabled = true;
    if (exchangeHintEl) {
        exchangeHintEl.textContent = 'Выберите игроков, чтобы увидеть условия обмена.';
    }

    const entries = Object.entries(playersInfo || {})
        .filter(([_, info]) => info && !info.is_dead);

    if (!entries.length) {
        const msg = document.createElement('div');
        msg.textContent = 'Нет живых игроков для обмена.';
        msg.style.fontSize = '13px';
        msg.style.opacity  = '0.8';
        exchangeFromListEl.appendChild(msg.cloneNode(true));
        exchangeToListEl.appendChild(msg);
    } else {
        entries.forEach(([id, info]) => {
            const uid = parseInt(id, 10);
            const name = getPlayerNameById(uid);

            const fromRow = document.createElement('div');
            fromRow.className = 'player-select-item';
            fromRow.innerHTML = `
                <span class="player-select-name">${name}</span>
                <span class="player-select-info">Очки: ${info.score ?? 0}</span>
            `;
            fromRow.addEventListener('click', () => {
                exchangeFromUserId = uid;
                refreshExchangeSelection();
            });

            const toRow = document.createElement('div');
            toRow.className = 'player-select-item';
            toRow.innerHTML = `
                <span class="player-select-name">${name}</span>
                <span class="player-select-info">Очки: ${info.score ?? 0}</span>
            `;
            toRow.addEventListener('click', () => {
                exchangeToUserId = uid;
                refreshExchangeSelection();
            });

            exchangeFromListEl.appendChild(fromRow);
            exchangeToListEl.appendChild(toRow);
        });
    }

    playerExchangeModalEl.classList.add('show');
}

function hideExchangeModal() {
    if (!playerExchangeModalEl) return;
    playerExchangeModalEl.classList.remove('show');
    exchangeFromUserId = null;
    exchangeToUserId   = null;
}

function refreshExchangeSelection() {
    if (!exchangeSubmitBtn || !exchangeHintEl) return;

    if (!exchangeFromUserId || !exchangeToUserId || exchangeFromUserId === exchangeToUserId) {
        exchangeSubmitBtn.disabled = true;
        exchangeHintEl.textContent = 'Выберите двух разных игроков для обмена.';
        return;
    }

    // лидер с защитой не может участвовать в обмене (ни донор, ни получатель)
    if (isLeaderProtected(exchangeFromUserId) || isLeaderProtected(exchangeToUserId)) {
        exchangeSubmitBtn.disabled = true;
        exchangeHintEl.textContent = 'Лидер под защитой не может участвовать в обмене очков.';
        return;
    }

    const fromInfo = playersInfo[exchangeFromUserId];
    if (!fromInfo) {
        exchangeSubmitBtn.disabled = true;
        exchangeHintEl.textContent = 'Нет данных об игроке "от кого".';
        return;
    }

    if ((fromInfo.score ?? 0) <= 0) {
        exchangeSubmitBtn.disabled = true;
        exchangeHintEl.textContent = 'У выбранного игрока недостаточно очков для обмена.';
        return;
    }

    exchangeSubmitBtn.disabled = false;
    exchangeHintEl.textContent = 'Нажмите "Обменять", чтобы выполнить обмен.';
}

function submitExchange() {
    if (!exchangeFromUserId || !exchangeToUserId || exchangeFromUserId === exchangeToUserId) {
        return;
    }

    fetch(`/api/rooms/${gameState.roomId}/shop/exchange`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            from_user_id: exchangeFromUserId,
            to_user_id: exchangeToUserId
        })
    })
        .then(r => r.json())
        .then(data => {
            if (!data.success) {
                alert('Обмен не выполнен: ' + (data.error || 'ошибка'));
                return;
            }

            const from = data.from;
            const to   = data.to;

            if (from && playersInfo[from.user_id]) {
                playersInfo[from.user_id].score = from.score;
            }
            if (to && playersInfo[to.user_id]) {
                playersInfo[to.user_id].score = to.score;
            }

            updatePlayerCardsFromState();

            const rateText = data.has_book
                ? 'Обмен произведён по курсу 1 к 1 (Книга Судеб активна).'
                : `Обмен произведён по курсу ${data.rate_from} к ${data.rate_to}.`;

            alert(rateText);
            hideExchangeModal();
        })
        .catch(err => {
            console.error('Ошибка запроса /shop/exchange:', err);
            alert('Ошибка при обмене. Попробуйте ещё раз.');
        });
}


// ======== ПАНЕЛЬ ВЕДУЩЕГО ========

function showManagePlayersModal() {
    if (!playerManageModalEl || !playerManageListEl) return;

    playerManageListEl.innerHTML = '';

    const entries = Object.entries(playersInfo || {});
    if (!entries.length) {
        const msg = document.createElement('div');
        msg.textContent = 'Нет игроков для управления.';
        msg.style.fontSize = '13px';
        msg.style.opacity  = '0.8';
        playerManageListEl.appendChild(msg);
    } else {
        entries.forEach(([id, info]) => {
            const uid = parseInt(id, 10);
            const card = document.querySelector(`.player-card.occupied[data-user-id="${uid}"]`);
            if (!card) return;

            const name = card.querySelector('.player-slot-name').textContent.trim();

            const row = document.createElement('div');
            row.className = 'player-manage-row';

            const main = document.createElement('div');
            main.className = 'player-manage-main';
            main.innerHTML = `
                <div class="player-manage-name">${name}</div>
                <div style="font-size:12px; opacity:0.8;">
                    HP: ${info.hp ?? '?'} | Очки: ${info.score ?? 0}${info.is_dead ? ' | Мёртв' : ''}
                </div>
            `;

            const controls = document.createElement('div');
            controls.className = 'player-manage-controls';

            const inputs = document.createElement('div');
            inputs.className = 'player-manage-inputs';

            const hpInput = document.createElement('input');
            hpInput.type = 'number';
            hpInput.placeholder = 'HP';
            hpInput.value = info.hp ?? '';

            const scoreInput = document.createElement('input');
            scoreInput.type = 'number';
            scoreInput.placeholder = 'Очки';
            scoreInput.value = info.score ?? '';

            inputs.appendChild(hpInput);
            inputs.appendChild(scoreInput);

            const buttons = document.createElement('div');
            buttons.className = 'player-manage-buttons';

            const btnApply = document.createElement('button');
            btnApply.type = 'button';
            btnApply.className = 'btn btn-primary btn-xs';
            btnApply.textContent = 'Применить';
            btnApply.addEventListener('click', () => {
                const newHp    = hpInput.value !== '' ? parseInt(hpInput.value, 10) : null;
                const newScore = scoreInput.value !== '' ? parseInt(scoreInput.value, 10) : null;
                updatePlayerOnServer(uid, { hp: newHp, score: newScore });
            });

            const btnKill = document.createElement('button');
            btnKill.type = 'button';
            btnKill.className = 'btn btn-danger btn-xs';
            btnKill.textContent = 'Убить';
            btnKill.addEventListener('click', () => {
                updatePlayerOnServer(uid, { kill: true });
            });

            const btnRevive = document.createElement('button');
            btnRevive.type = 'button';
            btnRevive.className = 'btn btn-success btn-xs';
            btnRevive.textContent = 'Воскресить';
            btnRevive.addEventListener('click', () => {
                updatePlayerOnServer(uid, { revive: true });
            });

            buttons.appendChild(btnApply);
            buttons.appendChild(btnKill);
            buttons.appendChild(btnRevive);

            controls.appendChild(inputs);
            controls.appendChild(buttons);

            row.appendChild(main);
            row.appendChild(controls);

            playerManageListEl.appendChild(row);
        });
    }

    playerManageModalEl.classList.add('show');
}

function hideManagePlayersModal() {
    if (!playerManageModalEl) return;
    playerManageModalEl.classList.remove('show');
}

function updatePlayerOnServer(userId, changes) {
    if (!gameState.isHost) return;

    const payload = Object.assign({ user_id: userId }, changes);

    fetch(`/api/rooms/${gameState.roomId}/players/update`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
    })
        .then(r => r.json())
        .then(data => {
            if (!data.success) {
                alert('Не удалось изменить игрока: ' + (data.error || 'ошибка'));
                return;
            }

            const uid = data.user_id;
            playersInfo[uid] = playersInfo[uid] || {};
            playersInfo[uid].hp      = data.hp;
            playersInfo[uid].score   = data.score;
            playersInfo[uid].is_dead = data.is_dead;

            updatePlayerCardsFromState();

            if (checkAllPlayersDeadAndEndGameLocalOnly()) {
                return;
            }
        })
        .catch(err => {
            console.error('Ошибка /players/update:', err);
            alert('Ошибка при изменении игрока. Попробуйте ещё раз.');
        });
}