"""ANSEL (ANSI Z39.47, MARC-8 Latin) as GEDCOM 5.5.x uses it.

Bytes below 0x80 are ASCII. 0xA1–0xC8 are spacing letters and signs
(Ł, ø, æ, ß, €, …). 0xE0–0xFE are combining diacritics that come *before*
their base letter, where Unicode puts them after: ``E2 65`` is é. The
decoder moves each run of marks behind the letter that follows and
composes the result (NFC). A byte ANSEL does not define becomes U+FFFD.
"""

from __future__ import annotations

import unicodedata

SPACING = {
    0xA1: "Ł",  # Ł
    0xA2: "Ø",  # Ø
    0xA3: "Đ",  # Đ
    0xA4: "Þ",  # Þ
    0xA5: "Æ",  # Æ
    0xA6: "Œ",  # Œ
    0xA7: "ʹ",  # ʹ soft sign
    0xA8: "·",  # · middle dot
    0xA9: "♭",  # ♭
    0xAA: "®",  # ®
    0xAB: "±",  # ±
    0xAC: "Ơ",  # Ơ
    0xAD: "Ư",  # Ư
    0xAE: "ʼ",  # ʼ alif
    0xB0: "ʻ",  # ʻ ayn
    0xB1: "ł",  # ł
    0xB2: "ø",  # ø
    0xB3: "đ",  # đ
    0xB4: "þ",  # þ
    0xB5: "æ",  # æ
    0xB6: "œ",  # œ
    0xB7: "ʺ",  # ʺ hard sign
    0xB8: "ı",  # ı
    0xB9: "£",  # £
    0xBA: "ð",  # ð
    0xBC: "ơ",  # ơ
    0xBD: "ư",  # ư
    0xBE: "□",  # □ (GEDCOM: empty box)
    0xBF: "■",  # ■ (GEDCOM: black box)
    0xC0: "°",  # °
    0xC1: "ℓ",  # ℓ
    0xC2: "℗",  # ℗
    0xC3: "©",  # ©
    0xC4: "♯",  # ♯
    0xC5: "¿",  # ¿
    0xC6: "¡",  # ¡
    0xC7: "ß",  # ß
    0xC8: "€",  # €
    # GEDCOM's additions (5.5 Appendix D): midline e and o, es zet.
    0xCD: "e",  # midline e
    0xCE: "o",  # midline o
    0xCF: "ß",  # ß (PAF-era files)
}

COMBINING = {
    0xE0: "̉",  # hook above
    0xE1: "̀",  # grave
    0xE2: "́",  # acute
    0xE3: "̂",  # circumflex
    0xE4: "̃",  # tilde
    0xE5: "̄",  # macron
    0xE6: "̆",  # breve
    0xE7: "̇",  # dot above
    0xE8: "̈",  # diaeresis
    0xE9: "̌",  # caron
    0xEA: "̊",  # ring above
    0xEB: "︠",  # ligature, left half
    0xEC: "︡",  # ligature, right half
    0xED: "̕",  # comma above right
    0xEE: "̋",  # double acute
    0xEF: "̐",  # candrabindu
    0xF0: "̧",  # cedilla
    0xF1: "̨",  # ogonek
    0xF2: "̣",  # dot below
    0xF3: "̤",  # diaeresis below
    0xF4: "̥",  # ring below
    0xF5: "̳",  # double low line
    0xF6: "̲",  # low line
    0xF7: "̦",  # comma below
    0xF8: "̜",  # left half ring below
    0xF9: "̮",  # breve below
    0xFA: "︢",  # double tilde, left half
    0xFB: "︣",  # double tilde, right half
    0xFE: "̓",  # comma above
}

_ENCODE_SPACING = {char: byte for byte, char in SPACING.items()}
_ENCODE_COMBINING = {char: byte for byte, char in COMBINING.items()}


def decode(data: bytes) -> tuple[str, int]:
    """The text and how many bytes were not ANSEL (each became U+FFFD)."""

    out: list[str] = []
    marks: list[str] = []
    unknown = 0
    for byte in data:
        if byte in COMBINING:
            marks.append(COMBINING[byte])
            continue
        if byte < 0x80:
            char = chr(byte)
        elif byte in SPACING:
            char = SPACING[byte]
        else:
            char = "�"
            unknown += 1
        if marks and char in "\r\n":
            # Marks before a line break have no letter: keep them visible.
            out.append("".join(marks))
            marks.clear()
        out.append(char)
        if marks:
            out.append("".join(marks))
            marks.clear()
    if marks:
        out.append("".join(marks))
    return unicodedata.normalize("NFC", "".join(out)), unknown


def encode(text: str) -> bytes:
    """ANSEL bytes of ``text``; what ANSEL cannot hold becomes ``?``. Used by
    tests and by an export that is asked for ANSEL."""

    out = bytearray()
    for char in unicodedata.normalize("NFC", text):
        if ord(char) < 0x80:
            out.append(ord(char))
            continue
        if char in _ENCODE_SPACING:
            out.append(_ENCODE_SPACING[char])
            continue
        base, *marks = unicodedata.normalize("NFD", char)
        if ord(base) < 0x80 and marks and all(mark in _ENCODE_COMBINING for mark in marks):
            out.extend(_ENCODE_COMBINING[mark] for mark in marks)
            out.append(ord(base))
            continue
        out.append(ord("?"))
    return bytes(out)


__all__ = ["COMBINING", "SPACING", "decode", "encode"]
