# -*- coding: utf-8 -*-
"""Nettoyage du texte sélectionné avant lecture (markdown, code, URLs, emojis).

Pensé pour des sorties type Claude Code : gère les lignes coupées par le
terminal, les puces, les titres, les chemins et extensions de fichiers.
"""
import re

_CODE_FENCE = re.compile(r"```[\s\S]*?(?:```|$)")
_INLINE_CODE = re.compile(r"`([^`\n]+)`")
_URL = re.compile(r"https?://\S+|www\.\S+")
_BOLD_ITAL = re.compile(r"\*\*|__|(?<!\w)[*_](?=\S)|(?<=\S)[*_](?!\w)")
_BULLET = re.compile(r"^\s*(?:[-*+•▸›>|]|\d+[.)])\s+")
_HEADER = re.compile(r"^\s*#{1,6}\s+")
_EMOJI = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F900-\U0001F9FF"
    "\U0001FA70-\U0001FAFF\U00002B00-\U00002BFF←-⇿─-◿"
    "✀-➿️]")
_WS = re.compile(r"[ \t]+")
_EXT = re.compile(
    r"\b(\w[\w\-]*)\.(py|pyw|js|ts|tsx|jsx|json|yaml|yml|md|txt|html?|css|"
    r"exe|wav|mp3|png|jpe?g|gif|svg|env|lock|toml|ini|cfg|conf|sh|ps1|bat|"
    r"sql|csv|xml|zip|tar|gz|log|db|venv)\b")
_PATH = re.compile(r"(?<![\w.])/((?:[\w\-.~]+/)*[\w\-.~]+)")
_SENT_END = re.compile(r"[.!?…]['\"»)]*$")
_PUNCT_END = re.compile(r"[.!?…:;,]['\"»)]*$")


def _verbalize_tech(t: str) -> str:
    t = _EXT.sub(lambda m: f"{m.group(1)} point {m.group(2)}", t)

    def path_repl(m):
        return " slash " + m.group(1).replace("/", " slash ")

    return _PATH.sub(path_repl, t)


def clean_text(t: str) -> str:
    t = t.replace("\r\n", "\n").replace("\r", "\n")
    t = _CODE_FENCE.sub(" (bloc de code omis) ", t)
    t = _INLINE_CODE.sub(r"\1", t)
    t = _URL.sub(" (lien) ", t)
    t = _EMOJI.sub("", t)

    lines = t.split("\n")
    kinds, texts = [], []
    for line in lines:
        s = line.strip()
        if not s:
            kinds.append("blank")
            texts.append("")
            continue
        if _HEADER.match(line):
            kinds.append("item")
            texts.append(_HEADER.sub("", line).strip())
        elif _BULLET.match(line):
            kinds.append("item")
            texts.append(_BULLET.sub("", line).strip())
        else:
            kinds.append("text")
            texts.append(s)

    out = []
    n = len(texts)
    for i in range(n):
        if kinds[i] == "blank":
            continue
        cur = texts[i]
        nxt_kind = None
        for j in range(i + 1, n):
            nxt_kind = kinds[j]
            nxt_first = texts[j][:1]
            break
        else:
            nxt_first = ""
        sep = " "
        if nxt_kind is None:
            sep = ""
        elif kinds[i] == "item" or nxt_kind in ("blank", "item"):
            sep = ". " if not _PUNCT_END.search(cur) else " "
        elif nxt_kind == "text":
            # ligne coupée par le terminal : continuation si pas de fin de phrase
            if _SENT_END.search(cur) or _PUNCT_END.search(cur):
                sep = " "
            elif nxt_first.isupper():
                sep = ". "
            else:
                sep = " "
        out.append(cur + sep)

    t = "".join(out)
    t = _BOLD_ITAL.sub(" ", t)
    t = _verbalize_tech(t)
    t = _WS.sub(" ", t)
    t = re.sub(r"\s+([.!?,;:])", r"\1", t)
    t = re.sub(r"([.!?,;:])\1+", r"\1", t)
    return t.strip()


def split_sentences(t: str, max_len: int = 300):
    """Découpe en phrases, regroupées jusqu'à max_len caractères."""
    sents = re.split(r"(?<=[.!?;:])\s+", t)
    groups, cur = [], ""
    for s in sents:
        s = s.strip()
        if not s:
            continue
        while len(s) > max_len:  # phrase géante sans ponctuation
            cut = s.rfind(",", 0, max_len)
            cut = cut if cut > 40 else max_len
            groups.append((cur + " " + s[:cut]).strip() if cur else s[:cut])
            cur, s = "", s[cut:].lstrip(", ")
        if cur and len(cur) + len(s) + 1 > max_len:
            groups.append(cur)
            cur = s
        else:
            cur = (cur + " " + s).strip()
    if cur:
        groups.append(cur)
    return groups
