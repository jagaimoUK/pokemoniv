"""Server-only restoration of a tactical exercise from a legal replay prefix.

The browser does not supply the seed, action prefix, or private roster. This
module uses the regular quick battle worker rather than importing a snapshot
of HP, energy, clocks, or RNG. A changed ruleset can invalidate a fixture.
"""
from contextlib import contextmanager
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory


class FrontierUnavailable(ValueError):
    """The pinned exercise no longer reaches a valid decision."""


@dataclass(frozen=True, slots=True)
class PinnedTrialMaster:
    """Server-owned verified bytes; stage a separate read-only copy per session."""

    content: bytes = field(repr=False)
    digest: str

    def __post_init__(self):
        if type(self.content) is not bytes or sha256(self.content).hexdigest() != self.digest:
            raise ValueError("Tactical GameMaster checksum mismatch")

    @contextmanager
    def staged(self):
        with TemporaryDirectory(prefix="pokemoniv-task86-") as directory:
            path = Path(directory) / "gamemaster.json"
            path.write_bytes(self.content)
            path.chmod(0o400)
            yield path


@dataclass(frozen=True, slots=True)
class TacticalFrontier:
    seed: int
    prefix: tuple[str, ...]
    phase: str
    choices: tuple[str, ...]
    max_hp_percent: int | None = None
    expected_turn: int | None = None
    verify_fast_finish: bool = False
    verify_shield_tradeoff: bool = False
    switch_catch_slot: int | None = None
    banked_charge_slot: int | None = None
    switch_window_slot: int | None = None
    faint_replacement_slot: int | None = None
    verify_comeback: bool = False
    verify_hold_lead: bool = False
    verify_charge_timing: bool = False

    def __post_init__(self):
        if type(self.seed) is not int or not 0 <= self.seed <= 0xffffffff:
            raise ValueError("Invalid tactical seed")
        if (type(self.prefix) is not tuple or not 1 <= len(self.prefix) <= 128 or
                any(type(action) is not str or not 1 <= len(action) <= 24 for action in self.prefix)):
            raise ValueError("Invalid tactical prefix")
        if self.phase not in ("turn", "shield", "replace"):
            raise ValueError("Invalid tactical phase")
        if (type(self.choices) is not tuple or not 2 <= len(self.choices) <= 8 or
                any(type(action) is not str or not 1 <= len(action) <= 24 for action in self.choices) or
                len(set(self.choices)) != len(self.choices)):
            raise ValueError("Invalid tactical choices")
        if self.max_hp_percent is not None and (
                type(self.max_hp_percent) is not int or not 1 <= self.max_hp_percent <= 100):
            raise ValueError("Invalid tactical HP bound")
        if self.expected_turn is not None and (
                type(self.expected_turn) is not int or not 1 <= self.expected_turn <= 501):
            raise ValueError("Invalid tactical turn")
        if type(self.verify_fast_finish) is not bool or (self.verify_fast_finish and
                (self.phase != "turn" or not {"fast", "charge_0"}.issubset(self.choices))):
            raise ValueError("Invalid tactical fast-finish requirement")
        if type(self.verify_shield_tradeoff) is not bool or (self.verify_shield_tradeoff and
                (self.phase != "shield" or set(self.choices) != {"shield_yes", "shield_no"})):
            raise ValueError("Invalid tactical shield requirement")
        if self.switch_catch_slot is not None and (
                type(self.switch_catch_slot) is not int or self.switch_catch_slot not in (0, 1, 2) or
                self.phase != "turn" or not {"wait", f"switch_{self.switch_catch_slot}"}.issubset(self.choices)):
            raise ValueError("Invalid tactical switch-catch requirement")
        if self.banked_charge_slot is not None and (
                type(self.banked_charge_slot) is not int or self.banked_charge_slot not in (0, 1, 2) or
                self.phase != "turn" or not {"charge_0", f"switch_{self.banked_charge_slot}"}.issubset(self.choices)):
            raise ValueError("Invalid tactical banked-charge requirement")

        if self.switch_window_slot is not None and (
                type(self.switch_window_slot) is not int or self.switch_window_slot not in (0, 1, 2) or
                self.phase != "turn" or set(self.choices) != {"wait", "fast"}):
            raise ValueError("Invalid tactical switch-window requirement")

        if self.faint_replacement_slot is not None and (
                type(self.faint_replacement_slot) is not int or self.faint_replacement_slot not in (0, 1, 2) or
                self.phase != "turn" or set(self.choices) != {"wait", f"switch_{self.faint_replacement_slot}"}):
            raise ValueError("Invalid tactical faint-replacement requirement")

        if type(self.verify_comeback) is not bool or (self.verify_comeback and
                (self.phase != "turn" or set(self.choices) != {"wait", "fast"})):
            raise ValueError("Invalid tactical comeback requirement")

        if type(self.verify_hold_lead) is not bool or (self.verify_hold_lead and
                (self.phase != "turn" or set(self.choices) != {"switch_0", "switch_2"})):
            raise ValueError("Invalid tactical hold-lead requirement")

        if type(self.verify_charge_timing) is not bool or (self.verify_charge_timing and
                (self.phase != "turn" or set(self.choices) != {"charge_0", "fast"})):
            raise ValueError("Invalid tactical charge-timing requirement")

    def restore(self, environment):
        """Return the decision, not any look-ahead state or hidden information."""
        view = self._replay(environment)
        if self.verify_fast_finish:
            self._prove_fast_finish(environment, view)
            view = self._replay(environment)
        if self.verify_shield_tradeoff:
            self._prove_shield_tradeoff(environment, view)
            view = self._replay(environment)
        if self.switch_catch_slot is not None:
            self._prove_switch_catch(environment, view)
            view = self._replay(environment)
        if self.banked_charge_slot is not None:
            self._prove_banked_charge(environment, view)
            view = self._replay(environment)
        if self.switch_window_slot is not None:
            self._prove_switch_window(environment, view)
            view = self._replay(environment)
        if self.faint_replacement_slot is not None:
            self._prove_faint_replacement(environment, view)
            view = self._replay(environment)
        if self.verify_comeback:
            self._prove_comeback(environment, view)
            view = self._replay(environment)
        if self.verify_hold_lead:
            self._prove_hold_lead(environment, view)
            view = self._replay(environment)
        if self.verify_charge_timing:
            self._prove_charge_timing(environment, view)
            view = self._replay(environment)
        return view

    def _replay(self, environment):
        view, _ = environment.reset(seed=self.seed)
        for action in self.prefix:
            if view is None or action not in view["legal_actions"]:
                raise FrontierUnavailable("Tactical replay no longer matches legal choices")
            view, _, terminated, truncated, _ = environment.step(action)
            if terminated or truncated:
                raise FrontierUnavailable("Tactical replay ended before the exercise")
        if (view is None or view["phase"] != self.phase or
                not set(self.choices).issubset(view["legal_actions"])):
            raise FrontierUnavailable("Tactical decision is no longer reachable")
        if self.expected_turn is not None and view["turn"] != self.expected_turn:
            raise FrontierUnavailable("Tactical decision moved to a different turn")
        if self.max_hp_percent is not None:
            own = view["own"]
            active = own["team"][own["active_slot"]]
            if not 0 < active["hp"] * 100 <= self.max_hp_percent * active["max_hp"]:
                raise FrontierUnavailable("Tactical low-HP condition is no longer met")
        return view

    @staticmethod
    def _prove_fast_finish(environment, view):
        # Bounded witness under the existing CPU, not a claim about every
        # response. No charged move, shield, switch, or hidden opponent stat.
        slot = view["own"]["active_slot"]
        energy = view["own"]["team"][slot]["energy_points"]
        target = view["opponent"]["active_species"]
        for _ in range(8):
            if (view["phase"] != "turn" or view["opponent"]["active_species"] != target):
                break
            action = "fast" if "fast" in view["legal_actions"] else "wait"
            if action not in view["legal_actions"]:
                break
            view, _, ended, stopped, _ = environment.step(action)
            if not view or ended or stopped or view["own"]["active_slot"] != slot:
                break
            active = view["own"]["team"][slot]
            if active["hp"] <= 0:
                break
            if any(row["species"] == target and row["fainted"]
                   for row in view["opponent"]["revealed"]):
                if active["energy_points"] > energy:
                    return
                break
        raise FrontierUnavailable("Tactical fast finish no longer earns energy")

    def _prove_shield_tradeoff(self, environment, view):
        # Only immediate consequences, from identical public positions. This
        # does not prove a general recommendation or win-rate advantage.
        slot = view["own"]["active_slot"]
        shields = view["own"]["shields"]
        max_hp = view["own"]["team"][slot]["max_hp"]
        hp = []
        for action, expected in (("shield_yes", shields - 1), ("shield_no", shields)):
            view, _, ended, stopped, _ = environment.step(action)
            if (not view or ended or stopped or view["own"]["active_slot"] != slot or
                    view["own"]["shields"] != expected or view["own"]["team"][slot]["hp"] <= 0):
                raise FrontierUnavailable("Tactical shield choice no longer preserves both options")
            hp.append(view["own"]["team"][slot]["hp"])
            if action == "shield_yes":
                self._replay(environment)
        if (hp[0] - hp[1]) * 10 < max_hp:
            raise FrontierUnavailable("Tactical shield choice no longer has a meaningful HP trade-off")

    def _prove_switch_catch(self, environment, view):
        # Prove two outcomes of the same existing-CPU response. Hide the
        # response until the player reaches it; do not expose enemy energy.
        own = view["own"]
        lead, target = own["active_slot"], self.switch_catch_slot
        last_seq = max((e["seq"] for e in view["recent_events"]), default=-1)
        turn, elapsed = view["turn"], view["elapsed_ms"]
        initial_hp = [p["hp"] for p in own["team"]]
        if lead == target or own["switch_timer_ms"] != 0:
            raise FrontierUnavailable("Tactical switch catch cannot start")
        effects = []
        for action, receiver in (("wait", lead), (f"switch_{target}", target)):
            out, _, ended, stopped, _ = environment.step(action)
            if (not out or ended or stopped or out["phase"] != "shield" or
                    out["turn"] != turn or out["own"]["active_slot"] != receiver or
                    "shield_no" not in out["legal_actions"]):
                raise FrontierUnavailable("No same-turn charge to catch")
            out, _, ended, stopped, _ = environment.step("shield_no")
            if not out or ended or stopped:
                raise FrontierUnavailable("Tactical switch-catch could not resolve")
            state = out["own"]
            events = [e for e in out["recent_events"] if e["seq"] > last_seq]
            hits = [e for e in events if e["kind"] == "charged" and e["actor"] == "opponent"
                    and e["turn"] == turn and not e["shielded"]]
            switches = [e for e in events if e["kind"] == "switch" and e["actor"] == "self"]
            expected_clock = state["switch_timer_ms"] > 0 if receiver == target else state["switch_timer_ms"] == 0
            if (len(hits) != 1 or state["active_slot"] != receiver or not expected_clock or
                    out["turn"] <= turn or out["elapsed_ms"] <= elapsed or
                    state["shields"] != own["shields"] or
                    not all(0 < row["hp"] < initial_hp[i] if i == receiver else row["hp"] == initial_hp[i]
                            for i, row in enumerate(state["team"])) or
                    (receiver == target and (len(switches) != 1 or switches[0]["seq"] >= hits[0]["seq"] or
                                            switches[0]["turn"] != turn)) or
                    (receiver == lead and switches)):
                raise FrontierUnavailable("Tactical switch catch did not move the charge damage")
            effects.append((hits[0]["species"], hits[0]["move_id"], out["turn"], out["elapsed_ms"]))
            if receiver == lead:
                self._replay(environment)
        if effects[0] != effects[1]:
            raise FrontierUnavailable("Tactical switch catch response is not comparable")

    def _prove_banked_charge(self, environment, view):
        # Prove a voluntary return, not a faint bypassing the switch clock.
        # The bounded witness uses ordinary public/legal choices only.
        lead = view["own"]["active_slot"]
        reserve = self.banked_charge_slot
        initial = view["own"]["team"][lead]
        energy = initial["energy_points"]
        move = initial["charged_moves"][0]
        return_action = f"switch_{lead}"
        initial_elapsed = view["elapsed_ms"]

        def step(action):
            if action not in view["legal_actions"]:
                raise FrontierUnavailable("Tactical banked charge has an illegal action")
            next_view, _, ended, stopped, _ = environment.step(action)
            if next_view is None or ended or stopped or next_view["phase"] == "replace":
                raise FrontierUnavailable("Tactical banked charge cannot return voluntarily")
            return next_view

        if lead == reserve or view["own"]["switch_timer_ms"] != 0:
            raise FrontierUnavailable("Tactical banked charge cannot switch out")
        view = step(f"switch_{reserve}")
        if view["own"]["active_slot"] != reserve or view["own"]["switch_timer_ms"] <= 0:
            raise FrontierUnavailable("Tactical banked charge did not start the switch clock")
        for _ in range(100):
            own = view["own"]
            if own["active_slot"] != reserve or own["team"][lead]["energy_points"] != energy:
                raise FrontierUnavailable("Tactical banked charge did not retain energy on the bench")
            if (view["phase"] == "turn" and own["switch_timer_ms"] == 0 and
                    return_action in view["legal_actions"] and view["elapsed_ms"] > initial_elapsed):
                break
            legal = view["legal_actions"]
            action = next((a for a in ("shield_yes", "shield_no", "fast", "wait") if a in legal), "")
            view = step(action)
        else:
            raise FrontierUnavailable("Tactical banked charge did not reopen the switch window")
        view = step(return_action)
        if view["phase"] == "shield":
            view = step("shield_yes" if "shield_yes" in view["legal_actions"] else "shield_no")
        own = view["own"]
        if (own["active_slot"] != lead or own["team"][lead]["energy_points"] != energy or
                "charge_0" not in view["legal_actions"]):
            raise FrontierUnavailable("Tactical banked charge was not ready after returning")
        last_seq = max((event["seq"] for event in view["recent_events"]), default=-1)
        view = step("charge_0")
        if (view["own"]["team"][lead]["energy_points"] != energy - move["energy_cost"] or
                not any(e["seq"] > last_seq and e["kind"] == "charged" and e["actor"] == "self" and
                        e["move_id"] == move["move_id"] for e in view["recent_events"])):
            raise FrontierUnavailable("Tactical banked charge could not actually fire")

    def _prove_switch_window(self, environment, view):
        # The worker may accept a switch on the tick that reaches zero.
        # Compare at the same public turn and clock, not at a guessed UI timer.
        own = view["own"]
        source, target = own["active_slot"], self.switch_window_slot
        action = f"switch_{target}"
        if (source == target or own["team"][target]["hp"] <= 0 or
                own["switch_timer_ms"] != 1000 or action in view["legal_actions"]):
            raise FrontierUnavailable("Tactical switch window is no longer one turn away")
        last_seq = max((event["seq"] for event in view["recent_events"]), default=-1)

        def branch(first):
            out, _, ended, stopped, _ = environment.step(first)
            if (not out or ended or stopped or out["phase"] != "turn" or
                    out["turn"] != view["turn"] + 1 or out["elapsed_ms"] != view["elapsed_ms"] + 500 or
                    out["own"]["active_slot"] != source or out["own"]["team"][source]["hp"] <= 0 or
                    out["own"]["switch_timer_ms"] != 500):
                raise FrontierUnavailable("Tactical switch window did not advance one normal turn")
            return out

        waited = branch("wait")
        if action not in waited["legal_actions"]:
            raise FrontierUnavailable("Waiting no longer opens the tactical switch window")
        switched, _, ended, stopped, _ = environment.step(action)
        if (not switched or ended or stopped or switched["phase"] != "turn" or
                switched["own"]["active_slot"] != target or switched["own"]["switch_timer_ms"] <= 500 or
                not any(event["seq"] > last_seq and event["kind"] == "switch" and
                        event["actor"] == "self" and event["turn"] == waited["turn"] and
                        event.get("forced") is False for event in switched["recent_events"])):
            raise FrontierUnavailable("The tactical switch was not voluntary")
        self._replay(environment)
        attacking = branch("fast")
        if action in attacking["legal_actions"] or attacking["legal_actions"] != ["wait"]:
            raise FrontierUnavailable("The fast move no longer delays the tactical switch")

    def _prove_faint_replacement(self, environment, view):
        # Benchmark the same incoming charge without shielding in either
        # branch. This proves damage routing and the clock, not a winning line.
        own = view["own"]
        lead, reserve = own["active_slot"], self.faint_replacement_slot
        action = f"switch_{reserve}"
        turn = view["turn"]
        start_hp = [row["hp"] for row in own["team"]]
        species = [row["species"] for row in own["team"]]
        last_seq = max((event["seq"] for event in view["recent_events"]), default=-1)
        if lead == reserve or min(start_hp[lead], start_hp[reserve]) <= 0 or own["switch_timer_ms"] != 0:
            raise FrontierUnavailable("Tactical faint replacement cannot start")

        def resolve(first, receiver):
            out, _, ended, stopped, _ = environment.step(first)
            if (not out or ended or stopped or out["phase"] != "shield" or out["turn"] != turn or
                    "shield_no" not in out["legal_actions"] or out["own"]["active_slot"] != receiver):
                raise FrontierUnavailable("No same-turn charge for tactical faint replacement")
            out, _, ended, stopped, _ = environment.step("shield_no")
            if not out or ended or stopped or out["own"]["shields"] != own["shields"]:
                raise FrontierUnavailable("Tactical faint-replacement charge did not resolve")
            hits = [event for event in out["recent_events"] if event["seq"] > last_seq and
                    event["kind"] == "charged" and event["actor"] == "opponent" and
                    event["turn"] == turn and not event["shielded"]]
            if len(hits) != 1:
                raise FrontierUnavailable("Tactical faint-replacement charge changed")
            return out, hits[0]

        replaced, hit = resolve("wait", lead)
        faint_events = [e for e in replaced["recent_events"] if e["seq"] > hit["seq"] and
                        e["kind"] == "faint" and e["actor"] == "self" and e["species"] == species[lead]]
        saved_hp = [0 if slot == lead else hp for slot, hp in enumerate(start_hp)]
        if (replaced["phase"] != "replace" or replaced["own"]["active_slot"] != lead or
                replaced["own"]["switch_timer_ms"] != 0 or len(faint_events) != 1 or
                action not in replaced["legal_actions"] or
                [p["hp"] for p in replaced["own"]["team"]] != saved_hp):
            raise FrontierUnavailable("Waiting no longer causes an eligible forced replacement")
        incoming, _, ended, stopped, _ = environment.step(action)
        if (not incoming or ended or stopped or incoming["phase"] != "turn" or
                incoming["turn"] != replaced["turn"] or incoming["elapsed_ms"] != replaced["elapsed_ms"] or
                incoming["own"]["active_slot"] != reserve or incoming["own"]["switch_timer_ms"] != 0 or
                [p["hp"] for p in incoming["own"]["team"]] != saved_hp or
                not any(e["seq"] > faint_events[0]["seq"] and e["kind"] == "switch" and
                        e["actor"] == "self" and e["species"] == species[reserve] and e.get("forced") is True
                        for e in incoming["recent_events"])):
            raise FrontierUnavailable("Tactical forced replacement did not preserve the reserve and clock")

        self._replay(environment)
        voluntary, other_hit = resolve(action, reserve)
        hp = [p["hp"] for p in voluntary["own"]["team"]]
        if (voluntary["phase"] != "turn" or voluntary["own"]["active_slot"] != reserve or
                voluntary["turn"] != replaced["turn"] or voluntary["elapsed_ms"] != replaced["elapsed_ms"] or
                (hit["species"], hit["move_id"]) != (other_hit["species"], other_hit["move_id"]) or
                voluntary["own"]["switch_timer_ms"] <= 0 or
                not 0 < hp[reserve] < start_hp[reserve] or
                any(hp[i] != initial for i, initial in enumerate(start_hp) if i != reserve) or
                not any(last_seq < e["seq"] < other_hit["seq"] and e["kind"] == "switch" and
                        e["actor"] == "self" and e["species"] == species[reserve] and e.get("forced") is False
                        for e in voluntary["recent_events"])):
            raise FrontierUnavailable("Tactical voluntary switch did not preserve the lead at a cost")

    def _prove_comeback(self, environment, view):
        # These two bounded continuations are witnesses, not policies or advice
        # that expose the opponent's bench/energy or guarantee a live win.
        remaining = sum(row["hp"] > 0 for row in view["own"]["team"])
        seen_alive = sum(not row["fainted"] for row in view["opponent"]["revealed"])
        if remaining != 1 or seen_alive != 2 or view["own"]["shields"] > view["opponent"]["shields"]:
            raise FrontierUnavailable("Tactical comeback no longer has a public disadvantage")
        self._prove_ko_lines(environment, view, "comeback", (
                (("wait", "fast", "wait", "wait", "fast", "wait", "wait", "charge_0",
                  "wait", "wait", "fast", "wait", "wait", "fast", "wait", "wait"), "self_ko_win", 1),
                (("fast", "wait", "wait", "fast", "wait", "wait", "charge_0", "wait", "wait",
                  "fast", "wait", "wait", "fast", "wait", "wait", "fast", "wait", "wait", "fast"),
                 "opponent_ko_win", -1)))

    def _prove_hold_lead(self, environment, view):
        own, enemy = view["own"], view["opponent"]
        active, reserve = own["team"][1], own["team"][2]
        live = sum(row["hp"] > 0 for row in own["team"])
        seen_alive = sum(not row["fainted"] for row in enemy["revealed"])
        if (live != 3 or len(enemy["revealed"]) != 3 or seen_alive != 2 or
                own["active_slot"] != 1 or reserve["hp"] != reserve["max_hp"] or
                active["hp"] * 2 >= active["max_hp"] or own["shields"] < enemy["shields"]):
            raise FrontierUnavailable("Tactical hold-lead no longer has a public advantage")
        self._prove_ko_lines(environment, view, "hold-lead", (
            ((
                "switch_0", "fast", "wait", "fast", "wait", "fast", "wait", "fast", "wait",
                "charge_0", "wait", "fast", "switch_1", "wait", "fast", "wait", "wait", "fast",
                "wait", "wait", "fast", "wait", "wait", "fast", "wait", "wait", "charge_0",
                "switch_2", "wait", "fast", "wait", "fast", "wait", "fast", "wait", "fast",
                "wait", "charge_0", "wait", "wait", "fast", "wait", "fast", "wait", "fast",
                "wait", "fast", "wait", "charge_0",
            ), "self_ko_win", 1),
            ((
                "switch_2", "fast", "wait", "fast", "wait", "fast", "wait", "fast", "wait",
                "charge_0", "wait", "fast", "wait", "fast", "wait", "fast", "wait", "fast",
                "wait", "charge_0", "wait", "fast", "wait", "fast", "wait", "switch_0", "switch_1",
                "fast", "wait", "wait", "fast", "wait", "wait", "fast", "wait", "wait",
                "switch_0", "wait", "fast", "wait", "fast", "wait", "fast", "wait", "fast",
                "wait", "charge_0", "wait", "wait", "fast", "wait", "fast", "wait", "fast",
                "wait", "fast", "wait", "fast", "wait", "fast", "wait", "charge_0",
            ), "opponent_ko_win", -1),
        ))

    def _prove_ko_lines(self, environment, view, label, lines):
        for sequence, expected, reward in lines:
            for index, action in enumerate(sequence):
                if not view or action not in view["legal_actions"]:
                    raise FrontierUnavailable(f"Tactical {label} line is no longer legal")
                view, score, ended, stopped, info = environment.step(action)
                last = index == len(sequence) - 1
                if (stopped or ended != last or (last and
                        (score != reward or info.get("outcome") != expected or not info.get("training_eligible")))):
                    raise FrontierUnavailable(f"Tactical {label} line no longer returns the expected KO")
            view = self._replay(environment)

    def _prove_charge_timing(self, environment, view):
        # Only completed, visible moves since the opponent's last charge.
        # This is not a promise about its unpublished energy or future inputs.
        own, foe = view["own"], view["opponent"]
        active = own["active_slot"]
        move = own["team"][active]["charged_moves"][0]["move_id"]
        enemy = foe["active_species"]
        public_events = view["recent_events"]
        last_charge = next((e for e in reversed(public_events) if e["actor"] == "opponent" and
                            e["species"] == enemy and e["kind"] == "charged"), None)
        if not last_charge or foe["shields"] != 0:
            raise FrontierUnavailable("The public tactical charge count is unavailable")
        count = sum(e["seq"] > last_charge["seq"] and e["actor"] == "opponent" and
                    e["species"] == enemy and e["kind"] == "fast" for e in public_events)
        if count != 3:
            raise FrontierUnavailable("The public tactical charge count changed")
        last_seq = public_events[-1]["seq"]
        before = own["team"][active]["hp"]

        def resolve(sequence, enemy_fast, enemy_charge, shields):
            out = view
            for action in sequence:
                if not out or action not in out["legal_actions"]:
                    raise FrontierUnavailable("The tactical charge timing line is no longer legal")
                out, _, ended, stopped, _ = environment.step(action)
                if not out or ended or stopped or out["own"]["active_slot"] != active:
                    raise FrontierUnavailable("The tactical charge timing line did not finish normally")
            events = [e for e in out["recent_events"] if e["seq"] > last_seq]
            hits = [e for e in events if e["actor"] == "self" and e["kind"] == "charged" and
                    e["move_id"] == move and not e["shielded"]]
            reply = [e for e in events if e["actor"] == "opponent" and e["kind"] == "charged" and
                     e["species"] == enemy and e["move_id"] == last_charge["move_id"]]
            fast = [e for e in events if e["actor"] == "opponent" and e["kind"] == "fast" and
                    e["species"] == enemy]
            hp = out["own"]["team"][active]["hp"]
            if (out["phase"] != "replace" or out["own"]["shields"] != shields or
                    len(hits) != 1 or len(fast) != enemy_fast or len(reply) != enemy_charge or
                    (reply and not fast[0]["seq"] < reply[0]["seq"] < hits[0]["seq"]) or
                    not any(e["kind"] == "faint" and e["actor"] == "opponent" and
                            e["species"] == enemy and e["seq"] > hits[0]["seq"] for e in events)):
                raise FrontierUnavailable("The tactical charge timing damage exchange changed")
            return hp

        now = resolve(("charge_0",), 0, 0, own["shields"])
        self._replay(environment)
        late = ("fast", "wait", "wait", "charge_0")
        later = resolve(late + ("shield_no",), 1, 1, own["shields"])
        self._replay(environment)
        shielded = resolve(late + ("shield_yes",), 1, 1, own["shields"] - 1)
        if not 0 < later < shielded < now == before:
            raise FrontierUnavailable("The tactical charge timing trade-off disappeared")


def generate_shield_frontier(environment, seed):
    """Search a short legal prefix for a meaningful shield choice.

    This only uses the normal worker's public observations. It does not
    interpret a user's match history or change either side's starting resources.
    """
    view, _ = environment.reset(seed=seed)
    prefix = []
    attempts = 0
    for _ in range(32):
        if not view or view["phase"] not in ("turn", "shield"):
            break
        legal = view["legal_actions"]
        if view["phase"] == "shield" and {"shield_yes", "shield_no"}.issubset(legal) and prefix:
            candidate = TacticalFrontier(seed, tuple(prefix), "shield", ("shield_yes", "shield_no"),
                                         expected_turn=view["turn"], verify_shield_tradeoff=True)
            attempts += 1
            try:
                return candidate, candidate.restore(environment)
            except FrontierUnavailable:
                if attempts >= 3:
                    break
                view = candidate._replay(environment)
                action = "shield_yes"
        else:
            action = "fast" if "fast" in legal else "wait"
        if action not in view["legal_actions"]:
            break
        view, _, ended, stopped, _ = environment.step(action)
        if ended or stopped:
            break
        prefix.append(action)
    raise FrontierUnavailable("No verified generated shield decision")


def generate_banked_charge_frontier(environment, seed):
    """Find a bounded public witness for storing a ready charge on the bench."""
    view, _ = environment.reset(seed=seed)
    prefix = []
    checked = set()
    for _ in range(32):
        if not view or view["phase"] not in ("turn", "shield"):
            break
        legal = view["legal_actions"]
        own = view["own"]
        lead = own["active_slot"]
        if prefix and view["phase"] == "turn" and "charge_0" in legal and own["switch_timer_ms"] == 0:
            for reserve in range(3):
                switch = f"switch_{reserve}"
                if reserve == lead or switch not in legal or (lead, reserve) in checked:
                    continue
                if len(checked) >= 2:
                    raise FrontierUnavailable("No verified generated banked charge")
                checked.add((lead, reserve))
                candidate = TacticalFrontier(seed, tuple(prefix), "turn", ("charge_0", switch),
                                             expected_turn=view["turn"], banked_charge_slot=reserve)
                try:
                    return candidate, candidate.restore(environment)
                except FrontierUnavailable:
                    view = candidate._replay(environment)
                    legal = view["legal_actions"]
        action = next((a for a in ("shield_no", "fast", "wait") if a in legal), None)
        if action is None:
            break
        view, _, ended, stopped, _ = environment.step(action)
        if ended or stopped:
            break
        prefix.append(action)
    raise FrontierUnavailable("No verified generated banked charge")
