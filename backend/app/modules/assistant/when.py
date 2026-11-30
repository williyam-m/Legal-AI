"""Understanding dates, times and short replies in English and common Indian-language phrasing.

Small local models are unreliable with calendars, so time expressions are resolved here
deterministically (Indian Standard Time, day-first dates). The model may first normalise a
message into an English phrase such as "tomorrow 4 pm"; that phrase is parsed by these rules too.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from app.core.timeutil import IST, now_ist

MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4, "april": 4, "may": 5,
    "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
WEEKDAYS: dict[str, int] = {}
for idx, names in enumerate([
    ("monday", "mon", "somvar", "somwar", "सोमवार", "thingal", "thingalkizhamai", "திங்கள்", "திங்கட்கிழமை"),
    ("tuesday", "tue", "tues", "mangalvar", "mangalwar", "मंगलवार", "sevvai", "செவ்வாய்"),
    ("wednesday", "wed", "budhvar", "budhwar", "बुधवार", "budhan", "புதன்"),
    ("thursday", "thu", "thur", "thurs", "guruvar", "guruwar", "गुरुवार", "viyazhan", "vyazhan", "வியாழன்"),
    ("friday", "fri", "shukravar", "shukrawar", "शुक्रवार", "velli", "வெள்ளி"),
    ("saturday", "sat", "shanivar", "shaniwar", "शनिवार", "sani", "சனி"),
    ("sunday", "sun", "ravivar", "raviwar", "रविवार", "gnayiru", "nyayiru", "ஞாயிறு"),
]):
    for n in names:
        WEEKDAYS[n] = idx

TODAY_WORDS = ("today", "tonight", "inniki", "innaiku", "innikku", "indru", "இன்று", "இன்னைக்கு", "aaj", "आज", "ఈరోజు", "ഇന്ന്", "ಇಂದು")
TOMORROW_WORDS = ("tomorrow", "tmrw", "tmr", "tommorow", "tomorow", "naalai", "nalai", "naalaikku", "nalaiku", "naalaiku",
                  "நாளை", "நாளைக்கு", "kal", "कल", "repu", "రేపు", "naale", "ನಾಳೆ", "നാളെ")
DAY_AFTER_WORDS = ("day after tomorrow", "parso", "parson", "परसों", "naalai marunaal", "nalai marunal", "நாளை மறுநாள்")
NEXT_WEEK_WORDS = ("next week", "agle hafte", "अगले हफ्ते", "adutha vaaram", "அடுத்த வாரம்")

PARTS: dict[str, tuple[str, ...]] = {
    "morning": ("morning", "kaalai", "kalai", "காலை", "subah", "सुबह", "udayam", "ഉദയം", "ಬೆಳಿಗ್ಗೆ"),
    "afternoon": ("afternoon", "noon", "lunch", "madhiyam", "mathiyam", "மதியம்", "dopahar", "दोपहर"),
    "evening": ("evening", "maalai", "malai", "saayangaalam", "sayangalam", "சாயங்காலம்", "மாலை", "shaam", "sham", "शाम", "tonight"),
}

_TIME_RE = re.compile(
    r"(?<![\d/.:-])(\d{1,2})(?:\s*[:.]\s*(\d{2}))?\s*(a\.?m\.?|p\.?m\.?|o'?clock|baje|बजे|mani|manikku|மணி|மணிக்கு|hrs|hours)?(?![\d/])",
    re.I,
)
_DATE_NUM_RE = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2,4}))?\b")
_DATE_ISO_RE = re.compile(r"\b(20\d{2})-(\d{2})-(\d{2})\b")
_DATE_TXT_RE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s*(?:of\s+)?([a-z]{3,9})\b|\b([a-z]{3,9})\s+(\d{1,2})(?:st|nd|rd|th)?\b", re.I)


@dataclass(slots=True)
class When:
    day: date | None = None
    at: time | None = None
    part: str | None = None
    after: date | None = None  # e.g. "next week" -> search from this day

    @property
    def empty(self) -> bool:
        return self.day is None and self.at is None and self.part is None and self.after is None

    def exact(self) -> datetime | None:
        if self.day is not None and self.at is not None:
            return datetime.combine(self.day, self.at, IST)
        return None


def _has(text: str, words: tuple[str, ...]) -> bool:
    for w in words:
        if re.search(r"[a-z]", w):
            if re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", text):
                return True
        elif w in text:
            return True
    return False


def _find_part(text: str) -> str | None:
    for part, words in PARTS.items():
        if _has(text, words):
            return part
    return None


def _find_day(text: str, today: date) -> tuple[date | None, date | None]:
    if _has(text, DAY_AFTER_WORDS):
        return today + timedelta(days=2), None
    if _has(text, TOMORROW_WORDS):
        return today + timedelta(days=1), None
    if _has(text, TODAY_WORDS):
        return today, None
    m = _DATE_ISO_RE.search(text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))), None
        except ValueError:
            pass
    for m in _DATE_TXT_RE.finditer(text):
        day_s, mon_s = (m.group(1), m.group(2)) if m.group(1) else (m.group(4), m.group(3))
        month = MONTHS.get((mon_s or "").lower())
        if not month:
            continue
        try:
            d = date(today.year, month, int(day_s))
        except ValueError:
            continue
        if d < today:
            d = date(today.year + 1, month, int(day_s))
        return d, None
    m = _DATE_NUM_RE.search(text)
    if m and (m.group(3) or "/" in m.group(0) or "-" in m.group(0)):
        day_n, month_n = int(m.group(1)), int(m.group(2))
        year = int(m.group(3)) if m.group(3) else today.year
        if year < 100:
            year += 2000
        try:
            d = date(year, month_n, day_n)  # day-first, as written in India
            if not m.group(3) and d < today:
                d = date(year + 1, month_n, day_n)
            return d, None
        except ValueError:
            pass
    for name, idx in WEEKDAYS.items():
        if _has(text, (name,)):
            delta = (idx - today.weekday()) % 7
            if delta == 0:
                delta = 7
            if _has(text, ("next",)) and delta < 2 and not _has(text, ("this",)):
                delta += 0  # "next monday" said on a Sunday still means tomorrow
            return today + timedelta(days=delta), None
    if _has(text, NEXT_WEEK_WORDS):
        return None, today + timedelta(days=(7 - today.weekday()))
    return None, None


def _find_time(text: str, part: str | None) -> time | None:
    if re.search(r"\bnoon\b|\bmidday\b", text):
        return time(12, 0)
    cleaned = _DATE_NUM_RE.sub(" ", _DATE_ISO_RE.sub(" ", text))
    for m in _TIME_RE.finditer(cleaned):
        hour, minute = int(m.group(1)), int(m.group(2) or 0)
        suffix = (m.group(3) or "").lower().replace(".", "")
        if minute > 59 or hour > 23:
            continue
        has_marker = bool(suffix) or m.group(2) is not None
        context = cleaned[max(0, m.start() - 6): m.start()]
        if not has_marker and not re.search(r"\b(at|by|around|@)\s*$", context):
            continue  # a bare number ("2") is more likely an option choice than a time
        if suffix.startswith("p") and hour < 12:
            hour += 12
        elif suffix.startswith("a") and hour == 12:
            hour = 0
        elif not suffix.startswith(("a", "p")) and hour < 12:
            if part in ("afternoon", "evening") or (part is None and 1 <= hour <= 7):
                hour += 12
        if hour > 23:
            continue
        return time(hour, minute)
    return None


def parse_when(text: str | None, now: datetime | None = None) -> When:
    text = (text or "").lower().strip()
    if not text:
        return When()
    now = now or now_ist()
    today = now.date()
    part = _find_part(text)
    day, after = _find_day(text, today)
    at = _find_time(text, part)
    if at is not None and day is None and after is None:
        # "at 4 pm" with no day: today if still ahead, otherwise tomorrow.
        candidate = datetime.combine(today, at, IST)
        day = today if candidate > now + timedelta(minutes=30) else today + timedelta(days=1)
    if part == "afternoon" and at is not None and re.search(r"\bnoon\b", text) and at == time(12, 0):
        part = None
    return When(day=day, at=at, part=part, after=after)


# ---------------------------------------------------------------- short replies
_ORDINALS = {
    1: ("1", "one", "first", "1st", "onnu", "ondru", "ஒன்று", "ek", "pehla", "pahla", "एक", "पहला", "option 1"),
    2: ("2", "two", "second", "2nd", "rendu", "irandu", "இரண்டு", "do", "doosra", "dusra", "दो", "दूसरा", "option 2"),
    3: ("3", "three", "third", "3rd", "moonu", "moondru", "மூன்று", "teen", "teesra", "tisra", "तीन", "तीसरा", "option 3"),
}
YES_WORDS = ("yes", "yeah", "yep", "ya", "yea", "ok", "okay", "k", "sure", "confirm", "confirmed", "fine", "good",
             "perfect", "great", "done", "go ahead", "please do", "book it", "haan", "han", "haa", "ha", "ji", "theek",
             "thik", "sari", "seri", "aama", "aamaa", "ஆமா", "ஆம்", "சரி", "हाँ", "हां", "ठीक", "అవును", "ಹೌದು", "അതെ")
NO_WORDS = ("no", "nope", "nah", "not", "dont", "don't", "cancel that", "nahi", "nahin", "illa", "illai", "venaam",
            "vendam", "வேண்டாம்", "இல்லை", "नहीं", "मत")
BYE_WORDS = ("bye", "goodbye", "good bye", "that's all", "thats all", "nothing else", "no thanks", "thank you bye",
             "ok bye", "end call", "hang up", "poitu varen", "போயிட்டு", "alvida", "chalo bye")
THANKS_WORDS = ("thank", "thanks", "thx", "nandri", "நன்றி", "dhanyavad", "dhanyawad", "धन्यवाद", "shukriya", "शुक्रिया")


def choice_index(text: str, count: int) -> int | None:
    """Which offered option the person picked (0-based), if any."""
    t = (text or "").lower().strip(" .!?")
    if not t or count <= 0:
        return None
    if re.fullmatch(r"(?:option\s*)?([1-9])", t):
        n = int(re.fullmatch(r"(?:option\s*)?([1-9])", t).group(1))
        return n - 1 if n <= count else None
    if _has(t, ("last", "kadaisi", "aakhri")):
        return count - 1
    for n, words in _ORDINALS.items():
        if n > count:
            continue
        for w in words:
            if w.isdigit():
                if re.search(rf"(?<![\d:.]){w}(?![\d:.])", t) and not re.search(rf"{w}\s*(am|pm|baje|mani|o'?clock)", t):
                    if len(t) <= 24:
                        return n - 1
            elif _has(t, (w,)):
                return n - 1
    return None


def is_yes(text: str) -> bool:
    t = (text or "").lower().strip(" .!?")
    return bool(t) and len(t) <= 40 and _has(t, YES_WORDS) and not _has(t, NO_WORDS)


def is_no(text: str) -> bool:
    t = (text or "").lower().strip(" .!?")
    return bool(t) and len(t) <= 40 and _has(t, NO_WORDS)


def is_goodbye(text: str) -> bool:
    t = (text or "").lower().strip(" .!?")
    return bool(t) and _has(t, BYE_WORDS)


def is_thanks(text: str) -> bool:
    t = (text or "").lower()
    return _has(t, THANKS_WORDS)


def meeting_mode(text: str) -> str | None:
    t = (text or "").lower()
    if _has(t, ("video", "zoom", "google meet", "gmeet", "video call", "online meeting")):
        return "video"
    if _has(t, ("in person", "in-person", "office", "visit", "come over", "meet you there", "face to face", "nerla",
                "nerila", "நேரில்", "aamne saamne", "milne aana")):
        return "in_person"
    if _has(t, ("phone", "call", "ring", "phone call", "audio")):
        return "call"
    return None
