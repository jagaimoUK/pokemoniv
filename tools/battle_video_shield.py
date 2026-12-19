"""Opt-in local shadow/hex shield-screen evidence, not an action or sound."""
from fractions import Fraction
import argparse, json, re, sys
from pathlib import Path
if __package__:
    from .battle_video_features import analyse, get_video_window, probe, run, source_signature
else:
    from battle_video_features import analyse, get_video_window, probe, run, source_signature

WIDTH, HEIGHT=144,320
STEPS=tuple(round(k*.63) for k in range(2,25,2))


def violet_edges(rgb):
    mask=bytearray(WIDTH*HEIGHT)
    pixels=[]
    for y in range(50,272):
        for x in range(8,136):
            pos=y*WIDTH+x
            r,g,b=rgb[3*pos:3*pos+3]
            if r>=165 and b>=165 and r-g>=19 and b-g>=16:
                mask[pos]=1
                if not x%2 and not y%2 and 21<=x<=122 and y<=247:
                    pixels.append((x,y))
    cells=set()
    for x,y in pixels:
        block=x//12,y//12
        if block in cells:
            continue
        for sign in (-1,1):
            n=0
            for k,o in enumerate(STEPS,1):
                j=(y+2*k)*WIDTH+x+sign*o
                n+=bool(mask[j-1] or mask[j] or mask[j+1])
            if n>=9:
                cells.add(block)
                break
    return sum(mask),len(cells)


def onsets(rows, method):
    threshold=400 if method=="color_baseline" else 4
    seen_negative=0
    pending=None
    events=[]
    prior=None
    for i,t,area,edges in rows:
        value=area if method=="color_baseline" else edges
        if prior and (i!=prior[0]+1 or not 0<t-prior[1]<=100000):
            pending,seen_negative=None,0
        prior=i,t
        if value<threshold:
            pending=None
            seen_negative=min(2,seen_negative+1)
        elif seen_negative>=2 and pending is None:
            pending=t
        elif seen_negative>=2:
            events.append(pending)
            pending,seen_negative=None,0
    return events


def visual_signals(source, start_ms, end_ms):
    dim=probe(source,"-select_streams","v:0","-show_entries","stream=width,height")["streams"][0]
    if not .40<=dim["width"]/dim["height"]<=.54:
        raise ValueError("shield detector requires the calibrated portrait aspect ratio")
    origin,window,_,ambiguous=get_video_window(source,start_ms*1000,end_ms*1000)
    first,last=window[0][0],window[-1][0]
    if last-first>1800:
        raise ValueError("shield windows must contain at most 1800 source frames")
    filt=f"select=between(n\\,{first}\\,{last}),scale={WIDTH}:{HEIGHT},format=rgb24,showinfo=checksum=0"
    p=run("ffmpeg",source,["-v","info","-nostdin","-copyts"],
          ["-map","0:v:0","-filter_threads","1","-vf",filt,"-fps_mode","passthrough","-f","rawvideo","pipe:1"])
    log=p.stderr.decode(errors="replace")
    bases={Fraction(x) for x in re.findall(r"config in time_base:\s*([0-9]+/[0-9]+)",log)}
    points=re.findall(r"showinfo[^\n]*?\bn:\s*\d+\s+pts:\s*(-?\d+|NOPTS)",log)
    size=WIDTH*HEIGHT*3
    if len(points)!=last-first+1 or len(bases)!=1 or len(p.stdout)!=len(points)*size:
        raise ValueError("cannot verify decoded shield frame binding")
    base=bases.pop()
    rows=[]
    for i,t in window:
        j=i-first
        if points[j]=="NOPTS" or abs(round(int(points[j])*base*1_000_000)-origin-t)>1:
            raise ValueError("probed and decoded presentation times disagree")
        rows.append((i,t,*violet_edges(p.stdout[j*size:(j+1)*size])))
    return rows,ambiguous


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("video",type=Path)
    p.add_argument("--start-ms",type=int,required=True)
    p.add_argument("--end-ms",type=int,required=True)
    p.add_argument("--method",choices=("edges","color_baseline"),default="edges")
    args=p.parse_args()
    try:
        before=source_signature(args.video)
        report=analyse(args.video,args.start_ms,args.end_ms)
        rows,ambiguous=visual_signals(args.video,args.start_ms,args.end_ms)
        if source_signature(args.video)!=before:
            raise ValueError("source changed while analyzing shield appearance")
        report["event_candidates"]={"shield_visible":{
            "method":args.method,"candidates_us":onsets(rows,args.method),
            "unknown_duplicate_frames":ambiguous}}
        print(json.dumps(report))
    except (ValueError,KeyError,OSError) as exc:
        print(f"Shield extraction failed: {exc}",file=sys.stderr)
        return 2
    return 0


if __name__=="__main__":
    sys.exit(main())

