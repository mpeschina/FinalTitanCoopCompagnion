"""Autosave in the browser: every game is mirrored to localStorage, so a lost server session can be resumed.

The server forgets a session a few minutes after the browser disconnects (a locked tablet in a break), and a
server restart forgets all of them. The browser keeps:

- localStorage `ftcc.autosaves`: the newest KEEP games, each one a normal save file (session.to_json) plus meta.
- sessionStorage `ftcc.current`: the id of the game this tab is playing. It survives a reload and a reconnect.

A new server session asks the browser for its autosaves once. If this tab was playing a game, that game is
restored without a click; the Setup screen also offers the newest unfinished games as Continue buttons.

The same hidden component keeps the screen awake while a game runs (Screen Wake Lock API), so a tablet does not
lock and drop the connection in the first place. Browsers offer that only on https:// or http://localhost.
"""
from __future__ import annotations

import secrets
from datetime import datetime
from typing import Any

import streamlit as st

KEY = "ft_autosave"  # widget key; .st-key-ft_autosave is hidden in comic.css
KEEP = 5

JS = """
const ALL = "ftcc.autosaves", CUR = "ftcc.current", KEEP = %d;
let reportedTo = null, lastWritten = null;
let lock = null, wantAwake = false, listening = false;

async function grabLock() {
  if (!wantAwake || lock || document.visibilityState !== "visible" || !("wakeLock" in navigator)) return;
  try {
    lock = await navigator.wakeLock.request("screen");
    lock.addEventListener("release", () => { lock = null; });  // the browser drops it when the tab is hidden
  } catch (e) { /* not allowed here (http on a LAN address, low battery): the game goes on */ }
}
function setAwake(on) {
  wantAwake = on;
  if (!listening) { document.addEventListener("visibilitychange", grabLock); listening = true; }
  if (on) grabLock(); else if (lock) { lock.release().catch(() => {}); lock = null; }
}

function readAll() {
  try { return JSON.parse(localStorage.getItem(ALL)) || {}; } catch (e) { return {}; }
}
function newestFirst(all) {
  return Object.values(all).sort((a, b) => b.saved_at - a.saved_at);
}

export default function (component) {
  const { data, setTriggerValue } = component;
  if (!data) return;
  // 1. A new server session hears once what this browser has. Read before writing, so `current` is the old one.
  if (reportedTo !== data.session) {
    reportedTo = data.session;
    let current = null;
    try { current = sessionStorage.getItem(CUR); } catch (e) {}
    setTriggerValue("saves", { current, saves: newestFirst(readAll()) });
  }
  // 2. Mirror the running game.
  const s = data.save;
  if (s && s.save !== lastWritten) {
    const all = readAll();
    all[s.id] = { id: s.id, saved_at: Date.now(), meta: s.meta, save: s.save };
    const keep = newestFirst(all).slice(0, KEEP);
    try {
      localStorage.setItem(ALL, JSON.stringify(Object.fromEntries(keep.map((e) => [e.id, e]))));
      lastWritten = s.save;
    } catch (e) { /* storage full or blocked: the game goes on without autosave */ }
  }
  // 3. Which game this tab plays. Left out while a fresh session has not decided yet.
  if ("current" in data) {
    try {
      if (data.current) sessionStorage.setItem(CUR, data.current); else sessionStorage.removeItem(CUR);
    } catch (e) {}
  }
  // 4. Keep the screen on while a game runs.
  setAwake(!!data.awake);
}
""" % KEEP

_component = None


def _store():
    global _component
    if _component is None:
        _component = st.components.v2.component("ft_autosave", js=JS)
    return _component


def init() -> None:
    ss = st.session_state
    ss.setdefault("game_id", None)  # id of the running game's autosave
    ss.setdefault("autosaves", [])  # entries the browser reported, newest first
    ss.setdefault("_autosave_session", secrets.token_hex(6))  # new session = new token = browser reports again
    ss.setdefault("_autosave_pending", True)  # a fresh session may still restore this tab's game


def new_id() -> str:
    return secrets.token_hex(4)


def decided() -> None:
    """The players chose (new game, loaded a file, continued one): no automatic restore after this."""
    st.session_state._autosave_pending = False


def meta(state: Any) -> dict[str, Any]:
    ss = st.session_state
    return {
        "players": ss.setup.players, "difficulty": ss.setup.difficulty, "fight": state.fight_no,
        "defeated": len(state.defeated), "total": state.total, "finished": state.phase in ("victory", "defeat"),
    }


def sync() -> None:
    """Mounts the hidden store at the end of every run: writes the running game, handles the browser's report."""
    from ui import session

    ss = st.session_state
    data: dict[str, Any] = {"session": ss._autosave_session}
    state = session.game()
    if state is not None and ss.game_id:
        data["save"] = {"id": ss.game_id, "meta": meta(state), "save": session.to_json(compact=True)}
    data["awake"] = state is not None and state.phase not in ("victory", "defeat")
    if not ss._autosave_pending:
        data["current"] = ss.game_id if state is not None else None
    result = _store()(key=KEY, data=data, on_saves_change=lambda: None)
    report = result.get("saves")  # a trigger value: present only in the run right after the browser reported
    if isinstance(report, dict):
        handle_report(report)


def handle_report(report: dict[str, Any]) -> None:
    from ui import session

    ss = st.session_state
    ss.autosaves = [e for e in report.get("saves", []) if isinstance(e, dict) and e.get("id") and e.get("save")]
    pending, ss._autosave_pending = ss._autosave_pending, False
    current = report.get("current")
    fresh = ss.stage == "setup" and not ss.events
    entry = next((e for e in ss.autosaves if e["id"] == current), None)
    if pending and fresh and entry is not None and resume(entry):
        session.go("arena")
    elif resumable():
        st.rerun()  # the page was drawn before the report came in: draw it again with the Continue buttons


def resume(entry: dict[str, Any]) -> bool:
    """Loads an autosave into this session. False if it no longer loads (e.g. made by an older app)."""
    from ui import session

    if session.load_json(entry["save"]) is not None:
        return False
    st.session_state.game_id = entry["id"]
    return True


def resumable() -> list[dict[str, Any]]:
    """Unfinished autosaves other than the running game, newest first, for the Continue buttons."""
    ss = st.session_state
    return [e for e in ss.autosaves if e["id"] != ss.game_id and not (e.get("meta") or {}).get("finished")][:3]


def label(entry: dict[str, Any], tr) -> str:
    m = entry.get("meta") or {}
    when = datetime.fromtimestamp(entry.get("saved_at", 0) / 1000)
    stamp = when.strftime("%H:%M") if when.date() == datetime.now().date() else when.strftime("%d.%m. %H:%M")
    return tr("autosave.entry", time=stamp, players=m.get("players", "?"), difficulty=tr(f"opt.{m.get('difficulty', 'Easy')}"),
              fight=m.get("fight", "?"), defeated=m.get("defeated", 0), total=m.get("total", "?"))
