"""Text a value shown as one line can hold."""

from __future__ import annotations

import re
import unicodedata

# A run of whitespace holding a line break or a tab: one space in a value
# that is one line (a name, a title, a place).
_BREAK_RUN = re.compile(r"\s*[\t\n\v\f\r\x85\u2028\u2029]\s*")


def one_line(text: str) -> str:
    """``text`` as one line: line breaks and tabs become a space, other control
    characters go. What backend-kit's single-line policy accepts."""

    joined = _BREAK_RUN.sub(" ", text)
    return "".join(char for char in joined if unicodedata.category(char) != "Cc")
