"""Normalize imported recipe text to the family's Australian-style conventions.

Rules:
- Keep teaspoons, tablespoons and cups as written (do not convert them to mL).
- Convert Fahrenheit to Celsius, rounded to the nearest 5°C.
- Convert ounces/pounds to grams (and fluid ounces to mL), rounded to a
  practical 5 g/mL or 10 g/mL step.
- Convert inches to cm/mm, and remove duplicated metric + inch measurements.
- Prefer Australian ingredient and spelling terms (coriander, yoghurt, etc.).
- Replace cooking/kosher salt wording with plain "salt".
"""
from __future__ import annotations

import math
import re

FRACTIONS = {
    "½": 0.5, "⅓": 1 / 3, "⅔": 2 / 3, "¼": 0.25, "¾": 0.75,
    "⅛": 0.125, "⅜": 0.375, "⅝": 0.625, "⅞": 0.875,
}

_NUMBER = r"(?:\d+\s+\d+/\d+|\d+\s+[½⅓⅔¼¾⅛⅜⅝⅞]|\d+/\d+|\d+(?:\.\d+)?|[½⅓⅔¼¾⅛⅜⅝⅞])"


def _fmt(value: float) -> str:
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _round_step(value: float, step: float) -> float:
    """Round a positive value to the nearest step, with halves rounded up."""
    return math.floor(value / step + 0.5) * step


def _fraction(value: str) -> float | None:
    value = value.strip()
    if value in FRACTIONS:
        return FRACTIONS[value]
    m = re.fullmatch(r"(\d+)\s+(\d+)/(\d+)", value)
    if m:
        return int(m.group(1)) + int(m.group(2)) / int(m.group(3))
    m = re.fullmatch(r"(\d+)\s+([½⅓⅔¼¾⅛⅜⅝⅞])", value)
    if m:
        return int(m.group(1)) + FRACTIONS[m.group(2)]
    m = re.fullmatch(r"(\d+)([½⅓⅔¼¾⅛⅜⅝⅞])", value)
    if m:
        return int(m.group(1)) + FRACTIONS[m.group(2)]
    m = re.fullmatch(r"(\d+)/(\d+)", value)
    if m:
        return int(m.group(1)) / int(m.group(2))
    try:
        return float(value)
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Australian words and salt wording
# ---------------------------------------------------------------------------

def _case_like(original: str, replacement: str) -> str:
    if original[:1].isupper() and replacement[:1].islower():
        return replacement[:1].upper() + replacement[1:]
    return replacement


_SALT_PATTERNS = [
    (re.compile(
        r"\b(?:(?:coarse|fine)\s+)?(?:cooking|kosher)\s+salt\s*(?:/|or)\s*"
        r"(?:cooking|kosher)\s+salt\b", re.I,
    ), "salt"),
    (re.compile(
        r"\b(?:(?:coarse|fine)\s+)?(?:cooking|kosher)\s*(?:/|or)\s*"
        r"(?:cooking|kosher)\s+salt\b", re.I,
    ), "salt"),
    (re.compile(
        r"\b(?:(?:coarse|fine)\s+)?(?:cooking|kosher)\s+salt\b"
        r"(?:\s*\(\s*(?:or|sub(?:stitute)?)\s+(?:cooking|kosher)\s+salt\s*\))?",
        re.I,
    ), "salt"),
]


def _replace_salt(text: str) -> str:
    for pattern, replacement in _SALT_PATTERNS:
        text = pattern.sub(lambda m, r=replacement: _case_like(m.group(0), r), text)
    return text


_WORD_REPLACEMENTS = [
    # Herbs, vegetables and aromatics
    (r"\bcilantro\b", "coriander"),
    (r"\barugula\b", "rocket"),
    (r"\bscallions\b", "spring onions"),
    (r"\bscallion\b", "spring onion"),
    (r"\bgreen\s+onions\b", "spring onions"),
    (r"\bgreen\s+onion\b", "spring onion"),
    (r"\byellow\s+onion(s?)\b", lambda m: "brown onion" + (m.group(1) or "")),
    (r"\bbell\s+pepper(s?)\b", lambda m: "capsicum" + (m.group(1) or "")),
    (r"\benglish\s+cucumber(s?)\b", lambda m: "continental cucumber" + (m.group(1) or "")),
    (r"\bromaine\b", "cos"),
    (r"\bnapa\s+cabbage\b", "wombok cabbage"),
    (r"\bbutternut\s+squash\b", "butternut pumpkin"),
    (r"\bcrushed\s+red\s+pepper\s+flakes?\b", "chilli flakes"),
    (r"\bcrushed\s+red\s+pepper\b", "chilli flakes"),
    (r"\bred\s+pepper\s+flakes?\b", "chilli flakes"),
    (r"\bchilies\b", "chillies"),
    (r"\bchili\b", "chilli"),
    # Meat and fish
    (r"\bground\s+(beef|pork|chicken|turkey|lamb|meat|sausage)\b",
     lambda m: f"{m.group(1)} mince"),
    (r"\bpork\s+tenderloin\b", "pork fillet"),
    (r"\bshrimps?\b", lambda m: "prawn" + ("s" if m.group(0).lower().endswith("s") else "")),
    # Baking and dairy
    (r"\ball[ -]purpose\s+flour\b", "plain flour"),
    (r"\bcake\s+flour\b", "plain flour"),
    (r"\bbaking\s+soda\b", "bicarbonate of soda"),
    (r"\bcornstarch\b", "cornflour"),
    (r"\bpowdered\s+sugar\b", "icing sugar"),
    (r"\bconfectioners?['’]?\s+sugar\b", "icing sugar"),
    (r"\bconfectioner['’]s\s+sugar\b", "icing sugar"),
    (r"\bsuperfine\s+sugar\b", "caster sugar"),
    (r"\bgranulated\s+sugar\b", "white sugar"),
    (r"\bheavy\s+whipping\s+cream\b", "thickened cream"),
    (r"\bheavy\s+cream\b", "thickened cream"),
    (r"\bwhipping\s+cream\b", "thickened cream"),
    (r"\bwhole\s+milk\b", "full-cream milk"),
    (r"\byogurt\b", "yoghurt"),
    (r"\brapid[\s-]*rise(?:\s*/\s*instant)?\s+yeast\b", "instant yeast"),
    (r"\bsemi[-\s]?sweet\b", "dark"),
    (r"\bbittersweet\b", "dark"),
    (r"\bmonterey\s+jack\s+cheese\b", "tasty cheese"),
    (r"\bmonterey\s+jack\b", "tasty"),
    (r"\bcolby\s+cheese\b", "tasty cheese"),
    (r"\bcolby\b", "tasty"),
    (r"\byukon\s+gold\b", "brushed"),
    (r"\brusset\b", "brushed"),
    # Pantry and spelling
    (r"\btomato\s+puree\b", "tomato passata"),
    (r"\bbroth\b", "stock"),
    (r"\bbouillon\s+cube\b", "stock cube"),
    (r"\bbouillon\b", "stock"),
    (r"\bflavor(ed|ing|ful|s)?\b", lambda m: "flavour" + (m.group(1) or "")),
]


def _replace_words(text: str) -> str:
    for pattern, replacement in _WORD_REPLACEMENTS:
        regex = re.compile(pattern, re.I)

        def repl(match, r=replacement):
            out = r(match) if callable(r) else r
            return _case_like(match.group(0), out)

        text = regex.sub(repl, text)
    # Remove doubled alternatives such as "coriander/cilantro" after mapping.
    prev = None
    while prev != text:
        prev = text
        text = re.sub(r"\b([A-Za-z]+)\s*/\s*\1\b", r"\1", text, flags=re.I)
    # "beef mince (ground beef)" can become "beef mince (beef mince)".
    text = re.sub(
        r"(?i)(\b(?P<meat>beef|pork|chicken|turkey|lamb|meat|sausage)\s+mince\b.*?)"
        r"\(\s*(?P=meat)\s+mince\s*\)\s*",
        r"\1",
        text,
    )
    return text


# ---------------------------------------------------------------------------
# Temperatures
# ---------------------------------------------------------------------------

_F_TEMP_PAT = (
    r"(?P<fnum>-?\d+(?:\.\d+)?)\s*"
    r"(?:(?:°|º|˚)\s*|(?:degrees?|deg\.?)\s*)?(?:Fahrenheit|F)\b"
)
_C_TEMP_PAT = (
    r"(?P<cnum>-?\d+(?:\.\d+)?)\s*"
    r"(?:(?:°|º|˚)\s*|(?:degrees?|deg\.?)\s*)?(?:Celsius|C)\b"
)

_F_RANGE_RE = re.compile(
    rf"(?<![\w.])(?P<a>-?\d+(?:\.\d+)?)\s*(?:-|–|—|to)\s*"
    rf"(?P<b>-?\d+(?:\.\d+)?)\s*"
    rf"(?:(?:°|º|˚)\s*|(?:degrees?|deg\.?)\s*)?(?:Fahrenheit|F)\b",
    re.I,
)
_F_THEN_C_PAREN_RE = re.compile(
    rf"{_F_TEMP_PAT}\s*\(\s*{_C_TEMP_PAT}(?P<fan>\s*fan[^)]*)?\s*\)", re.I,
)
_C_THEN_F_PAREN_RE = re.compile(
    rf"{_C_TEMP_PAT}(?P<fan>\s*fan)?\s*\(\s*{_F_TEMP_PAT}\s*\)", re.I,
)
_F_THEN_C_SEP_RE = re.compile(
    rf"{_F_TEMP_PAT}\s*(?:/|,|or|–|-)\s*{_C_TEMP_PAT}", re.I,
)
_C_THEN_F_SEP_RE = re.compile(
    rf"{_C_TEMP_PAT}\s*(?:/|,|or|–|-)\s*{_F_TEMP_PAT}", re.I,
)
_F_TEMP_RE = re.compile(rf"(?<![\w.]){_F_TEMP_PAT}", re.I)


def _f_to_c(fahrenheit: float) -> str:
    celsius = (fahrenheit - 32) * 5 / 9
    return f"{_fmt(_round_step(celsius, 5))}°C"


def _c_rounded(celsius: float) -> str:
    return f"{_fmt(_round_step(celsius, 5))}°C"


def _normalize_temperatures(text: str) -> str:
    def range_repl(match):
        a = _f_to_c(float(match.group("a")))
        b = _f_to_c(float(match.group("b")))
        return f"{a}–{b}"

    text = _F_RANGE_RE.sub(range_repl, text)
    # Pair patterns keep the existing Celsius value when one is supplied.
    text = _F_THEN_C_PAREN_RE.sub(
        lambda m: _c_rounded(float(m.group("cnum"))) + (m.group("fan") or ""), text,
    )
    text = _C_THEN_F_PAREN_RE.sub(
        lambda m: _c_rounded(float(m.group("cnum"))) + (m.group("fan") or ""), text,
    )
    text = _F_THEN_C_SEP_RE.sub(lambda m: _c_rounded(float(m.group("cnum"))), text)
    text = _C_THEN_F_SEP_RE.sub(lambda m: _c_rounded(float(m.group("cnum"))), text)
    text = _F_TEMP_RE.sub(lambda m: _f_to_c(float(m.group("fnum"))), text)
    # Collapse simple duplicate Celsius values.
    text = re.sub(
        r"(?<![\w.])(-?\d+(?:\.\d+)?)\s*°C\s*\(\s*\1\s*°C\s*\)",
        r"\1°C", text,
    )
    return text


# ---------------------------------------------------------------------------
# Cups / spoons vs mL, and metric / imperial weights
# ---------------------------------------------------------------------------

_SPOON_UNIT = r"(?:cups?|tablespoons?|tbsp|teaspoons?|tsp)"
_SPOON_QTY = rf"(?P<snum>{_NUMBER})\s*(?P<sunit>{_SPOON_UNIT})(?!\w)"
_METRIC_VOL_QTY = (
    rf"(?P<vnum>{_NUMBER})\s*"
    rf"(?P<vunit>millilit(?:re|er)s?|mL|ml|lit(?:re|er)s?|L)(?!\w)"
)
_METRIC_MASS_QTY = (
    rf"(?P<mnum>{_NUMBER})\s*"
    rf"(?P<munit>kilograms?|kg|grams?|g|millilit(?:re|er)s?|mL|ml|lit(?:re|er)s?|L)(?!\w)"
)
_IMP_MASS_QTY = (
    rf"{_NUMBER}\s*(?:-\s*)?"
    rf"(?:fl\.?\s*oz\.?|fluid\s+ounces?|lbs?\.?|pounds?|ounces?|oz\.?)(?!\w)"
)
_INCH_QTY = rf"(?P<inum>{_NUMBER})\s*(?:-\s*)?(?:inch(?:es)?(?!\w)|[\"”″])"
_CM_QTY = rf"(?P<cnum>{_NUMBER})\s*(?P<cunit>cm|centimet(?:re|er)s?|mm)(?!\w)"

_SPOON_METRIC_PATTERNS = [
    re.compile(rf"(?<![\w.]){_METRIC_VOL_QTY}\s*\(\s*{_SPOON_QTY}\s*\)", re.I),
    re.compile(rf"(?<![\w.]){_SPOON_QTY}\s*\(\s*{_METRIC_VOL_QTY}\s*\)", re.I),
    re.compile(rf"(?<![\w.]){_METRIC_VOL_QTY}\s*(?:/|,|or)\s*{_SPOON_QTY}", re.I),
    re.compile(rf"(?<![\w.]){_SPOON_QTY}\s*(?:/|,|or)\s*{_METRIC_VOL_QTY}", re.I),
]

_METRIC_IMP_PATTERNS = [
    re.compile(rf"(?<![\w.]){_METRIC_MASS_QTY}\s*(?:/|,|or)\s*{_IMP_MASS_QTY}", re.I),
    re.compile(rf"(?<![\w.]){_METRIC_MASS_QTY}\s*\(\s*{_IMP_MASS_QTY}\s*\)", re.I),
    re.compile(rf"(?<![\w.]){_IMP_MASS_QTY}\s*(?:/|,|or)\s*{_METRIC_MASS_QTY}", re.I),
    re.compile(rf"(?<![\w.]){_IMP_MASS_QTY}\s*\(\s*{_METRIC_MASS_QTY}\s*\)", re.I),
]

_FLUID_OZ_RE = re.compile(
    rf"(?<![\w.])(?P<num>{_NUMBER})\s*(?:-\s*)?"
    rf"(?:fl\.?\s*oz\.?|fluid\s+ounces?)(?!\w)",
    re.I,
)
_WEIGHT_RANGE_RE = re.compile(
    rf"(?<![\w.])(?P<a>{_NUMBER})\s*(?:-|–|—|to)\s*(?P<b>{_NUMBER})\s*"
    rf"(?P<unit>lbs?\.?|pounds?|ounces?|oz\.?)(?!\w)",
    re.I,
)
_WEIGHT_RE = re.compile(
    rf"(?<![\w.])(?P<num>{_NUMBER})\s*(?:-\s*)?"
    rf"(?P<unit>lbs?\.?|pounds?|ounces?|oz\.?)(?!\w)",
    re.I,
)


def _round_existing_metric(amount: float) -> float:
    """Keep a supplied multiple of 5; otherwise round to a round 10."""
    if amount >= 20 and abs(amount / 5 - round(amount / 5)) > 1e-6:
        return _round_step(amount, 10)
    return _round_step(amount, 5)


def _format_metric_value(num: str, unit: str) -> str:
    amount = _fraction(num)
    if amount is None:
        return f"{num} {unit}"
    u = unit.lower()
    if u.startswith("kilogram") or u == "kg":
        return f"{_fmt(amount)} kg"
    if u.startswith("gram") or u == "g":
        return f"{_fmt(_round_existing_metric(amount))} g"
    if u.startswith("millilit") or u in ("ml",):
        return f"{_fmt(_round_existing_metric(amount))} mL"
    if u.startswith("lit") or u == "l":
        return f"{_fmt(amount)} L"
    return f"{_fmt(amount)} {unit}"


def _round_metric_conversion(value: float) -> float:
    """Round a converted amount to a practical 5 or 10."""
    if value < 300:
        return _round_step(value, 5)
    nearest_five = _round_step(value, 5)
    step = 5 if int(nearest_five) % 25 == 0 else 10
    return _round_step(value, step)


def _weight_value(amount: float, unit: str) -> str:
    is_pound = unit.lower().startswith(("lb", "pound"))
    grams = amount * (453.592 if is_pound else 28.3495)
    return _fmt(_round_metric_conversion(grams))


def _format_weight(amount: float, unit: str) -> str:
    return f"{_weight_value(amount, unit)} g"


def _format_fluid_oz(amount: float) -> str:
    millilitres = amount * 29.5735
    return f"{_fmt(_round_metric_conversion(millilitres))} mL"


def _normalize_spoon_metric_pairs(text: str) -> str:
    for pattern in _SPOON_METRIC_PATTERNS:
        text = pattern.sub(
            lambda m: f"{m.group('snum')} {m.group('sunit')}", text,
        )
    return text


def _normalize_metric_imperial_pairs(text: str) -> str:
    for pattern in _METRIC_IMP_PATTERNS:
        text = pattern.sub(
            lambda m: _format_metric_value(m.group("mnum"), m.group("munit")), text,
        )
    return text


def _convert_weights(text: str) -> str:
    text = _FLUID_OZ_RE.sub(
        lambda m: _format_fluid_oz(_fraction(m.group("num"))), text,
    )

    def range_repl(match):
        unit = match.group("unit")
        a = _fraction(match.group("a"))
        b = _fraction(match.group("b"))
        if a is None or b is None:
            return match.group(0)
        return f"{_weight_value(a, unit)}–{_format_weight(b, unit)}"

    text = _WEIGHT_RANGE_RE.sub(range_repl, text)

    def weight_repl(match):
        amount = _fraction(match.group("num"))
        if amount is None:
            return match.group(0)
        return _format_weight(amount, match.group("unit"))

    return _WEIGHT_RE.sub(weight_repl, text)


# ---------------------------------------------------------------------------
# Inches and cm
# ---------------------------------------------------------------------------

_CM_INCH_PATTERNS = [
    re.compile(rf"(?<![\w.]){_CM_QTY}\s*(?:/|,|or)\s*{_INCH_QTY}", re.I),
    re.compile(rf"(?<![\w.]){_CM_QTY}\s*\(\s*{_INCH_QTY}\s*\)", re.I),
    re.compile(rf"(?<![\w.]){_INCH_QTY}\s*(?:/|,|or)\s*{_CM_QTY}", re.I),
    re.compile(rf"(?<![\w.]){_INCH_QTY}\s*\(\s*{_CM_QTY}\s*\)", re.I),
]

_DIM_INCH_BOTH_RE = re.compile(
    rf"(?<![\w.])(?P<a>{_NUMBER})\s*(?:-\s*)?(?:inch(?:es)?(?!\w)|[\"”″])"
    rf"\s*[x×]\s*(?P<b>{_NUMBER})\s*(?:-\s*)?(?:inch(?:es)?(?!\w)|[\"”″])",
    re.I,
)
_DIM_INCH_END_RE = re.compile(
    rf"(?<![\w.])(?P<a>{_NUMBER})\s*[x×]\s*(?P<b>{_NUMBER})\s*(?:-\s*)?"
    rf"(?:inch(?:es)?(?!\w)|[\"”″])",
    re.I,
)
_INCH_RE = re.compile(rf"(?<![\w.]){_INCH_QTY}", re.I)


def _format_cm(num: str, unit: str) -> str:
    amount = _fraction(num)
    if amount is None:
        return f"{num} {unit}"
    unit_norm = "mm" if unit.lower() == "mm" else "cm"
    return f"{_fmt(amount)} {unit_norm}"


def _inches_to_metric_parts(inches: float) -> tuple[str, str]:
    if inches < 0.5:
        mm = inches * 25.4
        step = 5 if mm >= 5 else 1
        return _fmt(_round_step(mm, step)), "mm"
    cm = inches * 2.54
    if inches < 1:
        step = 1
    elif inches < 4:
        step = 0.5
    else:
        step = 1
    return _fmt(_round_step(cm, step)), "cm"


def _format_inches_to_metric(inches: float) -> str:
    value, unit = _inches_to_metric_parts(inches)
    return f"{value} {unit}"


def _convert_inches(text: str) -> str:
    for pattern in _CM_INCH_PATTERNS:
        text = pattern.sub(
            lambda m: _format_cm(m.group("cnum"), m.group("cunit")), text,
        )

    def dim_repl(match):
        a = _fraction(match.group("a"))
        b = _fraction(match.group("b"))
        if a is None or b is None:
            return match.group(0)
        a_val, a_unit = _inches_to_metric_parts(a)
        b_val, b_unit = _inches_to_metric_parts(b)
        if a_unit == b_unit:
            return f"{a_val} × {b_val} {a_unit}"
        return f"{a_val} {a_unit} × {b_val} {b_unit}"

    text = _DIM_INCH_BOTH_RE.sub(dim_repl, text)
    text = _DIM_INCH_END_RE.sub(dim_repl, text)

    def inch_repl(match):
        inches = _fraction(match.group("inum"))
        if inches is None:
            return match.group(0)
        return _format_inches_to_metric(inches)

    return _INCH_RE.sub(inch_repl, text)


# ---------------------------------------------------------------------------
# Unit abbreviations and spacing
# ---------------------------------------------------------------------------

def _abbreviate_units(text: str) -> str:
    replacements = [
        (r"\bkilograms?\b", "kg"), (r"\bgrams?\b", "g"),
        (r"\bmillilit(?:re|er)s?\b", "mL"), (r"\blit(?:re|er)s?\b", "L"),
        (r"\btablespoons?\b", "tbsp"), (r"\bteaspoons?\b", "tsp"),
    ]
    for pattern, replacement in replacements:
        text = re.sub(pattern, replacement, text, flags=re.I)
    return text


def _normalize_unit_spacing(text: str) -> str:
    units = {
        "kg": "kg", "g": "g", "ml": "mL", "l": "L", "cm": "cm", "mm": "mm",
    }

    def repl(match):
        unit = match.group(1).lower()
        return " " + units[unit]

    return re.sub(r"(?<=\d)\s*(kg|g|ml|l|cm|mm)\b", repl, text, flags=re.I)


def _normalize_volume_words(text: str) -> str:
    def volume(match):
        amount = _fraction(match.group(1))
        unit = match.group(2).lower()
        if amount is None:
            return match.group(0)
        if unit.startswith(("tbsp", "tablespoon", "tsp", "teaspoon")):
            return match.group(0)
        return f"{match.group(1).strip()} cup" + ("s" if amount > 1 else "")

    return re.sub(
        rf"(?<![\w.])(?P<num>{_NUMBER})\s*(?P<unit>cups?|tablespoons?|tbsp|teaspoons?|tsp)\b",
        lambda m: volume(m),
        text,
        flags=re.I,
    )


def normalize_text(text: str) -> str:
    """Convert imported text to the family's Australian conventions."""
    if not isinstance(text, str):
        return text
    text = _replace_salt(text)
    text = _replace_words(text)
    text = _normalize_temperatures(text)
    text = _normalize_spoon_metric_pairs(text)
    text = _normalize_volume_words(text)
    text = _normalize_metric_imperial_pairs(text)
    text = _convert_weights(text)
    text = _convert_inches(text)
    text = _abbreviate_units(text)
    text = _normalize_unit_spacing(text)
    text = re.sub(r"[ \t]{2,}", " ", text).strip()
    return text


def normalize_items(items):
    return [normalize_text(item) for item in (items or [])]
