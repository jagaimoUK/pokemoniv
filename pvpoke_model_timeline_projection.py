"""Bounded post-match model timeline; only observed fields and emitted event IDs."""
from __future__ import annotations
import json
import re

_MAX_TURNS = 1800
_MAX_EVENTS = 3600
_MAX_STEPS = 901
_KINDS = frozenset(("fast", "charged", "charge_announced", "passive", "switch", "faint", "disguise_busted"))
_ID = re.compile(r"[A-Za-z0-9_-]{1,96}\Z")

def _integer(value, lower, upper):
    return type(value) is int and lower <= value <= upper

def _identity(value):
    return value if type(value) is str and _ID.fullmatch(value) else None

def _side(value):
    return value if value in ("self", "opponent") else None

def _own(view):
    own = view["own"]
    active = own["team"][own["active_slot"]]
    hp, maximum, energy = active.get("hp"), active.get("max_hp"), active.get("energy_points")
    return {"species": _identity(active.get("species")), "combatant": _identity(active.get("combatant_id")),
            "hp": round(hp / maximum * 100, 1) if _integer(hp, 0, 10000) and _integer(maximum, 1, 10000) and hp <= maximum else None,
            "energy": energy if _integer(energy, 0, 100) else None}

class ModelTimelineCapture:
    def __init__(self):
        self.valid = True
        self.steps = 0
        self.turns = {}
        self.events = []
        self.starts = {}
        self.points = {}
        self.last_own = None

    def _ingest(self, batch, native=False):
        if type(batch) is not list or len(batch) > _MAX_EVENTS:
            raise ValueError("event budget")
        new = []
        for raw in batch:
            if type(raw) is not dict:
                raise ValueError("event shape")
            seq, turn, actor = raw.get("seq"), raw.get("turn"), raw.get("actor")
            if native:
                actor = ("self", "opponent")[actor] if type(actor) is int and actor in (0, 1) else None
            if not _integer(seq, 1, _MAX_EVENTS) or not _integer(turn, 1, _MAX_TURNS) or not _side(actor):
                raise ValueError("event position")
            kind = raw.get("kind") if raw.get("kind") in _KINDS else "unknown"
            e = {"eventId": seq, "turn": turn, "side": actor, "kind": kind,
                 "species": _identity(raw.get("species")),
                 "moveId": _identity(raw.get("move_id")) if kind in ("fast", "charged", "passive") else None,
                 "shielded": raw.get("shielded") if type(raw.get("shielded")) is bool and kind in ("fast", "charged") else None}
            if seq <= len(self.events):
                if self.events[seq - 1] != e:
                    raise ValueError("event prefix mismatch")
                continue
            if seq != len(self.events) + 1 or (self.events and turn < self.events[-1]["turn"]):
                raise ValueError("event gap")
            self.events.append(e)
            new.append(e)
        return new

    def observe(self, view):
        """Call with an already-sanitized HTTP observation, never a raw private view."""
        if not self.valid:
            return
        try:
            self.steps += 1
            turn, elapsed = view["turn"], view["elapsed_ms"]
            if self.steps > _MAX_STEPS or not _integer(turn, 1, _MAX_TURNS + 1) or not _integer(elapsed, 0, 3600000):
                raise ValueError("turn budget")
            own = _own(view)
            foe = _identity(view["opponent"].get("active_species"))
            self.turns.setdefault(turn, {"turn": turn, "modelUs": elapsed * 1000, "self": own["species"], "opponent": foe})
            new = self._ingest(view["recent_events"])
            if len(new) == 1 and self.last_own and self.last_own["combatant"] and self.last_own["combatant"] == own["combatant"]:
                event = new[0]
                if event["kind"] in ("fast", "charged"):
                    if event["side"] == "self" and own["energy"] is not None:
                        self.points[event["eventId"]] = {"energy": own["energy"], "energyStatus": "observed"}
                    elif event["side"] == "opponent" and own["hp"] is not None:
                        self.points[event["eventId"]] = {"hpPercent": own["hp"]}
            self.last_own = own
            timing = view.get("fast_timing", [])
            if type(timing) is not list or len(timing) > 2:
                raise ValueError("timing shape")
            for x in timing:
                actor, started, duration = x.get("actor"), x.get("started_turn"), x.get("turns")
                if not _side(actor) or not _integer(started, 1, _MAX_TURNS) or not _integer(duration, 1, 5):
                    raise ValueError("timing bounds")
                key = actor, started
                if key in self.starts and self.starts[key] != duration:
                    raise ValueError("timing conflict")
                self.starts[key] = duration
        except Exception:
            # Failure in optional display never changes an accepted battle.
            self.valid = False

    def finish(self, actual, terminal_events):
        """End-of-match tail comes from the same live accepted Native worker.
        Verify the complete public prefix and allowlist fields, not raw replay.
        No private state, reason, RNG, roster or unseen move is returned.
        """
        if not self.valid:
            return None
        try:
            if type(terminal_events) is not list or len(terminal_events) < len(self.events):
                return None
            self._ingest(terminal_events, native=True)
            limit = actual["turns"]
            if not _integer(limit, 1, _MAX_TURNS) or not self.events:
                return None
            tail = [e for e in self.events if e["turn"] > limit]
            if any(e["turn"] != limit + 1 or e["kind"] != "faint" for e in tail):
                return None
            boundary = [{"eventId": e["eventId"], "rawTurn": e["turn"], "side": e["side"], "kind": "faint"} for e in tail]
            turns, matches, prior, elapsed = [], [], None, -1
            for t in range(1, limit + 1):
                r = self.turns.get(t)
                if not r or r["modelUs"] < elapsed:
                    return None
                elapsed = r["modelUs"]
                key = r["self"], r["opponent"]
                if key != prior:
                    matches.append({"id": len(matches) + 1, "self": key[0], "opponent": key[1]})
                    prior = key
                turns.append({"turn": t, "sourceUs": None, "modelUs": elapsed, "matchupId": len(matches)})
            actions, used = [], set()
            def add(e, kind, move, start, end, note="", side=None, points=None):
                actions.append({"id": f"event-{e['eventId']}-{kind}-{len(actions)}", "eventId": e["eventId"],
                                "side": side or e["side"], "kind": kind, "moveId": move,
                                "startTurn": start, "endTurn": end, "note": note, "points": points or []})
            for e in self.events:
                t = e["turn"]
                if t > limit:
                    continue
                kind = e["kind"]
                if kind == "fast":
                    possible = [(actor, start) for (actor, start), duration in self.starts.items()
                                if actor == e["side"] and start + duration - 1 == t and (actor, start) not in used]
                    found = possible[0] if len(possible) == 1 else None
                    if found:
                        used.add(found)
                    add(e, "fast", e["moveId"], found[1] if found else t, t, "" if found else "開始時刻不明")
                elif kind == "charged":
                    add(e, "charge", e["moveId"], t, t)
                else:
                    add(e, kind, e["moveId"] if kind == "passive" else None, t, t)
                if kind == "charged" and e["shielded"] is True:
                    add(e, "shield", None, t, t, side="opponent" if e["side"] == "self" else "self")
                point = self.points.get(e["eventId"], {})
                if "energy" in point:
                    for a in actions:
                        if a["eventId"] == e["eventId"] and a["side"] == "self" and a["kind"] in ("fast", "charge"):
                            a["points"].append({"turn": t, **point})
                            break
                if "hpPercent" in point:
                    own = [a for a in actions if a["side"] == "self" and a["startTurn"] <= t <= a["endTurn"]]
                    if len(own) == 1:
                        own[0]["points"].append({"turn": t, **point})
                    else:
                        add(e, "observation", None, t, t, side="self", points=[{"turn": t, **point}])
            packet = {"schema": "battle-model-public-timeline-v1", "turns": turns, "matchups": matches, "actions": actions,
                      "terminalBoundary": boundary}
            return packet if len(json.dumps(packet, ensure_ascii=False).encode()) <= 420000 else None
        except Exception:
            return None
