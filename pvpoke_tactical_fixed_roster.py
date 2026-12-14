"""Shared synthetic roster used by the existing fixed tactical problems."""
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


def start(sessions, scope, gamemaster, replay_type, game_data):
    rows = [{"species": species, "fast": fast, "charged1": first, "charged2": second,
             "atk": 0, "def": 15, "hp": 15, "level_override": level}
            for species, fast, first, second, level in _ROSTER]
    try:
        own = battle.prepare_free_roster(rows[:3], size=3, label="固定局面", **game_data)
        cpu = battle.prepare_free_roster(rows[3:], size=3, label="固定局面CPU", **game_data)
        replay = replay_type(gamemaster.read_bytes())
    except (OSError, battle.BattleRequestError) as error:
        raise battle.BattleRequestError(422, "固定局面の編成を確認できません") from error
    return sessions.start(scope, None, own, cpu, None, quick=True, fixed_replay=replay)
