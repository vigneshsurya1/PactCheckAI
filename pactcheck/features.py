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
    "brand": "Brand", "view": "View", "room": "Room type", "colour": "Colour", "fit": "Size", "pack": "Pack size",
    "parts": "Includes", "wifi": "Wi-Fi standard", "model": "Model", "battery": "Battery capacity",
    "battery_ah": "Battery capacity", "weight": "Weight", "material": "Material",
}
# Two letters + digits that are not model codes: money, tax codes, numbering.
NOT_MODEL = {"rs", "no", "hsn", "sac", "gst", "id", "pm", "am", "qt", "pc", "sl", "sr", "ph", "pin", "inv"}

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
    sizes = {(float(n) * (1024 if u == "tb" else 1), f"{_num(n)} {u.upper()}") for n, u in re.findall(r"\b(\d+(?:\.\d+)?)\s*(gb|tb)\b", low)}
    memory = [label for _, label in sorted(sizes)]  # smallest first: "8 GB + 512 GB"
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
    m = (re.search(r"\b(\d{1,2})\s*[- ]?\s*(?:years?|yrs?)\s*(?:\w+\s){0,2}warranty", low)
         or re.search(r"warranty\s*[:\-]?\s*(\d{1,2})\s*[- ]?\s*(?:years?|yrs?)\b", low))  # "2-Year Warranty", "Warranty: 1 Year"
    if m:
        found["warranty"] = f"{m.group(1)} year"
    colours = re.findall(r"\b(?:(ocean|graphite|midnight|matte|space|rose|sky|navy|jet|pearl|dark|light|deep|royal|forest"
                         r"|mint|charcoal|warm|cool|ivory)\s+)?(black|white|grey|gray|silver|gold|blue|red|green|pink|purple"
                         r"|yellow|orange|brown|beige|maroon|teal|navy|cream)\b", low)
    if colours:
        shade, base = colours[0]
        found["colour"] = " ".join(w for w in (shade, base.replace("gray", "grey")) if w).title()
    m = re.search(r"\b(?:shoe\s*|uk\s*|us\s*|eu\s*)?size\s*[:\-]?\s*(\d{1,2}(?:\.5)?)\b(?!\s*(?:inch|in\b|cm|\"))", low)
    if m:
        found["fit"] = f"Size {m.group(1)}"
    m = re.search(r"\bpack\s*of\s*(\d{1,3})\b|\b(\d{1,3})\s*[- ]?(?:pack|pcs|pieces)\b", low)
    if m:
        found["pack"] = f"Pack of {m.group(1) or m.group(2)}"
    # dict.fromkeys: the same detail can appear twice (variant line and its quoted source) — count it once
    parts = list(dict.fromkeys((n, w.rstrip("s")) for n, w in
                               re.findall(r"\b(\d{1,2})\s*[- ]?(jars?|burners?|blades?|drawers?|cameras?)\b", low)))
    if parts:
        found["parts"] = ", ".join(f"{n} {w if w.endswith('s') or n == '1' else w + 's'}" for n, w in parts)
    # "20,000 mAh" power bank / phone battery (OCR may print "20.000 mAh")
    m = re.search(r"\b(\d{1,3}(?:[,.]\d{3})+|\d{3,6})\s*mah\b", low)
    if m:
        found["battery"] = f"{int(re.sub(r'[,.]', '', m.group(1))):,} mAh"
    m = re.search(r"\b(\d{2,4})\s*ah\b", low)  # "150 Ah" inverter battery
    if m:
        found["battery_ah"] = f"{m.group(1)} Ah"
    m = re.search(r"\b(\d{1,3}(?:\.\d{1,2})?)\s*(kg|kgs|g|gm|gms|grams?)\b(?!\s*(?:/|per)\s*m)", low)
    if m:
        unit = "kg" if m.group(2).startswith("kg") else "g"
        found["weight"] = f"{_num(m.group(1))} {unit}"  # "10 kg each", "25 g"
    materials = re.findall(r"\b(cotton|polyester|leather|faux leather|leatherette|silk|wool|woollen|jute|nylon|linen|velvet"
                           r"|stainless steel|steel|aluminium|aluminum|cast iron|iron|brass|copper|glass|ceramic|plastic"
                           r"|bamboo|rubber|marble|granite)\b", low)
    if materials:
        found["material"] = materials[0].replace("aluminum", "aluminium").replace("woollen", "wool").title()
    m = re.search(r"\bwi-?\s?fi\s*(\d)e?\b", low)
    if m:
        found["wifi"] = f"Wi-Fi {m.group(1)}"
    codes = [f"{a}{b}".upper() for a, b in re.findall(r"\b([a-z]{2})\s?-?(\d{3,4})\b", low) if a not in NOT_MODEL]
    if codes:
        found["model"] = codes[0]  # "AX1800", "AC 1200", "HD9200"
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
    found = [(LABELS[key], promised[key], billed[key]) for key in promised
             if key in billed and promised[key] != billed[key]]
    p_ed, b_ed = edition(promised_text), edition(billed_text)
    if p_ed != b_ed and b_ed is not None and (p_ed is not None or b_ed in LESSER_EDITIONS):
        # "EchoSound Max" billed as "EchoSound Mini", or "FitPulse Smartwatch" billed as "Smartwatch Lite".
        # A promised edition missing from the bill is not flagged: bills often shorten names.
        found.append(("Model edition", p_ed or "standard", b_ed))
    return found


EDITIONS = {"pro": "Pro", "max": "Max", "plus": "Plus", "ultra": "Ultra", "air": "Air", "mini": "Mini", "lite": "Lite",
            "neo": "Neo", "basic": "Basic"}
LESSER_EDITIONS = {"Mini", "Lite", "Neo", "Basic"}


def edition(text: str) -> str | None:
    """The model edition in a product name: 'EchoSound Max Speaker' -> 'Max', 'Smartwatch Lite' -> 'Lite'."""
    low = re.sub(r"\s+", " ", text.lower())
    # "Air Fryer", "Air Conditioner" … are products, not the Air edition; "Pro" must be a whole word.
    low = re.sub(r"\bair\s+(?:fryer|conditioner|purifier|cooler|cushion|bed|compressor|freshener)", " ", low)
    found = [EDITIONS[w] for w in re.findall(r"\b(" + "|".join(EDITIONS) + r")\b", low)]
    return found[-1] if found else None
