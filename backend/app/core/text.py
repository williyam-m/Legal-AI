"""Small text helpers shared across modules."""
from __future__ import annotations

import re
import unicodedata

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def slugify(value: str, max_len: int = 60) -> str:
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    slug = _SLUG_RE.sub("-", value.lower()).strip("-")
    return slug[:max_len].strip("-") or "item"


def initials(name: str | None) -> str:
    parts = [p for p in re.split(r"\s+", (name or "").replace(".", " ")) if p]
    skip = {"adv", "advocate", "mr", "mrs", "ms", "dr"}
    parts = [p for p in parts if p.lower() not in skip] or parts
    if not parts:
        return "?"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def display_name(name: str | None, role: str | None) -> str:
    """Lawyers are addressed as 'Adv. <name>' across the product."""
    name = (name or "").strip()
    if role == "lawyer" and name and not re.match(r"^(adv\.?|advocate)\s", name, re.I):
        return f"Adv. {name}"
    return name


def first_name(name: str | None) -> str:
    parts = [p for p in (name or "").split() if p.lower().strip(".") not in {"adv", "advocate", "mr", "mrs", "ms", "dr"}]
    return parts[0] if parts else (name or "there")


def clip(text: str | None, limit: int) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)].rstrip() + "…"


def like_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


_AADHAAR_RE = re.compile(r"\b([2-9]\d{3})[\s-]?(\d{4})[\s-]?(\d{4})\b")


def mask_aadhaar(text: str) -> str:
    """Mask Aadhaar-like 12 digit numbers, keeping the last four digits."""
    return _AADHAAR_RE.sub(lambda m: f"XXXX XXXX {m.group(3)}", text or "")


# Unicode script ranges -> language code (used to pick reply language and voices)
_SCRIPTS: list[tuple[int, int, str]] = [
    (0x0B80, 0x0BFF, "ta"),
    (0x0900, 0x097F, "hi"),
    (0x0C00, 0x0C7F, "te"),
    (0x0C80, 0x0CFF, "kn"),
    (0x0D00, 0x0D7F, "ml"),
    (0x0980, 0x09FF, "bn"),
    (0x0A80, 0x0AFF, "gu"),
    (0x0A00, 0x0A7F, "pa"),
    (0x0B00, 0x0B7F, "or"),
    (0x0600, 0x06FF, "ur"),
]


def detect_script_language(text: str | None, default: str = "en") -> str:
    counts: dict[str, int] = {}
    for ch in text or "":
        cp = ord(ch)
        if cp < 0x0600:
            continue
        for lo, hi, lang in _SCRIPTS:
            if lo <= cp <= hi:
                counts[lang] = counts.get(lang, 0) + 1
                break
    if not counts:
        return default
    return max(counts.items(), key=lambda kv: kv[1])[0]


_MD_RE = re.compile(r"(\*\*|__|`|#+\s|\[(.*?)\]\((.*?)\))")


def speakable(text: str, limit: int = 700) -> str:
    """Strip markdown/links/emoji so text reads naturally when spoken."""
    text = re.sub(r"\[(.*?)\]\((.*?)\)", r"\1", text or "")
    text = re.sub(r"\s?\[\d{1,2}(?:\s*,\s*\d{1,2})*\]", "", text)  # source markers such as [2]
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"[*_`#>|]+", "", text)
    text = re.sub(r"^\s*[-•]\s+", "", text, flags=re.M)
    text = "".join(ch for ch in text if unicodedata.category(ch) not in {"So", "Cs"})
    text = re.sub(r"\s+", " ", text).strip()
    return clip(text, limit)
