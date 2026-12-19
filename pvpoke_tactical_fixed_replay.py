"""Shared execution and synthetic roster for fixed tactical replays."""
import pvpoke_team_battle as battle

SELECTOR = "tactical_problem"
_ROSTER = (
    ("quagsire", "MUD_SHOT", "AQUA_TAIL", "STONE_EDGE", 28.5),
    ("clodsire", "POISON_STING", "STONE_EDGE", "EARTHQUAKE", 30),
    ("azumarill", "BUBBLE", "ICE_BEAM", "PLAY_ROUGH", 45.5),
    ("fearow", "PECK", "DRILL_PECK", "DRILL_RUN", 28),
    ("skarmory", "STEEL_WING", "SKY_ATTACK", "BRAVE_BIRD", 27),
    ("wigglytuff", "CHARM", "ICY_WIND", "SWIFT", 29.5),
)


def prepare_rosters(game_data, *, own_order=(0, 1, 2), cpu_order=(0, 1, 2)):
    rows = [{"species": species, "fast": fast, "charged1": first, "charged2": second,
             "atk": 0, "def": 15, "hp": 15, "level_override": level}
            for species, fast, first, second, level in _ROSTER]
    own = battle.prepare_free_roster([rows[index] for index in own_order], size=3, label="固定局面", **game_data)
    cpu = battle.prepare_free_roster([rows[3 + index] for index in cpu_order], size=3, label="固定局面CPU", **game_data)
    return own, cpu


def start(sessions, scope, gamemaster, replay_type, game_data, *, own_order=(0, 1, 2), cpu_order=(0, 1, 2)):
    try:
        own, cpu = prepare_rosters(game_data, own_order=own_order, cpu_order=cpu_order)
        replay = replay_type(gamemaster.read_bytes())
    except (OSError, battle.BattleRequestError) as error:
        raise battle.BattleRequestError(422, "固定局面の編成を確認できません") from error
    return sessions.start(scope, None, own, cpu, None, quick=True, fixed_replay=replay)


def new_public_events(before, after):
    last = max((event["seq"] for event in before["recent_events"]), default=0)
    fresh = [event for event in after["recent_events"] if event["seq"] > last]
    if not fresh or [event["seq"] for event in fresh] != list(range(last + 1, last + 1 + len(fresh))):
        raise ValueError("The public event sequence is incomplete")
    return fresh


def step_public(environment, current, action):
    if not current or action not in current["legal_actions"]:
        raise ValueError("The fixed exercise requires a legal action")
    next_view, _, ended, stopped, _ = environment.step(action)
    if not next_view or ended or stopped:
        raise ValueError("The fixed exercise ended before the decision could be verified")
    return battle.public_observation(next_view, environment.ui_fast_timing())
