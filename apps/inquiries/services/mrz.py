"""Read a passport's machine-readable zone (MRZ) from OCR text.

The two lines at the foot of a passport's data page (ICAO 9303, format TD3:
2 lines of 44 characters) carry the holder's names, the passport number,
nationality, dates of birth and expiry, and sex, each in a fixed position,
with check digits over the number and the dates. That makes them the one
part of a passport a free OCR engine can be trusted with: the positions say
whether a character must be a letter or a digit, and the check digits say
whether a field was read right.

Pure functions only; the OCR itself is in passport_reader.py.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

LINE_LENGTH = 44

# What OCR engines mistake for what. Applied by position: a digit-only field
# turns look-alike letters into digits, a letter-only field the reverse.
_TO_DIGIT = str.maketrans(
    {
        "O": "0",
        "Q": "0",
        "D": "0",
        "U": "0",
        "I": "1",
        "L": "1",
        "Z": "2",
        "S": "5",
        "G": "6",
        "B": "8",
        "T": "7",
    }
)
_TO_LETTER = str.maketrans(
    {"0": "O", "1": "I", "2": "Z", "5": "S", "6": "G", "8": "B", "7": "T", "4": "A"}
)
# Pairs tried, one swap at a time, on a field whose check digit fails.
_SWAPS = {
    "0": "O",
    "O": "0",
    "1": "I",
    "I": "1",
    "2": "Z",
    "Z": "2",
    "5": "S",
    "S": "5",
    "8": "B",
    "B": "8",
    "6": "G",
    "G": "6",
    "D": "0",
    "Q": "0",
}

_WEIGHTS = (7, 3, 1)


def check_digit(value: str) -> int:
    """ICAO 9303 check digit: weights 7-3-1 over the values 0-9, A=10…Z=35, <=0."""
    total = 0
    for index, char in enumerate(value):
        if char.isdigit():
            number = int(char)
        elif "A" <= char <= "Z":
            number = ord(char) - 55
        else:
            number = 0
        total += number * _WEIGHTS[index % 3]
    return total % 10


def _passes(value: str, digit: str) -> bool:
    return digit.isdigit() and check_digit(value) == int(digit)


def _clean(text: str) -> str:
    """OCR text as MRZ characters only: capitals, digits and the < filler."""
    text = text.upper().replace("«", "<<").replace("‹", "<").replace(" ", "")
    return re.sub(r"[^A-Z0-9<]", "", text)


def _fit(line: str) -> str:
    """Exactly 44 characters: a short read loses filler at the end, which is
    where a TD3 line keeps it."""
    return line[:LINE_LENGTH].ljust(LINE_LENGTH, "<")


def _repair(value: str, digit: str) -> str:
    """The value as read, or the one look-alike swap that makes its check digit
    pass. Only a single swap: two would start to manufacture matches."""
    if _passes(value, digit):
        return value
    for index, char in enumerate(value):
        swap = _SWAPS.get(char)
        if swap:
            candidate = value[:index] + swap + value[index + 1 :]
            if _passes(candidate, digit):
                return candidate
    return value


def _date(yymmdd: str, *, past: bool) -> date | None:
    """A six-digit MRZ date. Births are in the past, so a two-digit year above
    this year's is last century; expiry dates are this century."""
    if not yymmdd.isdigit():
        return None
    yy, mm, dd = int(yymmdd[:2]), int(yymmdd[2:4]), int(yymmdd[4:])
    century = 1900 if past and yy > date.today().year % 100 else 2000
    try:
        return date(century + yy, mm, dd)
    except ValueError:
        return None


def _words(part: str) -> str:
    """A name field's parts, which the MRZ separates with single <."""
    return " ".join(word for word in part.translate(_TO_LETTER).split("<") if word)


def _names(field_text: str) -> tuple[str, str]:
    """Surname and given names: the MRZ puts << between the two."""
    surname, _, given = field_text.partition("<<")
    return _words(surname), _words(given)


@dataclass
class MrzResult:
    surname: str = ""
    given_names: str = ""
    passport_number: str = ""
    nationality: str = ""
    issuing_country: str = ""
    date_of_birth: date | None = None
    expiry_date: date | None = None
    sex: str = ""
    lines: list[str] = field(default_factory=list)
    checks: dict[str, bool] = field(default_factory=dict)

    @property
    def all_checks_pass(self) -> bool:
        return bool(self.checks) and all(self.checks.values())

    def as_dict(self) -> dict:
        return {
            "surname": self.surname,
            "given_names": self.given_names,
            "passport_number": self.passport_number,
            "nationality": self.nationality,
            "issuing_country": self.issuing_country,
            "date_of_birth": self.date_of_birth.isoformat() if self.date_of_birth else None,
            "expiry_date": self.expiry_date.isoformat() if self.expiry_date else None,
            "sex": self.sex,
            "mrz": self.lines,
            "checks": self.checks,
            "all_checks_pass": self.all_checks_pass,
        }


def parse_td3(line1: str, line2: str) -> MrzResult:
    """Fields of a passport MRZ, corrected where position and check digits allow."""
    line1, line2 = _fit(_clean(line1)), _fit(_clean(line2))

    number = _repair(line2[0:9], line2[9:10].translate(_TO_DIGIT))
    number_check = line2[9:10].translate(_TO_DIGIT)
    birth = line2[13:19].translate(_TO_DIGIT)
    birth_check = line2[19:20].translate(_TO_DIGIT)
    expiry = line2[21:27].translate(_TO_DIGIT)
    expiry_check = line2[27:28].translate(_TO_DIGIT)
    optional = line2[28:42]
    composite_check = line2[43:44].translate(_TO_DIGIT)
    composite = number + number_check + birth + birth_check + expiry + expiry_check + optional
    composite += line2[42:43].translate(_TO_DIGIT) if line2[42:43] != "<" else "<"

    surname, given = _names(line1[5:])
    sex = line2[20:21].translate(_TO_LETTER)
    result = MrzResult(
        surname=surname,
        given_names=given,
        passport_number=number.rstrip("<"),
        nationality=line2[10:13].translate(_TO_LETTER).replace("<", ""),
        issuing_country=line1[2:5].translate(_TO_LETTER).replace("<", ""),
        date_of_birth=_date(birth, past=True),
        expiry_date=_date(expiry, past=False),
        sex=sex if sex in ("M", "F") else "",
        checks={
            "passport_number": _passes(number, number_check),
            "date_of_birth": _passes(birth, birth_check),
            "expiry_date": _passes(expiry, expiry_check),
            "composite": _passes(composite, composite_check),
        },
    )
    # The lines as corrected, which is what the checks above were run on.
    fixed2 = (
        number
        + number_check
        + line2[10:13].translate(_TO_LETTER)
        + birth
        + birth_check
        + line2[20:21]
        + expiry
        + expiry_check
        + line2[28:]
    )
    result.lines = [line1, fixed2]
    return result


def _looks_like_mrz(text: str) -> bool:
    return len(text) >= 30 and text.count("<") >= 2


def find_td3(texts: list[str]) -> MrzResult | None:
    """The passport MRZ among OCR'd lines of text, in reading order.

    Line 1 is the one starting P that holds the names; line 2 the long line
    after it. OCR sometimes breaks a line in two, usually where the filler
    runs, so a fragment of nothing but < is joined back on. Without both lines
    there is nothing to read.
    """
    cleaned = [_clean(text) for text in texts]
    cleaned = [text for text in cleaned if text]

    for index, text in enumerate(cleaned):
        # A stray mark read before the P is dropped rather than refused.
        start = 0 if text.startswith("P") else text.find("P<")
        if start < 0 or start > 2 or "<<" not in text or not _looks_like_mrz(text):
            continue
        line1 = text[start:]
        rest = cleaned[index + 1 :]
        while rest and set(rest[0]) == {"<"} and len(line1) < LINE_LENGTH:
            line1 += rest.pop(0)
        candidates = [t for t in rest if len(t) >= 28 and not t.startswith("P<")]
        if not candidates:
            continue
        # The best-reading candidate, not merely the next one: a stray line of
        # print between the two would otherwise be taken for line 2.
        best = max(
            (parse_td3(line1, candidate) for candidate in candidates[:3]),
            key=lambda result: sum(result.checks.values()),
        )
        return best
    return None
