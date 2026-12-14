"""Local review context for audio peaks and attribution-aware fast move labels."""
from bisect import bisect_left, bisect_right


EVENT_STATES={"hit_visible","cancel_visible","unknown"}
UNKNOWN_STATES={"unreviewed","attacker_unknown","start_unknown","outcome_unknown","overlap","timestamp_gap"}


def interval(value):
    if (not isinstance(value,list) or len(value)!=2 or
            any(type(x) is not int or x<0 for x in value) or value[0]>value[1]):
        raise ValueError("invalid native microsecond interval")
    return tuple(value)


def fast_labels(windows):
    """Separate verified-zero/countable windows from evidentiary gaps."""
    ready=[]
    withheld=[]
    seen=[]
    for win in windows:
        a,b=interval(win["window_us"])
        side=win["side"]
        if side not in ("self","opponent") or a>=b or a%1000 or b%1000:
            raise ValueError("fast count requires side and millisecond-aligned outer bounds")
        if any(s==side and max(a,c)<min(b,d) for c,d,s in seen):
            raise ValueError("overlapping reviewed count windows for the same actor")
        seen.append((a,b,side))
        scope=[a//1000,b//1000]
        missing=set(win.get("unknown_reasons",[]))
        if not missing<=UNKNOWN_STATES:
            raise ValueError("unknown fast count reason")
        if win.get("fully_reviewed") is not True:
            missing.add("unreviewed")
        final=[]
        entries=win.get("events")
        if not isinstance(entries,list):
            missing.add("unreviewed")
            entries=[]
        for e in entries:
            if e.get("attacker") not in ("self","opponent"):
                missing.add("attacker_unknown")
            elif e["attacker"]!=side:
                raise ValueError("misassigned attacker in scoped count review")
            if e.get("start_us") is None:
                missing.add("start_unknown")
                continue
            s=interval(e["start_us"])
            if not a<=s[0]<=s[1]<=b:
                raise ValueError("move start outside reviewed count window")
            status=e.get("status")
            if status not in EVENT_STATES:
                raise ValueError("unsupported move outcome")
            if status=="unknown" or e.get("outcome_us") is None:
                missing.add("outcome_unknown")
                continue
            h=interval(e["outcome_us"])
            if not s[1]<=h[0]<=h[1]<=b:
                raise ValueError("outcome times do not follow the move start in this window")
            final.append((s,h,status))
        final.sort()
        if any(u[1][1]>=v[0][0] for u,v in zip(final,final[1:])):
            missing.add("overlap")
        if missing:
            withheld.append({"window_ms":scope,"side":side,"count":None,
                             "reasons":sorted(missing)})
        else:
            ready.append({"window_ms":scope,"side":side,"count":sum(x[2]=="hit_visible" for x in final)})
    return {"countable":ready,"unscored":withheld}


def audio_context(features, event_labels, radius_us=250000, coincidence_us=150000):
    """Annotator-facing amplitude envelope; no audio-source identification."""
    if type(radius_us) is not int or not 20000<=radius_us<=1000000:
        raise ValueError("audio context radius must be 20–1000 ms")
    src=features["audio"]
    if src["status"]!="present":
        return {"status":"source_unavailable","audio_status":src["status"],"candidates":None}
    audio=src["frames"]
    times=[r["t_us"] for r in audio]
    events=[]
    for kind, items in event_labels.items():
        if kind in ("classified_audio_effect","fast_hit_confirmed"):
            continue
        events.extend((kind,interval(e)) for e in items.get("events_us",[]))
    def envelope(lo,hi,origin):
        i,j=bisect_left(times,lo),bisect_right(times,hi)
        return [{"offset_us":r["t_us"]-origin,"rms_dbfs":r["rms_dbfs"],
                 "audio_gap_before":r["gap_before"]} for r in audio[i:j]]
    cues=[]
    for peak in src["candidates_t_us"]:
        near=[{"kind":kind,"visible_interval_us":[a,b],"before_or_after_us":peak-min(max(peak,a),b)}
              for kind,(a,b) in events if a-coincidence_us<=peak<=b+coincidence_us]
        cues.append({"time_us":peak,"source_identification":None,
                     "reason":"visual_overlap_not_attribution" if near else "no_independent_audio_label",
                     "nearby_visual_events":near,
                     "rms_envelope":envelope(peak-radius_us,peak+radius_us,peak)})
    visual=[]
    for kind,(a,b) in events:
        origin=(a+b)//2
        nearby=[peak for peak in src["candidates_t_us"] if a-radius_us<=peak<=b+radius_us]
        visual.append({"kind":kind,"visible_interval_us":[a,b],"envelope_origin_us":origin,
                       "nearby_audio_candidate_us":nearby,"source_identification":None,
                       "rms_envelope":envelope(a-radius_us,b+radius_us,origin)})
    return {"status":"candidates_only","audio_status":src["status"],"candidates":cues,
            "visual_reference_context":visual}

