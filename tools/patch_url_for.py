from pathlib import Path

root = Path(__file__).resolve().parent.parent
repls = [
    ("url_for('index')", "url_for('main.index')"),
    ('url_for("index")', 'url_for("main.index")'),
    ("url_for('logout')", "url_for('main.logout')"),
    ("url_for('create_room')", "url_for('main.create_room')"),
    ("url_for('room_page'", "url_for('main.room_page'"),
    ("url_for('game_page'", "url_for('main.game_page'"),
    ("url_for('join_room_or_game'", "url_for('main.join_room_or_game'"),
    ("url_for('game_results'", "url_for('main.game_results'"),
    ("url_for('rules')", "url_for('main.rules')"),
    ("url_for('rating')", "url_for('main.rating')"),
    ("url_for('close_room_from_index'", "url_for('main.close_room_from_index'"),
]
files = list((root / "templates").glob("*.html")) + [root / "app" / "routes.py"]
for f in files:
    t = f.read_text(encoding="utf-8")
    orig = t
    for a, b in repls:
        t = t.replace(a, b)
    if t != orig:
        f.write_text(t, encoding="utf-8")
        print("patched", f)
print("done")
