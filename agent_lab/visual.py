"""Local visual review of rendered frames. Advisory findings never modify functional scores."""
from math import isfinite

LABELS = {"clipped": "文字越出画布", "overlap": "文字区域重叠",
          "small": "手机上文字偏小", "contrast": "文字区域明暗差小"}


def _percentile(hist, n):
    for i, count in enumerate(hist):
        n -= count
        if n <= 0:
            return i
    return 255


def inspect_frame(image, boxes):
    """Use transformed ink bounds and the actual pixels. No OCR or model connection."""
    warnings, seen = [], []
    grey = image.convert("L")
    for box in boxes[:80]:
        if (not isinstance(box, list) or len(box) != 6 or
                not all(type(v) in (int, float) and isfinite(v) and abs(v) < 10000 for v in box)):
            continue
        x, y, r, b, font, chars = box
        area = (r-x)*(b-y)
        if r <= x or b <= y or r <= 0 or x >= 960 or y >= 540 or b <= 0 or area < 30:
            continue
        if any(abs(x-p[0]) <= 2 and abs(y-p[1]) <= 2 and abs(r-p[2]) <= 2 and abs(b-p[3]) <= 2 for p in seen):
            continue  # repeated draw for an outline or shadow
        def flag(kind):
            if all(item["kind"] != kind for item in warnings):
                warnings.append({"kind":kind, "bounds":list(map(round, box[:4]))})
        if x < -2 or y < -2 or r > 962 or b > 542:
            flag("clipped")
        if chars >= 3 and 0 < font * (390 / 960) < 9:
            flag("small")
        for u,v,w,h in seen:
            overlap = max(0, min(w,r)-max(u,x))*max(0, min(h,b)-max(v,y))
            if overlap > .35 * min(area,(w-u)*(h-v)):
                flag("overlap")
        seen.append((x,y,r,b))
        if area < 160 or chars < 2:
            continue
        region = grey.crop((round(max(0,x)*grey.width/960), round(max(0,y)*grey.height/540),
                            round(min(960,r)*grey.width/960), round(min(540,b)*grey.height/540)))
        pixels = region.width * region.height
        if pixels < 60:
            continue
        hist = region.histogram()
        if _percentile(hist, pixels*.95) - _percentile(hist, pixels*.05) < 42:
            flag("contrast")
    return {"texts":len(seen), "warnings":warnings}


def review(frames):
    findings = []
    for label, frame in frames.items():
        for warning in frame["warnings"]:
            if not any(f["kind"] == warning["kind"] for f in findings):
                findings.append({**warning, "frame":label, "message":LABELS[warning["kind"]]})
    count = sum(f["texts"] for f in frames.values())
    return {"status":"review" if findings else "clear" if count else "unmeasured",
            "frames":len(frames), "texts":count, "findings":findings}
