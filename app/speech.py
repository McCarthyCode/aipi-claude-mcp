"""Turns a tool reply into text that text-to-speech reads the way a person would say it.

The AiPi's own model rephrases each reply and its TTS engine speaks the result. Symbols,
markdown, URLs, abbreviations and run-together words are what the engine spells out or
mangles, so `speakable` rewrites them as words. It is deliberately conservative: when a
pattern could mean two things (a fraction or a date, a phone number or a range) it is
left alone, because a reply that sounds a little stiff is better than one that's wrong.

Times are written "3:05 p m": see docs/runbooks/004.md for why.
"""

from __future__ import annotations

import html
import re
import unicodedata
from datetime import date

__all__ = ["speakable", "spoken_clock", "spoken_number"]

US_STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "D C", "FL": "Florida",
    "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana",
    "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine",
    "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
    "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia",
    "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}  # fmt: skip

# "Hello, OK" and "Oh, HI" are not places: a state code after one of these stays as it is.
# Also letters after a person's name; expanded only before a ZIP code.
CREDENTIALS = {"MD", "PA"}
NOT_PLACES = {"hello", "hi", "hey", "oh", "ok", "okay", "yes", "no", "well", "sure", "fine", "so", "and", "or", "but"}

# Unit abbreviations after a number: (singular, plural).
UNITS = {
    "mph": ("mile per hour", "miles per hour"),
    "km/h": ("kilometer per hour", "kilometers per hour"),
    "kmh": ("kilometer per hour", "kilometers per hour"),
    "kph": ("kilometer per hour", "kilometers per hour"),
    "m/s": ("meter per second", "meters per second"),
    "mpg": ("mile per gallon", "miles per gallon"),
    "km": ("kilometer", "kilometers"),
    "cm": ("centimeter", "centimeters"),
    "mm": ("millimeter", "millimeters"),
    "mi": ("mile", "miles"),
    "ft": ("foot", "feet"),
    "sq ft": ("square foot", "square feet"),
    "kg": ("kilogram", "kilograms"),
    "mg": ("milligram", "milligrams"),
    "lb": ("pound", "pounds"),
    "lbs": ("pound", "pounds"),
    "oz": ("ounce", "ounces"),
    "ml": ("milliliter", "milliliters"),
    "hr": ("hour", "hours"),
    "hrs": ("hour", "hours"),
    "min": ("minute", "minutes"),
    "mins": ("minute", "minutes"),
    "sec": ("second", "seconds"),
    "secs": ("second", "seconds"),
    "ms": ("millisecond", "milliseconds"),
    "yr": ("year", "years"),
    "yrs": ("year", "years"),
    "kb": ("kilobyte", "kilobytes"),
    "mb": ("megabyte", "megabytes"),
    "gb": ("gigabyte", "gigabytes"),
    "tb": ("terabyte", "terabytes"),
    "mhz": ("megahertz", "megahertz"),
    "ghz": ("gigahertz", "gigahertz"),
    "kw": ("kilowatt", "kilowatts"),
    "kwh": ("kilowatt hour", "kilowatt hours"),
    "hpa": ("hectopascal", "hectopascals"),
}

# The word after "/" that makes it "per" rather than "or", and how to say it.
PER = {
    "h": "hour", "hr": "hour", "hour": "hour", "day": "day", "d": "day", "wk": "week", "week": "week",
    "mo": "month", "month": "month", "yr": "year", "year": "year", "night": "night", "person": "person",
    "mile": "mile", "gallon": "gallon", "kg": "kilogram", "lb": "pound", "pound": "pound",
    "min": "minute", "minute": "minute", "sec": "second", "second": "second", "serving": "serving",
    "share": "share", "ticket": "ticket", "liter": "liter", "litre": "litre", "oz": "ounce",
    "ounce": "ounce", "piece": "piece", "head": "head", "unit": "unit", "item": "item",
}  # fmt: skip

MONTHS = {
    "jan": "January", "feb": "February", "mar": "March", "apr": "April", "jun": "June",
    "jul": "July", "aug": "August", "sep": "September", "sept": "September", "oct": "October",
    "nov": "November", "dec": "December",
}  # fmt: skip

ABBREVIATIONS = [
    (r"\be\.\s?g\.(?=\W|$)", "for example"),
    (r"\bi\.\s?e\.(?=\W|$)", "that is"),
    (r"\ba\.k\.a\.?(?=\W|$)", "also known as"),
    (r"\betc\.(?=,|\s+[a-z])", "and so on"),
    (r"\betc\b", "and so on"),
    (r"\band/or\b", "and or"),
    (r"\bkm/h\b", "kilometers per hour"),
    (r"\b([CF])#(?!\w)", r"\1 sharp"),
    (r"\bvs\.?(?=\s)", "versus"),
    (r"\bapprox\.?(?=\s)", "about"),
    (r"\bN/A\b", "not available"),
    (r"\bw/o(?=\s)", "without"),
    (r"\bw/(?=\s)", "with"),
    (r"\b24/7\b", "24 7"),
    (r"\bMt\.?(?=\s[A-Z])", "Mount"),
]

SYMBOLS = {
    "&": " and ",
    "=": " equals ",
    "+": " plus ",
    "→": " to ",
    "≈": " about ",
    "≥": " at least ",
    "≤": " at most ",
    "≠": " is not ",
    "±": " plus or minus ",
    "÷": " divided by ",
    "§": " section ",
    "№": " number ",
    "@": " at ",
}

EMOJI = re.compile("[\U0001f000-\U0001faff\U00002600-\U000027bf\U0001f900-\U0001f9ff️‍⭐⭕]")
URL = re.compile(r"(?:https?://|www\.)[^\s<>()\[\]\"']+", re.IGNORECASE)
NUM = r"\d+(?:,\d{3})*(?:\.\d+)?"


def spoken_number(value: float) -> str:
    """A rounded number as said aloud: 'minus 5' rather than '-5', which TTS can drop."""
    n = round(value)
    return f"minus {-n}" if n < 0 else str(n)


def spoken_clock(hour: int, minute: int) -> str:
    """A 24-hour time as said aloud: '3:05 p m', '9 a m', 'noon', 'midnight'.

    'p m' with a space is read as the two letters by every engine; 'PM' can be read as
    a word, and the dot in 'p.m.' can end the sentence early.
    """
    if minute == 0 and hour in (0, 12):
        return "noon" if hour == 12 else "midnight"
    half = "a m" if hour < 12 else "p m"
    h = hour % 12 or 12
    return f"{h} {half}" if minute == 0 else f"{h}:{minute:02d} {half}"


# --- Markdown and layout ---------------------------------------------------------------

_BULLET = re.compile(r"^\s*(?:[-*+•·▪◦]|\d{1,2}[.)])\s+")
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+")
_TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)*\|?\s*$")
_HR = re.compile(r"^\s*(?:[-*_]\s*){3,}$")
_SOURCES = re.compile(r"^[#*_\s]*(?:sources?|references|citations)[*_\s]*(?::[*_\s]*(.*))?$", re.I)


def _end_sentence(line: str) -> str:
    line = line.rstrip()
    if line and line[-1] not in ".!?:;,":
        line += "."
    elif line.endswith((":", ";", ",")):
        line = line[:-1] + "."
    return line


def _layout(text: str) -> str:
    """Code fences, headings, lists, tables, quotes and rules become plain sentences.

    A list item, heading or table row ends its sentence. Other single line breaks are
    soft wraps inside a paragraph, so they become a space, not a full stop.
    """
    out: list[str] = []
    para: list[str] = []

    def flush() -> None:
        if para:
            out.append(_end_sentence(" ".join(para)))
            para.clear()

    for raw in text.replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if line.startswith("```") or line.startswith("~~~"):
            flush()
            continue
        if not line or _HR.match(line) or _TABLE_RULE.match(line):
            flush()
            continue
        sources = _SOURCES.match(line)
        if sources and (not sources.group(1) or re.search(r"https?://|www\.|\]\(", sources.group(1))):
            # A trailing list of sources: nothing after it is meant to be spoken.
            flush()
            break
        line = re.sub(r"^(?:>\s?)+", "", line)
        if _HEADING.match(line) or _BULLET.match(line) or line.startswith("|"):
            flush()
            line = _HEADING.sub("", line)
            line = _BULLET.sub("", line)
            if line.startswith("|"):
                cells = [c.strip() for c in line.strip("|").split("|")]
                line = ", ".join(c for c in cells if c)
            if line:
                out.append(_end_sentence(line))
            continue
        para.append(line)
    flush()
    return " ".join(out)


def _inline_markdown(text: str) -> str:
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)  # images
    text = re.sub(r"\[([^\]]+)\]\((?:[^()]|\([^)]*\))*\)", r"\1", text)  # links
    text = re.sub(r"\[([^\]]+)\]\[[^\]]*\]", r"\1", text)  # reference links
    text = re.sub(r"`+([^`]*)`+", r"\1", text)  # code
    text = re.sub(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1", r"\2", text)  # bold
    text = re.sub(r"(?<![\w*])\*(?=\S)([^*]+?)(?<=\S)\*(?![\w*])", r"\1", text)  # italic
    text = re.sub(r"(?<!\w)_(?=\S)([^_]+?)(?<=\S)_(?!\w)", r"\1", text)
    text = re.sub(r"~~(.+?)~~", r"\1", text)  # strikethrough
    text = re.sub(r"</?[a-zA-Z][^<>]*>", " ", text)  # HTML tags
    return text


def _urls(text: str) -> str:
    """A bare URL is said as its site ('irs.gov'), never spelled out character by character."""

    def site(m: re.Match[str]) -> str:
        url = m.group(0).rstrip(".,;:!?")
        tail = m.group(0)[len(url) :]
        host = re.sub(r"^(?:https?://)?(?:www\.)?", "", url, flags=re.I).split("/")[0].split("?")[0]
        return host.lower() + tail

    return URL.sub(site, text)


def _citations(text: str) -> str:
    text = re.sub(r"【[^】]*】", "", text)
    return re.sub(r"\[\^?\d+(?:\s*[,–-]\s*\d+)*\]", "", text)  # [1], [^2], [1, 3], [2-4]


def _brackets(text: str) -> str:
    text = re.sub(r"\[([^\[\]]*)\]", r"\1", text)
    text = re.sub(r"\{([^{}]*)\}", r"\1", text)
    # An aside in parentheses is said between commas.
    for _ in range(2):
        text = re.sub(r"\s*\(([^()]*)\)", r", \1,", text)
    return text.replace("(", " ").replace(")", " ")


# --- Numbers, units and symbols ---------------------------------------------------------


def _iso_date(m: re.Match[str]) -> str:
    try:
        d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return m.group(0)
    return f"{d:%A}, {d:%B} {d.day}, {d.year}"


def _unit(m: re.Match[str]) -> str:
    number, unit = m.group(1), m.group(2)
    singular, plural = UNITS[re.sub(r"\s+", " ", unit.lower())]
    return f"{number} {singular if number == '1' else plural}"


def _money(m: re.Match[str]) -> str:
    symbol, number, scale = m.group(1), m.group(2), (m.group(3) or "")
    names = {"$": ("dollar", "dollars"), "€": ("euro", "euros"), "£": ("pound", "pounds")}[symbol]
    scale_word = {"k": "thousand", "m": "million", "mm": "million", "b": "billion", "bn": "billion", "t": "trillion"}
    s = scale.strip().lower()
    s = scale_word.get(s, s)
    if s:
        return f"{number} {s} {names[1]}"
    whole, _, cents = number.partition(".")
    if len(cents) == 2 and cents != "00":
        unit = names[0] if whole == "1" else names[1]
        return f"{whole} {unit} {int(cents)}" if symbol != "$" else f"{whole} {unit} and {int(cents)} cents"
    unit = names[0] if whole == "1" and not cents else names[1]
    return f"{whole if cents == '00' else number} {unit}"


def _money_fix_zero(text: str) -> str:
    return re.sub(r"\b0 dollars and (\d+) cents", r"\1 cents", text)


_DAYS = {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}
_DATE_WORDS = _DAYS | {"may"} | {month.lower() for month in MONTHS.values()}
# Words that can start a sentence before a range. Any other capitalized word right
# before a dash pair is taken as a name with a model number (Boeing 737-800).
_RANGE_STARTERS = _DATE_WORDS | {
    "a", "an", "the", "about", "around", "roughly", "nearly", "almost", "approximately", "some", "only", "just",
    "up", "down", "over", "under", "at", "by", "to", "on", "in", "for", "from", "between", "and", "or", "but", "so",
    "then", "now", "today", "tonight", "tomorrow", "usually", "typically", "mostly", "expect", "highs", "lows",
    "temps", "temperatures", "pages", "ages", "hours", "open", "it", "it's", "that's", "we", "you", "i", "they",
}  # fmt: skip
_TIME_OR_NUM = r"\d+(?:[.:]\d+)?(?: [ap] m)?"
_DASH = re.compile(rf"(?<![\w.,:-])([-−]?{_TIME_OR_NUM})(\s*)([–-])(\s*)([-−]?{_TIME_OR_NUM})(?![\w-]|[.,]\d)")
_RESULT = re.compile(r"\s*(?:=|(?:is|equals|leaves|gives|makes)\s+[-−]?\d)", re.I)


def _value(token: str) -> float | None:
    if ":" in token or " " in token:
        return None  # a time
    return float(token.replace("−", "-"))


def _dashes(sentence: str) -> str:
    """A dash between two numbers: a range ('48 to 56'), a subtraction ('10 minus 3'),
    or left alone when it can't be told which (a score like 3-2, a phone number like
    555-1234, a model like Boeing 737-800)."""

    def one(m: re.Match[str]) -> str:
        left, gap1, dash, gap2, right = m.groups()
        spaced = bool(gap1 or gap2)
        before = sentence[: m.start()]
        if "=" in sentence or _RESULT.match(sentence, m.end()) or (spaced and left[0] in "-−" and right[0] not in "-−"):
            return f"{left} minus {right}"
        if dash == "–":
            return f"{left} to {right}"
        digits_left, digits_right = re.sub(r"\D", "", left), re.sub(r"\D", "", right)
        if not spaced and len(digits_right) == 4 and len(digits_left) in (3, 5) and ":" not in left:
            return m.group(0)  # 555-1234, ZIP+4
        prev = re.search(r"(\S+)\s+$", before)
        if prev and prev.group(1)[0].isupper():
            word = prev.group(1).rstrip(",").lower()
            first = before.strip() == prev.group(1)
            if word not in (_RANGE_STARTERS if first else _DATE_WORDS):
                return m.group(0)  # a name with a model number: Boeing 737-800
        lv, rv = _value(left), _value(right)
        if lv is None or rv is None or lv < rv:
            return f"{left} to {right}"
        return m.group(0)

    return _DASH.sub(one, sentence)


def _slash(m: re.Match[str]) -> str:
    left, right = m.group(1), m.group(2)
    per = PER.get(right.lower())
    if per:
        return f"{left} per {per}"
    if left.isupper() or right.isupper():
        return f"{left} {right}"  # TCP/IP, AC/DC, I/O
    return f"{left} or {right}"


def _state(m: re.Match[str]) -> str:
    place, code = m.group(1), m.group(2)
    last = place.split()[-1].lower()
    if last in NOT_PLACES or code not in US_STATES:
        return m.group(0)
    if code in CREDENTIALS and not re.match(r"\s*\d{5}", m.string[m.end() :]):
        return m.group(0)  # 'Jane Doe, MD' is a doctor; 'Baltimore, MD 21201' is a place
    return f"{place}, {US_STATES[code]}"


_TEMPERATURE = re.compile(
    r"\b(?:temp\w*|high|highs|low|lows|degrees?|feels?|warm\w*|cold\w*|hot|cool\w*|weather|forecast)\b", re.I
)


def _numbers(text: str) -> str:
    # Dates and times first, before their digits and dashes are read as ranges.
    text = re.sub(r"\b(\d{4})-(\d{2})-(\d{2})\b(?!-)", _iso_date, text)
    month_names = "|".join(sorted(MONTHS, key=len, reverse=True))
    text = re.sub(
        rf"\b({month_names})\.?(?=\s+\d)",
        lambda m: MONTHS[m.group(1).lower()],
        text,
        flags=re.I,
    )
    text = re.sub(r"\b(1[0-2]|0?[1-9])(?::([0-5]\d))?\s*([ap])\.?\s?m\b\.?", _clock, text, flags=re.I)

    # Money: $5, $1.50, $2.5 billion, $50k.
    text = re.sub(
        rf"([$€£])\s?({NUM})(\s?(?:thousand|million|billion|trillion)\b|(?:k|mm|m|bn|b|t)\b)?",
        _money,
        text,
        flags=re.I,
    )
    text = _money_fix_zero(text)

    # Temperatures: 72°F, 72 °F, 72F, -5°C, 30°.
    text = re.sub(rf"({NUM})\s?°\s?F\b", r"\1 degrees", text)
    text = re.sub(rf"({NUM})\s?°\s?C\b", r"\1 degrees Celsius", text)
    # A bare F only in a sentence about temperature: '50F' in a forecast, not 'Apt 5F'.
    text = " ".join(
        re.sub(rf"({NUM})\s?F(?![\w'])", r"\1 degrees", s) if _TEMPERATURE.search(s) else s
        for s in re.split(r"(?<=[.!?])\s+", text)
    )
    text = re.sub(rf"({NUM})\s?(?:°|degs?\b)", r"\1 degrees", text)
    text = text.replace("°", " degrees")

    # Percent: 45%, 10-20%.
    text = re.sub(r"\s?%", " percent", text)

    # Ranges and subtraction: 48-56, 48–56, 9-5, 3:00-5:00 p m, -5-10, 10 - 3 = 7.
    text = " ".join(_dashes(sentence) for sentence in re.split(r"(?<=[.!?])\s+", text))

    # Negative numbers: -5, −5 (Unicode minus).
    text = re.sub(rf"(?<![\w)\].,:/-])[-−]({NUM})", r"minus \1", text)

    # Units after a number: 15 mph, 5km, 1 lb.
    unit_names = "|".join(re.escape(u).replace(r"\ ", r"\s") for u in sorted(UNITS, key=len, reverse=True))
    text = re.sub(rf"({NUM})\s?({unit_names})(?![\w/])(?:\.(?=\s+(?-i:[a-z])))?", _unit, text, flags=re.I)

    # Multiplication and powers: 3x4, 2x faster, 2^10.
    # 4x4 and 1920x1080 are "by", unless the sentence is arithmetic: 3x4=12.
    text = " ".join(s if "=" in s else re.sub(r"(\d)x(?=\d)", r"\1 by ", s) for s in re.split(r"(?<=[.!?])\s+", text))
    text = re.sub(r"(\d)\s?[x×*]\s?(?=\d)", r"\1 times ", text)
    text = re.sub(r"(\d)'\s?(\d{1,2})(?:\"|''|″)", r"\1 feet \2", text)  # 5'10"
    text = re.sub(r"(\d)x\b", r"\1 times", text)
    text = re.sub(r"(\d)\s?\^\s?(\d+)", r"\1 to the power of \2", text)
    text = re.sub(r"(\d)½", r"\1 and a half", text)
    text = text.replace("½", " half ").replace("¼", " a quarter ").replace("¾", " three quarters ")

    # Comparisons and approximations before numbers: <5, > 10, ~20.
    text = re.sub(r"<\s?(?=\d)", "less than ", text)
    text = re.sub(r">\s?(?=\d)", "more than ", text)
    text = re.sub(r"~\s?(?=\d)", "about ", text)
    text = re.sub(r"#\s?(?=\d)", "number ", text)
    return text


def _clock(m: re.Match[str]) -> str:
    hour, minute = int(m.group(1)), int(m.group(2) or 0)
    hour = hour % 12 + (12 if m.group(3).lower() == "p" else 0)
    spoken = spoken_clock(hour, minute)
    # 'at 3 p.m. Then' keeps the full stop that the abbreviation's dot doubled as.
    after = m.string[m.end() :]
    if m.group(0).endswith(".") and (not after.strip() or re.match(r"\s+[A-Z]", after)):
        spoken += "."
    return spoken


def _words(text: str) -> str:
    for pattern, words in ABBREVIATIONS:
        text = re.sub(pattern, words, text, flags=re.I)
    # "Chicago, IL" -> "Chicago, Illinois".
    text = re.sub(
        r"\b((?:[A-Z][a-zA-Z.'-]*\s){0,2}[A-Z][a-zA-Z.'-]+),\s?([A-Z]{2})\b(?![.]?[A-Za-z])",
        _state,
        text,
    )
    # Word/word: "per" for rates ("$5/month"), "or" between alternatives ("yes/no").
    text = re.sub(r"(?<![/\w])([A-Za-z]+|\d+ \w+)/([A-Za-z]+)(?![/\w])", _slash, text)
    text = re.sub(r"(?<=[A-Za-z])\s+/\s+(?=[A-Za-z])", " or ", text)
    for symbol, words in SYMBOLS.items():
        text = text.replace(symbol, words)
    text = re.sub(r"(?<!\d)\s?/\s?(?!\d)", " ", text)
    text = re.sub(r"[*_|\\^~`#<>\"“”«»]", " ", text)
    text = text.replace("‘", "'").replace("’", "'")
    text = EMOJI.sub("", text)
    text = re.sub(r"[™®©¶†‡]", "", text)
    return text


_FOLD = {"ß": "ss", "æ": "ae", "Æ": "Ae", "ø": "o", "Ø": "O", "ł": "l", "Ł": "L", "đ": "d", "œ": "oe", "þ": "th"}


def _fold_accents(text: str) -> str:
    """'Zürich' -> 'Zurich': engines that don't know a letter tend to spell the word out."""
    out = []
    for ch in text:
        if ord(ch) < 128:
            out.append(ch)
        elif ch in _FOLD:
            out.append(_FOLD[ch])
        else:
            base = unicodedata.normalize("NFD", ch)
            stripped = "".join(c for c in base if not unicodedata.combining(c))
            out.append(stripped if stripped.isascii() and stripped else ch)
    return "".join(out)


# --- Spacing, punctuation and sentence length -------------------------------------------


def _tidy(text: str) -> str:
    text = re.sub(r"(?<=[A-Za-z])–(?=[A-Za-z])", " to ", text)  # Monday–Friday
    text = re.sub(r"[–—]", ", ", text)  # dashes left over (not ranges) are pauses
    text = re.sub(r"(?<!\d)\s+-\s+|\s+-\s+(?!\d)", ", ", text)  # a dash between words is a pause
    text = re.sub(r"\.{3,}|…", ", ", text)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([,.!?;:])", r"\1", text)
    text = re.sub(r"([!?])[!?]+", r"\1", text)
    text = re.sub(r",(?:\s*,)+", ",", text)
    text = re.sub(r",\s*([.!?;:])", r"\1", text)
    text = re.sub(r"([.!?;:])\s*,", r"\1", text)
    text = re.sub(r"\.{2,}", ".", text)
    # A space after punctuation that ends a sentence or clause, but not inside 3.5,
    # 1,000, 3:05, irs.gov or U.S.
    text = re.sub(r"([!?;])(?=[^\s.!?,;:)'])", r"\1 ", text)
    text = re.sub(r",(?=[A-Za-z])", ", ", text)
    text = re.sub(r":(?=[A-Za-z])", ": ", text)
    text = re.sub(r"(?<![\s.][A-Za-z])\.(?=[A-Z][a-z])", ". ", text)
    # A space between numbers and words: '5minutes', 'covid19'. Not ordinals (4th),
    # decades (1990s) or names like 3D, 4K, MP3, B12 and the 49ers.
    text = re.sub(r"(\d)(?!(?:st|nd|rd|th)s?\b)([A-Za-z]{4,})", r"\1 \2", text)
    text = re.sub(r"\b([A-Za-z]{3,})(\d)", r"\1 \2", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"^[,.;:!?\s]+", "", text)
    if text and text[-1] not in ".!?":
        text = text.rstrip(",;:") + "."
    return text


LONG_SENTENCE = 25  # words


def _shorten(text: str) -> str:
    """Semicolons end sentences, and a long sentence splits at ', but' or ', so'."""
    text = re.sub(r";\s*(\w)", lambda m: ". " + m.group(1).upper(), text)
    sentences = re.split(r"(?<=[.!?])\s+", text)
    out: list[str] = []
    for s in sentences:
        out.extend(_split_long(s))
    return " ".join(out)


def _split_long(sentence: str) -> list[str]:
    if len(sentence.split()) <= LONG_SENTENCE:
        return [sentence]
    best = None
    for m in re.finditer(r", (but|so) ", sentence):
        left, right = sentence[: m.start()], sentence[m.end() :]
        if len(left.split()) >= 8 and len(right.split()) >= 8:
            score = abs(len(left.split()) - len(right.split()))
            if best is None or score < best[0]:
                best = (score, m)
    if best is None:
        return [sentence]
    m = best[1]
    left = sentence[: m.start()] + "."
    right = m.group(1).capitalize() + " " + sentence[m.end() :]
    return _split_long(left) + _split_long(right)


def speakable(text: str) -> str:
    """Plain spoken sentences, with no markdown, URLs, symbols or run-together words."""
    if not text or not text.strip():
        return ""
    text = _layout(html.unescape(text))
    text = _citations(text)
    text = _inline_markdown(text)
    text = _urls(text)
    text = _brackets(text)
    text = _numbers(text)
    text = _words(text)
    text = _fold_accents(text)
    text = _tidy(text)
    return _shorten(text)
