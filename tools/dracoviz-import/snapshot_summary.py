"""Observed registration statistics. No inferred game selections or win rates."""
from collections import Counter

def summarize_view(view):
    """Project a verified owner-local saved view without altering source or tokens."""
    raw=view["raw"]
    players=view["participants"]
    teams=[p for p in players if len(p["slots"]) == 6]
    count=len(teams)
    frequencies=Counter()
    invalid_cp=missing_cp=0
    for p in teams:
        keys=set()
        for s in p["slots"]:
            if s["cp"] is None: missing_cp+=1
            elif s["cp"]<10: invalid_cp+=1
            # Form displayed by provider is retained; purified remains in raw slot details.
            key=s["species"]
            keys.add(key)
        frequencies.update(keys)
    rankings=[{"species":species,"count":n,"denominator":count}
              for species,n in sorted(frequencies.items(),key=lambda kv:(-kv[1],kv[0]))]
    roster_rows=[]
    for player in players:
        i=player["snapshotParticipantIndex"]
        slots=player["slots"]
        roster_rows.append({
            "snapshotParticipantIndex":i,"name":player["name"],"participantToken":player["participantToken"],
            "reviewedRosterToken":player["reviewedRosterToken"],
            "rosterSourceIndex":player.get("rosterSourceIndex",i) if slots else None,
            "rosterStatus":"observed" if slots else "unavailable",
            "invalidCp":sum(s["cp"] is not None and s["cp"]<10 for s in slots),
            "missingCp":sum(s["cp"] is None for s in slots),
            "slots":slots,
        })
    return {"raw":{k:raw[k] for k in ("provider","nativeTournamentId","title","declaredPlayers","bracketCoverage")},
            "snapshot_id":view["snapshot_id"],
            "imported_at":view["imported_at"],"observed_at":view["observed_at"],
            "participants_count":raw["declaredPlayers"],"visible_rosters":count,
            "unavailable_rosters":raw["declaredPlayers"]-count,"observed_slots":6*count,
            "invalid_cp_slots":invalid_cp,"missing_cp_slots":missing_cp,
            "bracket_coverage":raw["bracketCoverage"],
            "visible_set_rows":sum(len(r["rows"]) for r in raw["rounds"]),
            "game_selections_available":False,"frequencies":rankings,"denominator":count,
            "participants":roster_rows}
