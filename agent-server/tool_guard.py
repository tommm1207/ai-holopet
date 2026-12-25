"""Checks a tool call against the user's own words before it runs, whoever asked for it (fast matcher or any LLM).

Small models are bad at arithmetic and at "don't" / "later". This module is plain code, so it is not:
- a reminder gets the delay the user said ("bốn tiếng rưỡi" = 16200 s), never one the model worked out;
- an action that the user forbids ("đừng mở KiCad") or wants later ("lát nữa khóa máy") does not run now.
A sentence without a negation, a time or a reminder in it passes untouched.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Callable

# ---------------------------------------------------------------------------
# Durations in spoken or typed Vietnamese
# ---------------------------------------------------------------------------
_TOKEN_RE = re.compile(r"\d+:\d+|\d+(?:[.,]\d+)?|[^\W\d_]+")
_ACCENTED_NUMBERS = {
    "một": 1, "mốt": 1, "hai": 2, "ba": 3, "bốn": 4, "tư": 4, "năm": 5, "lăm": 5, "nhăm": 5, "sáu": 6, "bảy": 7, "bẩy": 7,
    "tám": 8, "chín": 9,
}
_PLAIN_NUMBERS = {"mot": 1, "hai": 2, "ba": 3, "bon": 4, "tu": 4, "nam": 5, "lam": 5, "nham": 5, "sau": 6, "bay": 7,
                  "tam": 8, "chin": 9}
_UNITS = {"giay": 1, "phut": 60, "gio": 3600, "tieng": 3600, "ngay": 86400, "tuan": 604800}
_SHORT_UNITS = {"s": 1, "p": 60, "ph": 60, "h": 3600, "g": 3600}  # only right after digits: "10p", "1h30"
_ABOUT = frozenset("khoang tam chung co do dung gan hon vong them".split())  # "sau khoảng 10 phút"
_DAY_PARTS = frozenset("sang trua chieu toi dem khuya".split())
_AFTER_BARE_MINUTES = frozenset("nua sau nha nhe nhen di nhac bao keu".split())  # "1 tiếng 20 nữa"
_BARE_TRIGGERS = frozenset("hen timer canh dat thuc nguoc nhac gio".split())  # "hẹn 10 phút", "báo thức 5 phút"


def _plain(token: str) -> str:
    text = unicodedata.normalize("NFD", token.lower().replace("đ", "d").replace("Đ", "d"))
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn")


@dataclass(frozen=True)
class Duration:
    seconds: float | None  # None: a length of time is named, but not one a reminder can be set from
    start: int  # character span in the NFC text
    end: int
    kind: str  # "after" ("sau 10 phút", "10 phút nữa"), "bare" ("hẹn 10 phút"), "other" ("trước 5 phút", "bài 3 phút")


class _Reader:
    """Reads numbers and units token by token. Accents decide when the user types them: "sáu" is 6, "sau" is after."""

    def __init__(self, text: str) -> None:
        self.text = unicodedata.normalize("NFC", text)
        found = list(_TOKEN_RE.finditer(self.text))
        self.spans = [m.span() for m in found]
        self.raw = [m.group().lower() for m in found]
        self.norm = [_plain(t) for t in self.raw]
        self.accented = any(r != n for r, n in zip(self.raw, self.norm))

    def tok(self, i: int) -> str:
        return self.norm[i] if 0 <= i < len(self.norm) else ""

    def is_(self, i: int, accented_word: str) -> bool:
        if not 0 <= i < len(self.norm):
            return False
        return self.raw[i] == accented_word if self.accented else self.norm[i] == _plain(accented_word)

    def digit(self, i: int) -> int | None:
        if not 0 <= i < len(self.norm):
            return None
        return _ACCENTED_NUMBERS.get(self.raw[i]) if self.accented else _PLAIN_NUMBERS.get(self.norm[i])

    def number(self, i: int) -> tuple[float, int] | None:
        """(value, index after it) of the number that starts at token i: "25", "1,5", "hai mươi lăm", "mười hai"."""
        if not 0 <= i < len(self.norm):
            return None
        if re.fullmatch(r"\d+(?:[.,]\d+)?", self.raw[i]):
            return float(self.raw[i].replace(",", ".")), i + 1
        first = self.digit(i)
        tens = 0
        if first is None:
            if not (self.is_(i, "mười") or self.is_(i, "chục")):
                return None
            tens, i = 10, i + 1
        elif self.is_(i + 1, "mươi") or self.is_(i + 1, "chục"):
            tens, i = first * 10, i + 2
        else:
            return float(first), i + 1
        unit = self.digit(i)
        return (float(tens + unit), i + 1) if unit is not None else (float(tens), i)

    def unit(self, i: int) -> int | None:
        name = self.tok(i)
        if name in _SHORT_UNITS and re.fullmatch(r"\d.*", self.tok(i - 1)):
            return _SHORT_UNITS[name]
        if name == "ngay" and self.accented and self.raw[i] != "ngày":
            return None  # "ngay" = right now
        return _UNITS.get(name)

    def length(self, i: int) -> tuple[float, int, int, bool] | None:
        """(seconds, index after it, first unit, minutes given without "phút") of the length that starts at token i."""
        if self.is_(i, "nửa") and self.unit(i + 1):
            unit = self.unit(i + 1) or 0
            return unit / 2, i + 2, unit, False
        if self.unit(i) and self.is_(i + 1, "rưỡi"):  # "tiếng rưỡi nữa" = an hour and a half
            unit = self.unit(i) or 0
            return unit * 1.5, i + 2, unit, False
        num = self.number(i)
        unit = self.unit(num[1]) if num else None
        if num is None or unit is None:
            return None
        total, j = num[0] * unit, num[1] + 1
        if self.tok(j) == "dong" and self.tok(j + 1) == "ho":
            j += 2
        if self.is_(j, "rưỡi"):
            return total + unit / 2, j + 1, unit, False
        more = self.number(j)
        if more is None:
            return total, j, unit, False
        smaller = self.unit(more[1])
        if smaller and smaller < unit:
            j = more[1] + 1
            total += more[0] * smaller
            last = self.number(j)
            if last and self.unit(last[1]) and (self.unit(last[1]) or 0) < smaller:  # "1 giờ 5 phút 30 giây"
                total, j = total + last[0] * (self.unit(last[1]) or 0), last[1] + 1
            return total, j, unit, False
        glued = self.spans[j - 1][1] == self.spans[j][0]  # "1h30"
        if smaller is None and unit in (60, 3600) and (glued or self.tok(more[1]) in _AFTER_BARE_MINUTES | {""}):
            return total + more[0] * unit / 60, more[1], unit, True
        return total, j, unit, False


def durations(text: str) -> list[Duration]:
    """Every length of time named in `text`, in order. A clock time ("8 giờ tối", "lúc 9 giờ 15") is not a length."""
    r = _Reader(text)
    out: list[Duration] = []
    i = 0
    while i < len(r.norm):
        got = r.length(i)
        if got is None:
            i += 1
            continue
        seconds, j, unit, bare_minutes = got
        clock_unit = unit == 3600 and not any(r.tok(k) == "tieng" for k in range(i, j))
        before = i - 1
        while r.tok(before) in _ABOUT:
            before -= 1
        nua = r.is_(j, "nữa")
        after_word = r.is_(before, "sau") or r.tok(before) == "trong" or (r.tok(before) == "qua" and r.accented and r.raw[before] == "quá")
        later = nua or r.is_(j, "sau") or after_word or r.is_(before, "nữa")  # "lát nữa khoảng 15 phút"
        is_clock = clock_unit and not nua and r.tok(before) not in {"timer", "nguoc"} and (
            not later or bare_minutes or r.tok(j) in _DAY_PARTS
        )
        value: float | None = seconds
        prev_is_number = (
            i > 0 and r.number(i - 1) is not None and not r.is_(i - 1, "sau")
            and r.tok(i - 1)[0].isdigit() == r.tok(i)[0].isdigit()  # "cho ba 10 phút nữa": ba = father
        )
        if prev_is_number or (not r.accented and r.tok(i) == "sau" and r.tok(i + 1) == "muoi"):
            value = None  # "5-10 phút", "năm mười phút"; without accents "sau muoi phut" is "after 10" or "60"
        if is_clock:
            if after_word and r.tok(j) not in _DAY_PARTS:
                value = None  # "sau 8h30": after half past eight, or in 8.5 hours?
            else:
                i = j
                continue
        if r.tok(before) in {"truoc", "moi", "cu"} and not nua:
            kind, value = "other", None  # "trước 5 phút", "mỗi 30 phút": not a delay from now
        elif later:
            kind = "after"
        elif r.tok(before) in _BARE_TRIGGERS or before < 0:
            kind = "bare"
        else:
            kind = "other"
        out.append(Duration(value, r.spans[i][0], r.spans[j - 1][1], kind))
        i = j
    return out


# ---------------------------------------------------------------------------
# Which parts of the sentence are orders for right now
# ---------------------------------------------------------------------------
_CLOCK = r"(?:luc \d+ \d+|(?:luc )?\d+ ?(?:h|gio)(?:\b| ?\d+(?: ?phut)?\b)(?: ruoi)?)"
_DAY = (r"(?:(?:sang|trua|chieu|toi|dem|khuya|ngay) (?:mai|nay|mot|kia)|ngay kia|hom sau|nua dem|cuoi tuan|dau tuan|tuan sau|tuan toi"
        r"|thang sau|chu nhat|thu (?:\d|hai|ba|tu|nam|sau|bay))")
_CALENDAR_RE = re.compile(rf"\b(?:{_CLOCK}|{_DAY})(?: (?:sang|trua|chieu|toi|dem|khuya)\b)?(?:,? ?(?:{_CLOCK}|{_DAY}))*")
_LATER = ("lát nữa", "chốc nữa", "lát hồi", "tối về", "chiều về", "trưa về", "khi nào", "chừng nào", "mai mốt", "để lát",
          "hồi nào mình", "lúc nào")
_LATER_FIRST = ("chút nữa", "tí nữa", "xíu nữa", "hồi nữa", "một lát", "mai")
_WAIT_FIRST = ("đợi", "chờ")  # only as typed with accents: "doi" is also "đổi", "cho" is also "cho"
_NOT_FIRST_ACCENTED = ("chớ", "cấm")  # without accents these are "cho" and "cắm"
_NOT_FIRST = ("khỏi", "khoan")  # negations only where the clause starts: "tắt cho khỏi ồn", "máy khoan"
_NOT_ANYWHERE = ("không cần", "chưa cần", "khỏi cần", "không muốn", "không phải")
_SO_THAT = frozenset("cho de keo".split())  # "tắt tiếng cho đừng ồn": a purpose, not a ban
_MORE_VERBS = ("cho", "bấm", "nhấn", "vào", "ngưng", "ngừng", "nhỏ", "đưa", "kêu", "hiện", "vuốt", "mời", "khởi", "thu")
_PRONOUNS = frozenset("minh toi tui em anh chi to tao".split())
_POLITE = frozenset("di nhe nha nhen nghe gium giup dum ho minh toi tui em anh chi ban tomi oi a voi thi hay moi ma "
                    "thoi duoc khong luon ne nao cai vay do".split())
_NOT_STOP_BUT_DONT = frozenset("nhac phat bai video phim".split())  # "dung nhac" = "dừng nhạc"
_NOT_REMIND_BEFORE = frozenset("phat mo bat nghe tat dung choi bai ban loa tieng".split())  # "bat nhac minh thich"

_KEYWORDS: dict[str, tuple[str, ...]] = {
    "wake": ("dậy", "thức", "wake", "bật máy", "mở máy", "bật laptop", "mở laptop", "bật pc", "mở pc"),
    "lock": ("khóa", "lock"),
    "sleep": ("ngủ", "sleep", "màn hình", "tắt máy", "tắt laptop"),
    "play_pause": ("nhạc", "bài", "spotify", "youtube", "video", "phim"),
    "vol_up": ("tiếng", "âm lượng", "loa", "âm", "volume"),
    "vol_down": ("tiếng", "âm lượng", "loa", "âm", "volume"),
    "mute": ("tiếng", "loa", "mute", "im", "câm"),
    "antigravity": ("antigravity",), "antigravity_ide": ("antigravity", "ide"), "terminal": ("terminal", "powershell", "lệnh"),
    "explorer": ("explorer", "thư mục", "file"), "browser": ("trình duyệt", "chrome", "edge", "web"),
    "kicad": ("kicad",), "zalo": ("zalo",), "obs": ("obs",),
    "start_claude_remote": ("claude", "remote"), "feed": ("ăn",), "pet": ("xoa", "vuốt"),
    "set_mode": ("chế độ", "mode", "sứa", "quả cầu", "matrix", "hình"),
}

NOTE_LATER = ("Mình chưa hẹn giờ cho lệnh đó được nên chưa làm, tới lúc bạn gọi mình nhé. "
              "Hay bạn muốn mình đặt lời nhắc?")
NOTE_DONT = "Mình hiểu là bạn không muốn làm việc đó, nên mình không bấm gì nhé."
NOTE_WHEN = ("Mình chỉ nhắc một lần sau một khoảng thời gian, chưa hẹn theo giờ trong ngày được. "
             "Bạn muốn mình nhắc sau bao lâu, ví dụ 30 phút nữa?")
NOTE_UNSURE = "Mình chưa chắc bạn muốn làm lệnh đó ngay bây giờ nên chưa làm. Bạn nói lại giúp mình nhé?"


@dataclass
class _Clause:
    start: int
    end: int
    link: str  # how it follows the clause before it: "start", "comma", "then" (rồi, xong), "and" (và, với)
    state: str = "now"  # "now", "later", "dont", "remind"
    time_only: bool = False


@dataclass
class Checked:
    """One tool call after the check: run `args`, or do not run it and tell the user `note`."""

    name: str
    args: dict[str, Any]
    note: str = ""


class ToolGuard:
    """Checks the tool calls of one turn.

    `reader` builds the token view of a sentence (agent_core._Utterance). `asked` is the user's previous message when
    Tomi answered it with a question: "nhắc mình uống nước" - "Sau bao lâu?" - "10 phút".
    """

    def __init__(self, message: str, reader: Callable[[str], Any], asked: str = "") -> None:
        self.message = unicodedata.normalize("NFC", message)
        self.utt = reader(self.message)
        self.reader = reader
        self.asked = unicodedata.normalize("NFC", asked)
        self.durations = durations(self.message)
        self.time_tokens = self._time_tokens()
        self.clauses = self._clauses()

    # -- reading the sentence ----------------------------------------------------------------------------------
    def _token_range(self, start: int, end: int) -> range:
        """Tokens of the utterance that lie inside the character span [start, end) of the message."""
        spans = [m.span() for m in re.finditer(r"\w+", self.message.lower())]
        hit = [i for i, (a, b) in enumerate(spans) if a < end and b > start]
        return range(hit[0], hit[-1] + 1) if hit else range(0)

    def _time_tokens(self) -> frozenset[int]:
        return frozenset(i for d in self.durations for i in self._token_range(d.start, d.end))

    def _calendar_spans(self) -> list[tuple[int, int, bool]]:
        """(first token, token after it, said with "lúc") for clock times and days."""
        text = self.utt.text
        starts = [m.start() for m in re.finditer(r"\w+", text)]
        out = []
        for m in _CALENDAR_RE.finditer(text):
            inside = [i for i, s in enumerate(starts) if m.start() <= s < m.end()]
            if not inside or set(inside) & self.time_tokens:
                continue
            words = m.group().split()
            if self.utt.accented and words[0] == "toi" and self.utt.raw[inside[0]] != "tối":
                continue  # "tôi nay ..."
            out.append((inside[0], inside[-1] + 1, "luc" in words))
        return out

    def _first_verb(self, start: int, end: int) -> int:
        for i in range(start, end):
            if i not in self.time_tokens and (self.utt.order_at(i) or any(self.utt.find(v, i, i + 1) == i for v in _MORE_VERBS)):
                return i
        return -1

    def _lead(self, start: int, end: int) -> int:
        while start < end and self.utt.norm[start] in _POLITE and self.utt.norm[start] != "khong":
            start += 1
        return start

    def _cut(self) -> list[_Clause]:
        utt, n = self.utt, len(self.utt.norm)
        words = {"then": ("rồi", "xong"), "and": ("và", "với", "cùng")}
        out: list[_Clause] = []
        start, link, i = 0, "start", 0
        while i < n:
            number = i > 0 and utt.norm[i].isdigit() and utt.norm[i - 1].isdigit()  # "1,5 tiếng", "8:30"
            here = "comma" if i in utt.breaks and not number else ""
            j = i
            while j < n and (j == i or j not in utt.breaks):
                kind = next((k for k, ws in words.items() if any(utt.find(w, j, j + 1) == j for w in ws)), "")
                if not kind or j in self.time_tokens:
                    break
                here = here or kind
                j += 1
            if here and i > start:
                out.append(_Clause(start, i, link))
                start, link = j, here
            elif here:
                start, link = j, (here if out else "start")
            i = max(j, i + 1)
        if start < n:
            out.append(_Clause(start, n, link))
        return out

    def _dont_at(self, c: _Clause) -> int:
        """Where a negated order starts in the clause, or -1."""
        utt = self.utt
        lead = self._lead(c.start, c.end)
        for word in _NOT_FIRST + (_NOT_FIRST_ACCENTED if utt.accented else ()):
            if utt.find(word, lead, lead + 1) == lead and utt.nxt(lead + 1) not in {"dong", "chay", "tao"}:
                return lead  # "khoi dong OBS" is "khởi động"
        if utt.find("không", lead, lead + 1) == lead and utt.order_at(lead + 1) and utt.nxt(lead + 2) != "duoc":
            return lead
        for i in range(c.start, c.end):
            if any(utt.find(p, i, i + 2) == i for p in _NOT_ANYWHERE) and utt.order_at(self._lead(i + 2, c.end)):
                return i  # but "không cần Claude Remote nữa, tắt hộ mình" is an order
            if utt.norm[i] != "dung" or (i > c.start and utt.norm[i - 1] in _SO_THAT | {"tam"}):
                continue
            nxt = utt.nxt(i + 1)
            after = utt.nxt(i + 2) if nxt == "co" else nxt
            if after == "quen":
                continue
            if utt.accented:
                if utt.raw[i] == "đừng":
                    return i
            elif after not in _NOT_STOP_BUT_DONT and (nxt == "co" or after == "lam" or utt.order_at(i + 1)):
                return i
        return -1

    def _is_later(self, c: _Clause) -> bool:
        utt = self.utt
        if any(d.kind == "after" and self._token_range(d.start, d.end).start in range(c.start, c.end) for d in self.durations):
            return True
        for phrase in _LATER:
            at = utt.find(phrase, c.start, c.end)
            if at >= 0 and not (phrase == "lúc nào" and utt.nxt(at + 2) == "cung"):
                return True
        lead = self._lead(c.start, c.end)
        if any(c.start <= utt.find(p, c.start, lead + 3) <= lead for p in _LATER_FIRST):
            return True
        if utt.accented and any(utt.find(p, lead, lead + 1) == lead for p in _WAIT_FIRST):
            return True
        verb = self._first_verb(c.start, c.end)
        for a, b, exact in self._calendar_spans():
            if not c.start <= a < c.end:
                continue
            if verb < 0:
                if exact:
                    return True
                continue
            if b <= verb:  # "sáng mai mở nhạc", but not "tối nay mình học khuya mở KiCad đi"
                if all(t in _POLITE for t in utt.norm[b:verb]):
                    return True
            elif exact or sum(t not in _POLITE for t in utt.norm[verb + 1 : a]) <= 2:  # "cho máy ngủ tối nay"
                return True
        return False

    def _reminds(self, start: int, end: int) -> bool:
        utt = self.utt
        for i in range(start, end):
            nxt, prev = utt.nxt(i + 1), utt.norm[i - 1] if i > start else ""
            if utt.raw[i] == "nhắc":
                return True
            if utt.norm[i] == "nhac" and not utt.accented and (nxt in _PRONOUNS or nxt in {"nho", "viec"}):
                if prev not in _NOT_REMIND_BEFORE or i - 1 in self.time_tokens:  # "sau 6 tieng nhac minh"
                    return True
            if any(utt.find(v, i, i + 1) == i for v in ("báo", "kêu", "gọi")) and nxt in _PRONOUNS:
                return True
            if any(utt.find(p, i, i + 2) == i for p in ("báo thức", "đếm ngược", "hẹn giờ", "đặt hẹn", "lời nhắc")):
                return True
            if utt.find("đánh thức", i, i + 2) == i and utt.nxt(i + 2) in _PRONOUNS:
                return True
            if utt.norm[i] in {"timer", "alarm", "remind", "reminder"} or (
                utt.find("hẹn", i, i + 1) == i and i + (2 if nxt in _PRONOUNS else 1) in self.time_tokens  # "hẹn mình 35 phút"
            ):
                return True
            if utt.accented and utt.raw[i] == "canh" and i + 1 in self.time_tokens:
                return True
        return False

    def _clauses(self) -> list[_Clause]:
        utt = self.utt
        out: list[_Clause] = []
        for c in self._cut():
            at = self._dont_at(c)
            if at > c.start and self._first_verb(c.start, at) >= 0:  # "khóa máy đi đừng mở OBS"
                out.append(_Clause(c.start, at, c.link))
                c = _Clause(at, c.end, "comma", "dont")
            elif at >= 0:
                c.state = "dont"
            out.append(c)
        for k, c in enumerate(out):
            taken = set(self.time_tokens)
            for a, b, _exact in self._calendar_spans():
                taken |= set(range(a, b))
            for phrase in _LATER + _LATER_FIRST:
                at = utt.find(phrase, c.start, c.end)
                if at >= 0:
                    taken |= set(range(at, at + len(phrase.split())))
            rest = [i for i in range(c.start, c.end) if i not in taken]
            c.time_only = len(rest) < c.end - c.start and all(utt.norm[i] in _POLITE | {"nua", "sau", "trong", "luc"} for i in rest)
            if c.state == "now" and self._reminds(c.start, c.end):
                c.state = "remind"
            elif c.state == "now" and self._is_later(c):
                c.state = "later"
            elif c.state == "now" and k and utt.norm[c.start] == "thi" and utt.norm[c.start - 1] == "xong":
                c.state = "later"  # "họp xong thì khóa máy"
            if not k:
                continue
            prev, orders = out[k - 1], self._first_verb(c.start, c.end) >= 0
            if c.state == "now":
                if prev.state == "later" and (c.link in {"then", "and"} or prev.time_only):
                    c.state = "later"
                elif prev.state == "dont" and (c.link == "and" or not orders):
                    c.state = "dont"
                elif prev.state == "remind" and c.link == "and" and not orders:
                    c.state = "remind"
            elif c.state == "later" and c.time_only and prev.state == "now":
                prev.state = "later"  # "khóa máy, 10 phút nữa nhé"
            elif c.state == "remind" and prev.time_only:
                prev.state = "remind"  # "10 phút nữa, nhắc mình ..."
        if any(c.state == "dont" and re.search(r"\bgi (?:het|ca|nua)\b", " ".join(utt.norm[c.start : c.end])) for c in out):
            for c in out:
                c.state = "dont"  # "đừng mở gì hết"
        return out

    def has_order_now(self) -> bool:
        return any(c.state == "now" and self._first_verb(c.start, c.end) >= 0 for c in self.clauses)

    # -- checking the calls ------------------------------------------------------------------------------------
    def action_note(self, what: str) -> str:
        """Why `what` (a HID command, an app name, ...) must not run now, or "" when it may."""
        dead = [c for c in self.clauses if c.state != "now"]
        if not dead:
            return ""
        live = [c for c in self.clauses if c.state == "now" and self._first_verb(c.start, c.end) >= 0]
        utt = self.utt

        def named(c: _Clause) -> bool:
            for word in _KEYWORDS.get(what, ()):
                at = utt.find(word, c.start, c.end)
                while at >= 0:
                    if at not in self.time_tokens:  # the "tiếng" of "2 tiếng nữa" is an hour, not a sound
                        return True
                    at = utt.find(word, at + 1, c.end)
            return False

        if any(named(c) for c in live):
            return ""
        blocking = [c for c in dead if named(c) and (c.state == "dont" or self._first_verb(c.start, c.end) >= 0)]
        if live and not blocking:
            return ""
        states = [c.state for c in blocking or dead]
        return NOTE_DONT if "dont" in states else NOTE_LATER if "later" in states else NOTE_UNSURE

    def _delays(self) -> list[float]:
        """The delays a reminder of this turn may have. Empty: the user has to say when."""
        for text, found in ((self.message, self.durations), (self.asked, durations(self.asked) if self.asked else [])):
            usable = [d for d in found if d.kind == "after"] or [d for d in found if d.kind == "bare"]
            if not usable and text is self.message and self.asked and len(found) == 1:
                usable = [d for d in found if d.kind != "other" or d.seconds is not None]
            if any(d.seconds is None for d in found if d in usable or d.kind == "other"):
                return []
            if usable:
                return [float(d.seconds) for d in usable if d.seconds]
        return []

    def _title(self, title: str) -> str:
        """The model's title if it shares a word with what the user said, else the user's own words."""
        said = set(self.utt.norm) | {_plain(t) for t in re.findall(r"\w+", self.asked)}
        words = [_plain(t) for t in re.findall(r"\w+", title)]
        if any(w in said and w not in _POLITE for w in words):
            return title
        own = next((c for c in self.clauses if c.state == "remind"), None)
        if own is None:
            return title
        skip = _POLITE | {"nhac", "bao", "keu", "goi", "nua", "sau", "trong", "hen", "nho", "khoang", "tam", "chung"}
        kept = [i for i in range(own.start, own.end) if i not in self.time_tokens]
        while kept and self.utt.norm[kept[0]] in skip:
            kept.pop(0)
        while kept and self.utt.norm[kept[-1]] in skip:
            kept.pop()
        return " ".join(self.utt.raw[i] for i in kept).capitalize() or title

    def check(self, calls: list[tuple[str, dict[str, Any]]]) -> list[Checked]:
        """The calls of one model answer, in order: corrected, or stopped with a note for the user."""
        out: list[Checked] = []
        reminders: list[Checked] = []
        for name, args in calls:
            item = Checked(name, dict(args or {}))
            out.append(item)
            if name == "set_reminder":
                reminders.append(item)
                continue
            what = {"pc_hid_action": item.args.get("cmd"), "launch_app": item.args.get("app_name"),
                    "start_claude_remote": "" if item.args.get("action") == "status" else name,
                    "pet_control": "" if item.args.get("action") == "status" else item.args.get("action")}.get(name)
            if what:
                item.note = self.action_note(str(what).strip().lower())
        if reminders:
            self._check_reminders(reminders)
        return out

    def _check_reminders(self, items: list[Checked]) -> None:
        states = {c.state for c in self.clauses}
        note = ""
        delays = self._delays()
        if "remind" not in states:
            order_later = any(c.state == "later" and self._first_verb(c.start, c.end) >= 0 for c in self.clauses)
            asked_reminder = bool(self.asked) and any(c.state == "remind" for c in ToolGuard(self.asked, self.reader).clauses)
            if "dont" in states and "now" not in states:
                note = NOTE_DONT
            elif not asked_reminder and (order_later or not self.asked):
                note = NOTE_LATER if "later" in states else NOTE_WHEN
        if not note and not delays:
            note = NOTE_WHEN
        if note:
            for item in items:
                item.note = note
            return
        left, unmatched = list(delays), []
        for item in items:
            item.args["title"] = self._title(str(item.args.get("title", "")))
            try:
                hit = next((d for d in left if abs(d - float(item.args.get("delay_seconds", 0))) < 0.5), None)
            except (TypeError, ValueError):
                hit = None
            if hit is None:
                unmatched.append(item)
            else:
                item.args["delay_seconds"] = hit
                if len(delays) > 1:
                    left.remove(hit)
        for n, item in enumerate(unmatched):
            if len(delays) == 1:
                item.args["delay_seconds"] = delays[0]
            elif len(left) == len(unmatched):
                item.args["delay_seconds"] = left[n]
            else:
                item.note = NOTE_WHEN
