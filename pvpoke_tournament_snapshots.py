"""Short-lived owner-only authority for tournament analysis, not a report cache."""
from dataclasses import dataclass
from itertools import combinations
import json
import secrets
from threading import Lock
import time

from pvpoke_tournament_ai import (REPORT_SCHEMA_REGISTERED, REPORT_SCHEMA_EVENT, Snapshot, _atom, _body, _native_input, _owner,
                                 _report_safe, CASE_ID, REDACT_TOKEN, REQUEST_ID, digest)
from pvpoke_tournament_budget import Denied

MAX_OWNERS = 8
TTL = 180


def _known_picks(match):
    return {v for v in (match["lead"],*match["bench"]) if v is not None}


def _same_rows(left,right,key):
    if len(left)!=len(right):
        return False
    return {key(row):row for row in left}=={key(row):row for row in right}


def _observations_are_consistent(report,catalog_ids):
    """Recalculate browser observations, not its numerical battle claims."""
    o=report["observations"]
    matches=o["matches"]
    roster_species={v for roster in report["rosters"].values() for v in roster if v is not None}
    seen=set()
    series={}
    predecessor={}
    match_picks=[]
    for row in matches:
        picked=_known_picks(row)
        if len(picked)!=sum(v is not None for v in (row["lead"],*row["bench"])):
            return False
        if row["series"]:
            candidate=series.setdefault(row["series"],f"S{len(series)+1:02d}")
            if candidate!=row["series"]:
                return False
        if row["game"] is not None:
            if row["series"] is None:
                return False
            key=(row["series"],row["game"])
            if key in predecessor:
                return False
            predecessor[key]=row
        seen.update(picked)
        match_picks.append(picked)
    if any(s not in catalog_ids for s in roster_species|seen):
        return False
    known_lead=sum(row["lead"] is not None for row in matches)
    known_trio=sum(len(picks)==3 for picks in match_picks)
    known_distinct=seen|{v for v in report["rosters"]["opponent"] if v is not None}
    sample=dict(matches=len(matches),lead_known=known_lead,lead_unknown=len(matches)-known_lead,
                trio_known=known_trio,trio_unknown=len(matches)-known_trio)
    if o["sample"]!=sample:
        return False
    freq=[]
    for sid in known_distinct:
        freq.append(dict(species=sid,lead=dict(observed=sum(row["lead"]==sid for row in matches),known=known_lead),
                         selected=dict(observed=sum(len(picks)==3 and sid in picks for picks in match_picks),known=known_trio),
                         seen_in_partial=sum(len(picks)<3 and sid in picks for picks in match_picks)))
    if not _same_rows(o["frequencies"],freq,lambda row:row["species"]):
        return False
    grouped={}
    for picks in match_picks:
        for combo in combinations(sorted(picks),2):
            row=grouped.setdefault(combo,dict(species=list(combo),observed=0,known=known_trio,seen_in_partial=0))
            row["observed" if len(picks)==3 else "seen_in_partial"]+=1
    if not _same_rows(o["co_picks"],list(grouped.values()),lambda row:tuple(row["species"])):
        return False
    bo=[]
    for row,picks in zip(matches,match_picks):
        if row["game"] is None:
            continue
        previous=predecessor.get((row["series"],row["game"]-1))
        if previous is not None:
            previous_picks=_known_picks(previous)
            bo.append(dict(previous=previous["id"],current=row["id"],
                           lead_changed=None if None in (row["lead"],previous["lead"]) else row["lead"]!=previous["lead"],
                           trio_changed=None if len(picks)!=3 or len(previous_picks)!=3 else picks!=previous_picks))
    return bo==o["bo3_changes"]


@dataclass
class _Entry:
    id: str
    version: str
    digest: str
    report: str
    cases: str
    expires: float
    taken: bool = False


class TournamentSnapshots:
    def __init__(self,*,monotonic=time.monotonic):
        self._memory={}
        self._lock=Lock()
        self._now=monotonic

    def capture(self,actor,packet,*,catalog_ids,approved_cases=None,verified_analysis=None,catalog=None):
        owner=_owner(actor)
        try:
            report_bytes=_body(packet)
            report=json.loads(report_bytes)
        except Denied:
            raise
        except (ValueError,TypeError,RecursionError):
            raise Denied("invalid_input",400) from None
        if not _report_safe(report):
            raise Denied("invalid_input",400)
        if report["schema"] == REPORT_SCHEMA_EVENT:
            from pvpoke_tournament_event_analysis import valid_report
            if type(catalog) is not dict or not valid_report(report,catalog) or approved_cases:
                raise Denied("invalid_event_projection",400)
        elif not _observations_are_consistent(report,catalog_ids):
            raise Denied("invalid_input",400)
        if report["schema"] == REPORT_SCHEMA_REGISTERED:
            if type(catalog) is not dict:
                raise Denied("catalog_unavailable",503)
            for species,moves in zip(report["rosters"]["opponent"],report["opponent_moves"]):
                row=catalog.get(species,{})
                for kind,move in moves.items():
                    if move is not None and move not in row.get("fastMoves" if kind=="fast" else "chargedMoves",()):
                        raise Denied("invalid_registered_move",422)
        actual={"static":None,"dynamic":None} if verified_analysis is None else verified_analysis
        # The browser never supplies this trusted argument. If the existing
        # server calculation cannot be attributed to this exact owner/revision,
        # not providing it safely prevents shipping a forged numeric claim.
        try:
            if not isinstance(actual,dict) or _body(report["analysis"])!=_body(actual):
                raise Denied("calculation_provenance_required",422)
        except Denied:
            raise
        except (ValueError,TypeError,RecursionError):
            raise Denied("calculation_provenance_required",422) from None
        if approved_cases is None:
            approved_cases={}
        try:
            if type(approved_cases) is not dict or len(approved_cases)>8 or any(not _atom(c,CASE_ID) for c in approved_cases):
                raise Denied("case_unavailable",422)
            cases={cid:_native_input(payload,report) for cid,payload in approved_cases.items()}
            case_bytes=_body(cases,16*1024)
        except Denied:
            raise
        except (ValueError,TypeError,RecursionError):
            raise Denied("case_unavailable",422) from None
        entry=_Entry(secrets.token_hex(16),digest([report_bytes,case_bytes]),digest(report),report_bytes,case_bytes,self._now()+TTL)
        with self._lock:
            stamp=self._now()
            self._memory={k:v for k,v in self._memory.items() if v.expires>stamp}
            if owner not in self._memory and len(self._memory)>=MAX_OWNERS:
                raise Denied("concurrent_limit",429)
            self._memory[owner]=entry
        return dict(snapshot_id=entry.id,input_digest=entry.digest,expires_in_seconds=TTL)

    def take(self,actor,snapshot_id,input_digest):
        owner=_owner(actor)
        if not _atom(snapshot_id,REQUEST_ID) or not _atom(input_digest,REDACT_TOKEN):
            raise Denied("invalid_input",400)
        with self._lock:
            entry=self._memory.get(owner)
            if entry is None or entry.id!=snapshot_id or entry.expires<=self._now():
                raise Denied("not_found",404)
            if entry.digest!=input_digest:
                raise Denied("stale_input",409)
            if entry.taken:
                raise Denied("duplicate_request",409)
            entry.taken=True

        def current():
            with self._lock:
                if self._memory.get(owner) is entry and entry.expires>self._now():
                    return entry.version
            return None

        return Snapshot(owner,entry.version,json.loads(entry.report),json.loads(entry.cases),current)
