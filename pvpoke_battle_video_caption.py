"""Optional v2 caption hypotheses, not battle facts. No raw OCR text or identifying fields."""
import json,re
from fractions import Fraction

def validate_caption_candidates(doc, master=None):
    rows=doc["caption_candidates"]
    if type(rows)is not list or len(rows)>160:raise ValueError("caption candidates")
    if master is None:
        from pvpoke_battle_video_team import game_data
        try:
            master=json.loads(game_data())
        except (OSError,ValueError,TypeError,ImportError) as error:
            raise ValueError("caption catalog unavailable") from error
    species={x["speciesId"] for x in master.get("pokemon",[])}
    moves={x["moveId"] for x in master.get("moves",[]) if x.get("energy",0)>0}
    last=0;seen=set()
    for row in rows:
        if type(row)is not list or len(row)!=4:raise ValueError("caption candidate layout")
        i,kind,pokemon,move=row
        if type(i)is not int or not last<=i<len(doc["points"]) or kind not in ("entry_candidate","charged_caption_candidate"):raise ValueError("caption candidate position")
        if (i,kind)in seen:raise ValueError("duplicate caption candidate")
        seen.add((i,kind));last=i
        if pokemon is not None and (type(pokemon)is not str or not re.fullmatch("[a-z0-9_]{1,60}",pokemon)or pokemon not in species):raise ValueError("unknown Pokemon identifier")
        if move is not None and (type(move)is not str or not re.fullmatch("[A-Z0-9_]{1,60}",move)or move not in moves):raise ValueError("unknown charged move identifier")
        if pokemon is None and move is None or kind=="entry_candidate" and (pokemon is None or move is not None):raise ValueError("empty or invalid candidate")
    return True

def preserve_same_clip(prior,new):
    """Preserve metadata from older clients only at exact matching source times.
    Missing exact anchors or explicit deletion is a conflict, never nearest-time guessing.
    """
    if not prior.get("caption_candidates"):return new
    def t(doc,point):
        n,d,origin,_=doc["clock"]
        return Fraction((point[1]-origin)*n,d)
    def keys(doc):
        return {(t(doc,doc["points"][i]),kind,pokemon,move)for i,kind,pokemon,move in doc.get("caption_candidates",[])}
    old=keys(prior)
    if "caption_candidates" not in new:
        index={t(new,p):i for i,p in enumerate(new["points"])}
        if not all(k[0]in index for k in old):raise ValueError("old caption anchors missing")
        return dict(new,caption_candidates=sorted([[index[stamp],kind,pokemon,move] for stamp,kind,pokemon,move in old],key=lambda r:(r[0],r[1])))
    if not old<=keys(new):raise ValueError("old caption candidates missing")
    return new
