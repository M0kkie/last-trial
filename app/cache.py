import json
import time

from sqlalchemy.orm import joinedload

from app.config import Config
from app.models import Room

_memory = {"open": (0.0, None), "own": {}}


def _redis():
    url = Config.REDIS_URL
    if not url:
        return None
    try:
        import redis

        return redis.Redis.from_url(url, decode_responses=True)
    except Exception:
        return None


def invalidate_rooms_cache():
    now_open = (0.0, None)
    _memory["open"] = now_open
    _memory["own"] = {}
    client = _redis()
    if client is not None:
        try:
            client.delete("rooms:open", *_own_keys(client))
        except Exception:
            pass


def _own_keys(client):
    try:
        return list(client.scan_iter("rooms:own:*"))
    except Exception:
        return []


def get_open_rooms():
    ttl = Config.ROOMS_CACHE_TTL
    now = time.time()
    ts, cached = _memory["open"]
    if cached is not None and now - ts < ttl:
        return cached

    client = _redis()
    if client is not None:
        try:
            raw = client.get("rooms:open")
            if raw:
                ids = json.loads(raw)
                rooms = (
                    Room.query.options(joinedload(Room.slots))
                    .filter(Room.id.in_(ids), Room.is_closed.is_(False))
                    .all()
                )
                order = {i: n for n, i in enumerate(ids)}
                rooms.sort(key=lambda r: order.get(r.id, 10**9))
                _memory["open"] = (now, rooms)
                return rooms
        except Exception:
            pass

    rooms = (
        Room.query.options(joinedload(Room.slots))
        .filter_by(is_closed=False)
        .order_by(Room.id.desc())
        .all()
    )
    _memory["open"] = (now, rooms)
    if client is not None:
        try:
            client.setex("rooms:open", ttl, json.dumps([r.id for r in rooms]))
        except Exception:
            pass
    return rooms


def get_own_rooms(user_id: int):
    ttl = Config.ROOMS_CACHE_TTL
    now = time.time()
    bucket = _memory["own"].get(user_id)
    if bucket and now - bucket[0] < ttl:
        return bucket[1]

    rooms = (
        Room.query.options(joinedload(Room.slots))
        .filter_by(host_id=user_id, is_closed=False)
        .order_by(Room.id.desc())
        .all()
    )
    _memory["own"][user_id] = (now, rooms)
    return rooms
