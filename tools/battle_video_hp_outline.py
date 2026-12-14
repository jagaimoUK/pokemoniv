"""Experimental per-frame localization of the normal HUD opponent HP bar."""
from collections import Counter
from statistics import median


def pale(r,g,b):
    return min(r,g,b)>=151 and max(r,g,b)-min(r,g,b)<=100


def color(r,g,b):
    if g>=170 and b>=115 and g-r>=76 and g-b>=28:
        return 1
    if r>=188 and g>=169 and b<=155 and g-b>=40:
        return 1
    if r>=190 and 60<=g<169 and b<=100 and r-g>=67 and g-b>=30:
        return 2  # previous HP animation/flash, never a wager on current HP
    if r>=186 and g<=108 and b<=118 and r-g>=82 and r-b>=74:
        return 1
    if max(r,g,b)<=143 or r+g+b<=285:
        return 0
    return None


def runs(xs,min_width,max_width):
    a=z=None
    for x in xs:
        if z is None or x-z>4:
            if z is not None and min_width<=z-a<=max_width:
                yield a,z
            a=x
        z=x
    if z is not None and min_width<=z-a<=max_width:
        yield a,z


def locate(frame,w,h,band=(.31,.24,.94,.49)):
    a,t,b,bot=[round(p*n) for p,n in zip(band,(w,h,w,h))]
    # Calibrated portrait normal-HUD role. Do not use during a switch,
    # charged animation, shield or desktop UI without a reviewed scope.
    candidate=[]
    def pixel(x,y):
        k=3*(y*w+x)
        return frame[k],frame[k+1],frame[k+2]
    def bright(x,y):
        return pale(*pixel(x,y))
    min_w,max_w=round(.26*w),round(.305*w)
    min_h,max_h=round(.009*h),round(.017*h)
    lines={y:tuple(runs([x for x in range(a,b,2) if bright(x,y)],min_w-4,max_w))
           for y in range(t,bot)}
    for y,s in lines.items():
        for l,r in s:
            for y2 in range(y+min_h,min(y+max_h+1,bot)):
                for l2,r2 in lines[y2]:
                    if abs(l-l2)>4 or abs(r-r2)>4:
                        continue
                    x0,x1=(l+l2)//2,(r+r2)//2
                    yy=[y+(y2-y)*k//7 for k in (1,2,3,4,5,6)]
                    sides=[sum(any(bright(z,ys) for z in range(max(a,x-2),min(b,x+3))) for ys in yy)
                           for x in (x0,x1)]
                    if min(sides)<4:
                        continue
                    # Require contrast to the line itself: broad sky/streak/HP
                    # labels do not qualify as a rectangle of the same outline.
                    contrast=0
                    for x in range(x0+8,x1-7,max(2,(x1-x0)//9)):
                        if y>=2 and y2+2<h:
                            contrast+=sum(pixel(x,y))-sum(pixel(x,y+2))>=64
                            contrast+=sum(pixel(x,y2))-sum(pixel(x,y2-2))>=64
                    if contrast<10:
                        continue
                    candidate.append((sum(sides)+contrast/8,(x0,y,x1,y2)))
    if not candidate:
        return None,"outline_not_verified",None
    best=max(q for q,_ in candidate)
    cohort=[p for q,p in candidate if q>=best-.8]
    if any(max(p[i] for p in cohort)-min(p[i] for p in cohort)>6 for i in range(4)):
        return None,"multiple_outline_candidates",None
    x0,y0,x1,y1=[round(median(p[i] for p in cohort)) for i in range(4)]
    ys=[y0+(y1-y0)*p//10 for p in (3,4,5,6,7)]
    pad=max(2,round(.005*w))
    result=[]
    for x in range(x0+pad,x1-pad+1):
        votes=Counter(color(*pixel(x,y)) for y in ys)
        v,count=votes.most_common(1)[0]
        result.append(v if count>=3 else None)
    n=len(result)
    bounds=(x0,y0,x1,y1)
    if result.count(2)>=max(2,n//22):
        return None,"damage_animation_color",bounds
    if sum(v in (0,1,2) for v in result)<.85*n:
        return None,"bar_interior_obscured",bounds
    last=max((i for i,v in enumerate(result) if v==1),default=-1)
    empty=min((i for i,v in enumerate(result) if v in (0,2)),default=n)
    if last<0:
        return None,"no_positive_visible_fill",bounds
    if not 0<=empty-last-1<=max(2,round(.02*n)):
        return None,"non_monotone_fill",bounds
    if empty==n and last<n-1:
        return None,"right_fill_edge_unreadable",bounds
    return ((last+1+empty)/(2*n),"measured",bounds)

