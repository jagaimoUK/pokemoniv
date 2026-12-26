"""Experimental portrait HUD. Infer no energy, attacker, or turn from a pixel measurement."""
import numpy as np


def _hp(image, offset, limit, left, right):
    # Standard portrait layout at 360x800. Search for a filled horizontal run first,
    # then independently require both edges and the expected extent of the outline.
    roi = image[offset:limit]
    r, g, b = roi.transpose(2, 0, 1)
    green = (g > 142) & (g - r > 66) & (b > 95) & (g - b > 18)
    yellow = (g > 165) & (r > 172) & (g - b > 45) & (r - b > 42)
    red = (r > 175) & (g < 94) & (b < 110) & (r - g > 95)
    fill = green | yellow | red
    luminance = (r + 2*g + b) // 4
    edge = np.diff(fill.astype(np.int8), axis=1)
    mask = (edge == 1) & (np.roll(edge, -2, 0) == 1)
    ys, xs = np.where(mask)
    candidates = []
    for y, x in zip(ys.tolist(), xs.tolist()):
        if not (left <= x <= right and 6 <= y < len(fill)-7):
            continue
        x += 1
        if not fill[y:y+3, x:x+4].all():
            continue
        # Inner width 98 px. A two-line outline must contrast with the row below/above.
        span = slice(x + 2, x + 96)
        for top in range(y-5, y-1):
            top_edge = luminance[top, span] - luminance[top+1, span]
            if (np.abs(top_edge) > 19).mean() < .56:
                continue
            for height in (9, 10, 8):
                bottom = top+height
                if bottom >= len(fill)-1:
                    continue
                bottom_edge = luminance[bottom, span] - luminance[bottom-1, span]
                if (np.abs(bottom_edge) > 19).mean() < .56:
                    continue
                interior = fill[top+2:bottom-1, x:x+98]
                core = fill[top+3:bottom-2, x:x+98].mean(axis=0) >= .6
                size = int(core.sum())
                if size < 3 or core[:size].sum() < size-1:
                    continue
                # A slanted countdown can cover only the top of a bar. Count the
                # longest fully visible fill supported by two neighboring rows.
                runs = np.logical_and.accumulate(interior[:, 1:], axis=1).sum(axis=1) + 1
                longest = int(np.minimum(runs[:-1], runs[1:]).max())
                if longest >= 95:
                    size = longest
                elif longest > size+3:
                    continue
                if size < 94 and (luminance[top+3:bottom-2, x+size+2:x+98] < 155).mean() < .80:
                    continue
                score = np.minimum(abs(top_edge), abs(bottom_edge)).mean()
                candidates.append((float(score), x, top, size))
    if not candidates:
        return None, {"reason": "outline_not_verified"}
    score, x, y, size = max(candidates)
    tail = fill[y+2:y+9, x+1:x+98]
    if size < 94 and (tail.sum(axis=1) >= size+5).sum() >= 2:
        return None, {"reason": "bar_interior_obscured"}
    if any(abs(cx-x) + abs(cy-y) > 7 for s, cx, cy, _ in candidates if s >= .8*score):
        return None, {"reason": "multiple_outline_candidates"}
    return round(size/98, 5), {"method": "portrait_bar", "box_360x800": [x, y+offset, 98, 10]}


def _button(image, cx):
    cy = 716
    a = np.arange(96) * np.pi/48
    def ring(radius):
        return image[np.rint(cy + radius*np.sin(a)).astype(int),
                     np.rint(cx + radius*np.cos(a)).astype(int)]
    if (ring(33).min(axis=1) > 202).mean() > .45:
        return {"reason": "saturated_or_layered"}
    # Require curved boundary evidence independently of any horizontal fill line.
    contour = np.maximum.reduce([np.abs(ring(t-1)-ring(t+1)).max(axis=1)
                                 for t in (25, 26, 27, 28, 29)])
    if (contour > 14).mean() < .51:
        return {"reason": "button_not_verified"}
    candidates = []
    for d in range(-25, 26):
        half = int(np.sqrt(27**2 - (abs(d)+1)**2))-2
        if half < 5:
            continue
        y = d+cy
        top = image[y-1, cx-half:cx+half]
        base = image[y+1, cx-half:cx+half]
        delta = base-top
        strong = delta.max(axis=1) >= 29
        agreement = min(strong[:half].mean(), strong[half:].mean())
        if agreement >= .57 and (np.std(base, axis=0).mean() < 46):
            candidates.append((float(agreement*np.median(delta.max(axis=1))), d))
    if not candidates:
        return {"reason": "no_fill_boundary"}
    strength, depth = max(candidates)
    if abs(depth) > 24:
        return {"reason": "edge_or_saturation"}
    if any(abs(d-depth) > 3 and s >= .65*strength for s, d in candidates):
        return {"reason": "multiple_boundaries"}
    return {"method": "circle_and_horizontal_fill", "display_depth_fraction": round((28-depth)/56, 5),
            "reason": "uncalibrated_display"}


def measure(frame, width, height):
    if (width, height) not in ((360, 800), (720, 1600), (1080, 2400)):
        raise ValueError("portrait detector expects upright 9:20 at 360, 720 or 1080 pixels wide")
    scale = width//360
    rgb = np.frombuffer(frame, dtype=np.uint8).reshape(height, width, 3)
    image = (rgb.astype(np.int16) if scale == 1 else
             rgb.reshape(800, scale, 360, scale, 3).mean(axis=(1, 3)).astype(np.int16))
    raw = dict.fromkeys(("self_hp", "opponent_hp", "self_charge_1", "self_charge_2"))
    quality = {}
    raw["self_hp"], quality["self_hp"] = _hp(image, 310, 542, 13, 148)
    raw["opponent_hp"], quality["opponent_hp"] = _hp(image, 175, 398, 159, 249)
    for field, cx in (("self_charge_1", 111), ("self_charge_2", 248)):
        quality[field] = _button(image, cx)
    flags = [f"{field}:{q['reason']}" for field, q in quality.items() if "reason" in q]
    return raw, flags, quality
