"""Run the review's deterministic, offline experiments against a chosen checkout."""

import argparse
from collections import Counter
from hashlib import sha256
from itertools import combinations, permutations, product
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

WIN, LOSS, DRAW = "self_ko_win", "opponent_ko_win", "simultaneous_ko"
BATTLE_CLOCK_MS = 270000
LEGACY_CLOCK_MS = 240000
OPPONENTS = range(8, 14)
# Shortlist captured with the original matrix and planner before reversing the preview.
ADDITIONAL_SEARCH_ROSTERS = (
    (0, 1, 2, 3, 4, 5),
    (6, 1, 2, 3, 4, 7),
    (0, 1, 2, 6, 4, 7),
    (6, 1, 2, 7, 4, 5),
    (0, 1, 2, 3, 6, 7),
    (6, 1, 2, 3, 7, 5),
)
STEEL_SAMPLE = (
    "sableye SHADOW_CLAW FOUL_PLAY DRAIN_PUNCH",
    "serperior VINE_WHIP FRENZY_PLANT AERIAL_ACE",
    "dewgong ICE_SHARD ICY_WIND DRILL_RUN",
    "stunfisk_galarian MUD_SHOT ROCK_SLIDE EARTHQUAKE",
    "melmetal THUNDER_SHOCK ROCK_SLIDE DOUBLE_IRON_BASH",
    "tinkaton FAIRY_WIND GIGATON_HAMMER BULLDOZE",
    "alomomola WATERFALL PSYCHIC HYDRO_PUMP",
)


def outcome(row):
    if row["status"] == "completed":
        return {WIN: "W", LOSS: "L", DRAW: "D"}[row["outcome"]]
    if row["reason"] == "timeout" and row.get("elapsed_ms") == row.get("battle_clock_ms", BATTLE_CLOCK_MS):
        return "clock"
    return row["reason"]


def paired(before, after):
    codes = Counter((outcome(a), outcome(b)) for a, b in zip(before, after, strict=True))
    common = [key for key in codes if set(key) <= {"W", "L", "D"}]
    return {
        "requested": len(before),
        "common": sum(codes[key] for key in common),
        "before_wins": sum(codes[key] for key in common if key[0] == "W"),
        "after_wins": sum(codes[key] for key in common if key[1] == "W"),
        "wins_to_losses": codes["W", "L"],
        "losses_to_wins": codes["L", "W"],
        "transitions": {f"{a}/{b}": n for (a, b), n in sorted(codes.items())},
    }


class Replay:
    def __init__(self, root, steel_input=None):
        sys.path.insert(0, str(root))
        import pvpoke_party_core as core
        import pvpoke_party_dynamic as dynamic
        import pvpoke_party_search as search
        from pvpoke_child_env import child_environment
        import tools.party_quality_experiment as fixture

        self.root = root
        self.core = core
        self.dynamic = dynamic
        self.search = search
        self.fixture = fixture
        self.master, self.species, self.catalog, self.cpms = fixture.load_game()
        self.game_path = fixture.SEED / "gamemaster.json"
        self.digest = sha256(self.game_path.read_bytes()).hexdigest()
        self.env = child_environment({"PVP_PVPOKE_SOURCE": str(root / "vendor" / "pvpoke")})
        self.steel_input = steel_input

    def normalize(self, rows):
        result = self.fixture.PartyBuilder._normalize(
            rows, self.catalog, self.species, self.cpms, self.fixture.engine, "synthetic_review")
        if len(result) != len(rows):
            raise ValueError("A synthetic card failed validation")
        return result

    def native(self, cards, trials):
        prepared = [self.dynamic.battle.prepared_card(card) for card in cards]
        rows = []
        for offset in range(0, len(trials), 48):
            rows.extend(self.dynamic._run_stage(
                self.game_path, self.digest, prepared, trials[offset:offset + 48], 10))
        # A legacy checkout ran a shorter clock. Never accept a truncated
        # current battle as a clock expiry merely because it reached 240 s.
        for row in rows:
            if row.get("reason") == "timeout":
                row["battle_clock_ms"] = getattr(self.dynamic, "BATTLE_CLOCK_MS", LEGACY_CLOCK_MS)
        diagnostics = Counter(outcome(row) for row in rows)
        unexpected = set(diagnostics) - {"W", "L", "D", "clock"}
        if unexpected:
            raise RuntimeError(f"Native replay did not complete: {dict(diagnostics)}")
        return rows

    def node(self, command, data):
        return subprocess.run(
            ["node", *command], input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            cwd=self.root, env=self.env, timeout=60, check=True).stdout

    def matrix(self, own, foes):
        requests = [dict(candidates=own, opponents=foes, shields=shield,
                         gamemaster_path=str(self.game_path), gamemaster_sha256=self.digest)
                    for shield in self.search.DIAGONAL]
        data = "".join(json.dumps(row) + "\n" for row in requests).encode()
        lines = self.node(["pvpoke_node_matrix.js"], data).splitlines()
        matrix = {}
        for shield, line in zip(self.search.DIAGONAL, lines, strict=True):
            rows = json.loads(line)["result"]["candidates"]
            for card, result in zip(own, rows, strict=True):
                if not result["label"].startswith(self.species[card["species"]]["speciesName"] + " "):
                    raise ValueError("Matrix candidate order changed")
                for foe, label, score in zip(foes, result["opponents"], result["ratings"], strict=True):
                    if not label.startswith(self.species[foe["species"]]["speciesName"] + " "):
                        raise ValueError("Matrix opponent order changed")
                    matrix[card["id"], foe["id"], shield] = score
        return matrix

    def evaluate_without_wall_budget(self, plans, cards, foes, matrix, options):
        ids = [row["id"] for row in cards]
        indices = {key: i for i, key in enumerate(ids)}

        def worker(refs, *_args, **_kwargs):
            inputs = [(tuple(indices[x] for x in own), tuple(indices[x] for x in foe), left, right)
                      for own, foe, left, right in refs]
            rows = self.native(cards, inputs)
            cells = [dict(row, facts=self.dynamic._evidence(row)) for row in rows]
            return dict(zip(refs, cells, strict=True)), len(cells), 0, self.digest, "offline-replay"

        with patch.object(self.dynamic, "_native", worker):
            return self.dynamic.evaluate(
                plans, dict(zip(ids, cards, strict=True)), foes, matrix, self.master, options)

    def move_order(self):
        cards = self.normalize(self.fixture.cards()[:14])
        own_orders = list(permutations(range(6), 3))
        opponents = (8, 9, 10)

        def evaluate(rows, foe_policy="standard"):
            return self.native(rows, [(own, opponents, "standard", foe_policy) for own in own_orders])

        standard = evaluate(cards)
        swaps = {}
        for slot in opponents:
            original = cards[slot]
            changed, = self.normalize([dict(original, charged1=original["charged2"],
                                            charged2=original["charged1"])])
            swaps[original["species"]] = cards[:slot] + [changed] + cards[slot + 1:]
        return dict(
            moves={species: paired(standard, evaluate(rows)) for species, rows in swaps.items()},
            responses={policy: paired(standard, evaluate(cards, policy))
                       for policy in ("save_shield", "hold", "farm", "stay", "catch")},
        )

    def candidate_search(self):
        cards = self.normalize(self.fixture.cards()[:14])
        matrix = self.matrix(cards[:8], cards[8:])
        ids = [card["id"] for card in cards]
        index = {key: i for i, key in enumerate(ids)}
        clauses = {c["id"]: c["roster_clause_id"] for c in cards}
        pool, foes, base = ids[:8], ids[8:], ids[:6]
        target = [*base[:4], ids[7], base[5]]
        plans, search_stats = self.search.shortlist(
            base, pool, foes, matrix, self.core.weight_rows(cards[8:]), clauses)
        teams = [p["roster"] for p in plans]
        shortlisted = {frozenset(team) for team in teams}
        teams.extend(list(self.search.align(base, team, clauses))
                     for team in combinations(pool, 6)
                     if len({clauses[key] for key in team}) == 6 and frozenset(team) not in shortlisted)
        for plan in plans:
            plan["lost_answers"] = self.search.lost_answers(base, plan["roster"], foes, matrix)

        report = self.evaluate_without_wall_budget(plans, cards, foes, matrix, {})
        fixed = [r for r in report["plans"][0]["runs"] if r["kind"] == "fixed"]

        def fixed_trials(team):
            return [(tuple(index[team[slot]] for slot in run["slots"]),
                     tuple(index[x] for x in report["cases"][run["case"]]), run["self"], run["foe"])
                    for run in fixed]

        all_trials = [fixed_trials(team) for team in teams]
        unique = list(dict.fromkeys(trial for trials in all_trials for trial in trials))
        positions = {key: i for i, key in enumerate(unique)}
        cells = self.native(cards, unique)
        all_plans = [
            dict(roster=team, lost_answers=self.search.lost_answers(base, team, foes, matrix),
                 runs=[dict(cell=positions[key], kind="fixed") for key in trials])
            for team, trials in zip(teams, all_trials, strict=True)
        ]
        ranking = self.dynamic.rank(all_plans, cells)
        target_index = teams.index(target)
        target_plan = all_plans[target_index]

        def species(team):
            return [cards[index[key]]["species"] for key in team]

        orders = list(permutations(OPPONENTS, 3))

        def opponents_in_all_orders(own, roster=cards):
            return self.native(roster, [(own, foe, "standard", "standard") for foe in orders])

        original = opponents_in_all_orders((3, 4, 5))
        swapped = opponents_in_all_orders((3, 7, 5))
        variant, = self.normalize([dict(cards[7], atk=1)])
        changed_cards = cards[:7] + [variant] + cards[8:]
        variant_runs = opponents_in_all_orders((3, 7, 5), changed_cards)
        def equivalent(order):
            if hasattr(self.dynamic, "screen"):
                return order[0],frozenset(order[1:])
            return order
        used = {equivalent(tuple(index[x] for x in case)) for case in report["cases"]}
        unused = [i for i, order in enumerate(orders) if equivalent(order) not in used]
        return dict(
            legal_teams=len(teams), evaluated_static=search_stats["evaluated"], shortlisted=len(plans),
            shortlisted_recommendation=species(report["plans"][report["recommended"]]["roster"]),
            target_shortlisted=frozenset(target) in shortlisted,
            target_roster=species(target),
            exhaustive_recommendation=species(teams[ranking[0]]),
            target_decision=target_plan["decision"], target_lost_answers=target_plan["lost_answers"],
            target_fixed=paired([cells[positions[key]] for key in all_trials[0]],
                                [cells[positions[key]] for key in all_trials[target_index]]),
            all_orders=paired(original, swapped),
            other_orders=paired([original[i] for i in unused], [swapped[i] for i in unused]),
            sableye_iv=dict(before_cp=cards[7]["cp"], after_cp=variant["cp"],
                            before_level=cards[7]["level"], after_level=variant["level"],
                            outcomes=paired(swapped, variant_runs)),
        )

    def additional_search(self):
        cards = self.normalize(self.fixture.cards()[:14])
        matrix = self.matrix(cards[:8], cards[8:])
        ids = [row["id"] for row in cards]
        index = {key: i for i, key in enumerate(ids)}
        base, foes = ids[:6], ids[8:]
        plans = []
        for slots in ADDITIONAL_SEARCH_ROSTERS:
            team = [ids[i] for i in slots]
            plans.append(dict(roster=team, lost_answers=self.search.lost_answers(base, team, foes, matrix)))

        def evaluate(more):
            report = self.evaluate_without_wall_budget(plans, cards, foes[::-1], matrix, {"more": more})
            summaries = []
            for plan in report["plans"]:
                fixed = [
                    [tuple(index[plan["roster"][i]] for i in run["slots"]),
                     tuple(index[q] for q in report["cases"][run["case"]]), run["self"], run["foe"]]
                    for run in plan["runs"] if run["kind"] == "fixed"
                ]
                summaries.append(dict(roster=[index[x] for x in plan["roster"]], fixed=fixed,
                                      counts=plan["counts"], paired=plan["paired"], decision=plan["decision"]))
            return dict(recommended=report["recommended"], ranking=report["ranking"], plans=summaries,
                        requested=report["requested"])

        return dict(off=evaluate(False), on=evaluate(True))

    def steel(self):
        from pvpoke_tournament_cp_evidence import _opponent_builds

        public_rows = [dict(zip(self.fixture.engine.HEADER, [*line.split(), 0, 15, 15], strict=True))
                       for line in STEEL_SAMPLE]
        raw = self.steel_input if self.steel_input is not None else public_rows
        cards = self.normalize(raw)
        variants = {}
        for slot, card in enumerate(cards):
            if self.steel_input is None and slot < 4:
                continue
            cp = raw[slot].get("cp", card["cp"])
            count, choices, error = _opponent_builds(dict(raw[slot], cp=cp),
                                                     self.species, self.cpms, {})
            if error or len(choices) < 2:
                raise ValueError("Hypothetical CP has fewer than two candidates")
            variants[slot] = (count, self.normalize([dict(row, level_override=row["level"])
                                                      for row in choices[:2]]))
        low = [row if i not in variants else variants[i][1][0] for i, row in enumerate(cards)]
        high = low[:5] + [variants[5][1][1], low[6]]
        high_all = [row if i not in variants else variants[i][1][1] for i, row in enumerate(cards)]
        baseline = (0, 1, 2)
        alternative = (0, 3, 2)
        opposing = (6, 4, 5)

        def evaluate(roster, selection, foe_policy="standard", own_policy="standard"):
            return self.native(roster, [(own, foe, own_policy, foe_policy)
                                       for own, foe in product(permutations(selection), permutations(opposing))])

        before = evaluate(low, baseline)
        after = evaluate(low, alternative)
        changed = evaluate(high, alternative)
        shield_hold = evaluate(low, alternative, "save_shield")
        # Hold back the first shield that either CPU would actually spend.
        # Keep the old saved_first_shield field as the opposing-side control.
        own_hold = evaluate(low, alternative, own_policy="save_shield")
        both_hold = evaluate(low, alternative, "save_shield", "save_shield")
        matrix = self.matrix(low[:4], low[4:6])
        targets = [row["id"] for row in low[4:6]]

        def assignments(order):
            return [self.core.max_matching([low[i]["id"] for i in order], targets, matrix, shield)
                    for shield in self.search.DIAGONAL]

        def counts(rows):
            return dict(sorted(Counter(map(outcome, rows)).items()))

        payload = dict(path=str(self.game_path), seed=self.dynamic.paired.SEED,
                       ruleset=self.dynamic.battle.RULESET,
                       rosters=[[self.dynamic.battle.prepared_card(row) for row in roster]
                                for roster in (low, high_all)])
        branches = json.loads(self.node(["-e", STEEL_BRANCHES], json.dumps(payload).encode()))
        branch_outcomes = {
            plan: dict(sorted(Counter(branch["outcome"] for trial in branches for branch in trial["branches"]
                                      if branch["plan"] == plan).items()))
            for plan in ("immediate", "charge_0", "charge_1", "stay")
        }
        return dict(
            source="synthetic" if self.steel_input is None else "local_anonymous_calculation_candidates",
            cp_hypotheses={cards[slot]["species"]: dict(cp=low[slot]["cp"], candidates=items[0])
                           for slot, items in variants.items()},
            separate_steel_assignments={"baseline": assignments(baseline),
                                        "alternative": assignments(alternative)},
            baseline=counts(before), alternative=counts(after), paired=paired(before, after),
            changed_tinkaton_iv=paired(after, changed), saved_first_shield=paired(after, shield_hold),
            own_shield_vs_standard=paired(after, own_hold),
            own_shield_vs_hold=paired(shield_hold, both_hold),
            clock_end_ms=sorted({row.get("elapsed_ms") for row in [*before, *after, *changed, *shield_hold]
                                 if outcome(row) == "clock"}),
            branch_outcomes=branch_outcomes, branches=branches,
        )


STEEL_BRANCHES = """
const assert = require("node:assert/strict");
const {chooseTeamCpu} = require("./pvpoke_rl_team_native.js");
const fs = require("node:fs");
const {path, seed, ruleset, rosters} = JSON.parse(fs.readFileSync(0, "utf8"));
const partyComparison = fs.existsSync("./pvpoke_party_cpu.js");
const {createTeamSession} = require(partyComparison ? "./pvpoke_party_native.js" : "./pvpoke_rl_team_native.js");
const createCpu = partyComparison
  ? require("./pvpoke_party_cpu.js").createPartyCpu : () => chooseTeamCpu;

function run(roster, opener, plan, saveShield) {
  const pick = slots => slots.map(slot => roster[slot]);
  const session = createTeamSession({
    schema: "rl-private-3v3-handoff-v1", ruleset_id: ruleset,
    own_team: pick([0, 2, 3]), opponent_team: pick([5, 4, 6])
  }, {gamemasterPath: path, seed, practiceSwipe: true, practiceCramorant: true, partyComparison});
  const chooseOwn = createCpu(), chooseFoe = createCpu();
  function step(own, foe) {
    assert.ok(session.observe().legal_actions.includes(own), own);
    assert.ok(session.observe(1).legal_actions.includes(foe), foe);
    return session.step([own, foe]);
  }
  function resources(own, foe) {
    // Both sides are reported for synthetic diagnostics. Each CPU receives only its own view.
    return {
      turn: own.turn, elapsed_ms: own.elapsed_ms,
      sableye_hp: own.own.team[0].hp, sableye_energy: own.own.team[0].energy_points,
      own_shields: own.own.shields, own_switch_ms: own.own.switch_timer_ms,
      melmetal_hp: foe.own.team[1].hp, melmetal_energy: foe.own.team[1].energy_points,
      foe_shields: foe.own.shields, foe_switch_ms: foe.own.switch_timer_ms,
    };
  }
  for (let i = 0; i < opener; i++) {
    step("fast", "fast");
    step("wait", "wait");
  }
  step("fast", "switch_1");
  const start = resources(session.observe(), session.observe(1));
  let charged = false;
  let committed = false;
  let saved = false;
  let left = null;
  let entry = null;
  let followup = null;
  for (let decision = 0; decision < 350; decision++) {
    const own = session.observe();
    const foe = session.observe(1);
    let a = chooseOwn(own);
    let b = chooseFoe(foe);
    if (saveShield && !saved && b === "shield_yes") {
      b = "shield_no";
      saved = true;
    }
    if (!committed && own.own.team[0].hp === 0) {
      left = resources(own, foe);
      committed = true;
    } else if (!committed && own.phase === "turn") {
      if (plan === "stay") {
        if (a.startsWith("switch_")) a = own.legal_actions.includes("fast") ? "fast" : "wait";
      } else if ((plan === "immediate" || charged) && own.legal_actions.includes("switch_1")) {
        a = "switch_1";
        left = resources(own, foe);
        committed = true;
      } else if (!charged && own.legal_actions.includes(plan)) {
        a = plan;
        charged = true;
      } else {
        a = own.legal_actions.includes("fast") ? "fast" : "wait";
      }
    }
    const stepResult = step(a, b);
    const next = stepResult.observation;
    if (next && !entry && own.own.active_slot === 0 && next.own.active_slot !== 0) {
      const member = next.own.team[next.own.active_slot];
      const incoming = own.own.team[next.own.active_slot];
      const change = next.recent_events.findLast(event=>event.kind==="switch" && event.actor==="self");
      entry = {slot: next.own.active_slot, species: member.species,
               hp: incoming.hp, energy: incoming.energy_points, turn: change?.turn ?? next.turn,
               event_seq: next.recent_events.at(-1)?.seq ?? 0};
    }
    if (next && entry && !followup && next.turn >= entry.turn) {
      const charge = next.recent_events.find(event =>
        event.seq > entry.event_seq && event.kind === "charged" &&
        event.actor === "self" && event.species === entry.species);
      if (charge) {
        followup = {move: charge.move_id, turns_since_entry: charge.turn - entry.turn,
                    hp_lost: charge.own_hp_at_charge == null ? null : entry.hp - charge.own_hp_at_charge};
      }
    }
    if (stepResult.info.outcome) return {plan, start, left, entry, followup, charged, saved,
      outcome: stepResult.info.outcome, elapsed_ms: stepResult.info.elapsed_ms};
  }
  throw Error("Synthetic branch exceeded its decision ceiling");
}
const results = [];
for (const [variant, roster] of rosters.entries()) {
  for (const opener of [0, 2, 4]) {
    for (const save of [false, true]) {
      const branches = ["immediate", "charge_0", "charge_1", "stay"]
        .map(plan => run(roster, opener, plan, save));
      results.push({variant, opener, save, branches});
    }
  }
}
console.log(JSON.stringify(results));
"""


SCENARIOS = ("move_order", "candidate_search", "steel", "additional_search")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--scenario", action="append", choices=SCENARIOS)
    parser.add_argument("--steel-input", type=Path, help="Optional local file of anonymous calculation candidates")
    args = parser.parse_args()
    steel_input = None
    if args.steel_input is not None:
        steel_input = json.loads(args.steel_input.read_bytes())
        fields = {"species", "fast", "charged1", "charged2"}
        if (not isinstance(steel_input, list) or len(steel_input) != len(STEEL_SAMPLE)
                or any(not isinstance(row, dict) or set(row) != fields | {"cp"}
                       or any(not isinstance(row[k], str) for k in fields)
                       or type(row["cp"]) is not int or not 10 <= row["cp"] <= 1500
                       for row in steel_input)):
            parser.error("--steel-input requires seven cards with a species, moves, and hypothetical CP")
        steel_input = [dict(row, atk=0, **{"def": 15}, hp=15) for row in steel_input]
    replay = Replay(args.repo.resolve(), steel_input)
    result = dict(data="synthetic" if steel_input is None else "synthetic_with_local_cp_hypotheses",
                  seed=replay.dynamic.paired.SEED, gamemaster_sha256=replay.digest)
    for scenario in args.scenario or SCENARIOS:
        result[scenario] = getattr(replay, scenario)()
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
