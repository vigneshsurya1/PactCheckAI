"""Product features ("dual band", "55 inch", "4K", "256 GB") read from item names, and compared.

Only features written on BOTH the promise and the bill are compared, so a short bill line
never causes a false alarm. Values are normalised: "double band" == "dual band".
"""

from __future__ import annotations

import re

LABELS = {
    "band": "Wi-Fi band", "size": "Screen size", "resolution": "Resolution", "memory": "Memory/storage",
    "speed": "Speed", "power": "Power", "channels": "Sound channels", "capacity": "Capacity",
    "stars": "Energy rating", "warranty": "Warranty", "grade": "Grade", "standard": "Standard",
    "brand": "Brand", "view": "View", "room": "Room type",
}

RESOLUTION = [(r"\b8k\b", "8K"), (r"\b(?:4k|uhd|ultra hd|2160p)\b", "4K"), (r"\b(?:fhd|full hd|1080p)\b", "Full HD"),
              (r"\b(?:hd ready|720p)\b", "HD")]
BAND = {"single": "single band", "dual": "dual band", "double": "dual band", "tri": "tri band", "triple": "tri band"}


def _num(text: str) -> str:
    return text.rstrip("0").rstrip(".") if "." in text else text


def extract(text: str) -> dict[str, str]:
    low = re.sub(r"\s+", " ", text.lower().replace("–", "-"))
    found: dict[str, str] = {}
    m = re.search(r"\b(single|dual|double|tri|triple)[\s-]*band\b", low)
    if m:
        found["band"] = BAND[m.group(1)]
    m = re.search(r"\b(\d{2,3}(?:\.\d)?)\s*(?:-\s*)?(?:inch(?:es)?|in\b|\"|”|cm\b)", low)
    if m:
        unit = "cm" if "cm" in m.group(0) else "inch"
        found["size"] = f"{_num(m.group(1))} {unit}"
    for pattern, value in RESOLUTION:
        if re.search(pattern, low):
            found["resolution"] = value
            break
    memory = sorted({f"{_num(n)} {u.upper()}" for n, u in re.findall(r"\b(\d+(?:\.\d+)?)\s*(gb|tb)\b", low)})
    if memory:
        found["memory"] = " + ".join(memory)
    m = re.search(r"\b(\d+(?:\.\d+)?)\s*(mbps|gbps)\b", low)
    if m:
        found["speed"] = f"{_num(m.group(1))} {m.group(2).replace('bps', 'bps').capitalize()}"
    m = re.search(r"\b(\d{2,5})\s*(?:w|watts?)\b", low)
    if m:
        found["power"] = f"{m.group(1)} W"
    m = re.search(r"\b(\d\.\d(?:\.\d)?)\s*(?:ch\b|channel)", low)
    if m:
        found["channels"] = f"{m.group(1)} CH"
    m = re.search(r"\b(\d{2,4})\s*(?:l|ltr|litres?|liters?)\b", low)
    if m:
        found["capacity"] = f"{m.group(1)} L"
    m = re.search(r"\b([1-5])\s*[- ]?star\b", low)
    if m:
        found["stars"] = f"{m.group(1)} star"
    m = re.search(r"\b(\d{1,2})\s*(?:years?|yrs?)\s*(?:\w+\s){0,2}warranty", low)
    if m:
        found["warranty"] = f"{m.group(1)} year"
    grades = {GRADES[g] for g in re.findall(r"\b(bwp|bwr|mr|marine|commercial|boiling water proof)\b(?:\s*grade)?", low)}
    if len(grades) > 1:
        grades.discard("Commercial")  # "Commercial MR Grade Plywood": MR is the grade
    if grades:
        found["grade"] = " / ".join(sorted(grades))
    codes = sorted({f"IS:{c}" for c in re.findall(r"\bis\s*[:\-]?\s*(\d{2,5})\b", low)})
    if codes:
        found["standard"] = ", ".join(codes)
    views = sorted({v.replace("-", " ").title() + " View" for v in re.findall(
        r"\b(lake|sea|ocean|garden|pool|city|mountain|hill|river|beach|valley|backwater)[\s-]*(?:facing|view)\b", low)})
    if views:
        found["view"] = " / ".join(views)
    room = re.search(r"\b(pool villa|private villa|villa|presidential suite|suite|premium room|deluxe room|deluxe"
                     r"|superior room|executive room|standard room|standard|cottage|houseboat)\b", low)
    if room and re.search(r"room|villa|suite|stay|resort|hotel|cottage|night", low):
        found["room"] = room.group(1).title()
    brands = sorted({BRANDS[b] for b in re.findall(BRAND_RE, low)})
    if brands:
        found["brand"] = " + ".join(brands)
    return found


GRADES = {"bwp": "BWP/Marine", "marine": "BWP/Marine", "boiling water proof": "BWP/Marine", "bwr": "BWR",
          "mr": "MR", "commercial": "Commercial"}
BRANDS = {b: b.title() for b in [
    "blum", "hettich", "hafele", "ebco", "godrej", "century", "greenply", "sainik", "kitply", "merino", "greenlam",
    "lg", "samsung", "sony", "panasonic", "whirlpool", "voltas", "daikin", "bluestar", "blue star", "carrier", "hitachi",
    "bosch", "ifb", "haier", "havells", "philips", "bajaj", "crompton", "usha", "v-guard", "tp-link", "d-link",
    "netgear", "asus", "acer", "dell", "hp", "lenovo", "apple", "xiaomi", "redmi", "oneplus", "realme", "vivo", "oppo",
    "boat", "jbl", "bose", "hyundai", "maruti", "tata", "mahindra", "honda", "toyota", "kia", "asian paints",
    "berger", "nerolac", "jaquar", "hindware", "cera", "kohler", "kajaria", "somany"]}
BRANDS.update({"lg": "LG", "hp": "HP", "ifb": "IFB", "tp-link": "TP-Link", "d-link": "D-Link", "jbl": "JBL"})
BRAND_RE = r"\b(" + "|".join(sorted(map(re.escape, BRANDS), key=len, reverse=True)) + r")\b"


def differences(promised_text: str, billed_text: str) -> list[tuple[str, str, str]]:
    """(feature label, promised value, billed value) for each feature written on both sides that differs."""
    promised, billed = extract(promised_text), extract(billed_text)
    return [(LABELS[key], promised[key], billed[key]) for key in promised
            if key in billed and promised[key] != billed[key]]
