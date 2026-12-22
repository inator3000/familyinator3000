"""Text a value shown as one line can hold."""

from __future__ import annotations

import re
import unicodedata

# Whitespace holding a line break or a tab: one space in a value that is one line
# (a name, a title, a place). The run is matched whole and then looked at, so a long
# run of plain spaces is read once.
_SPACE_RUN = re.compile(r"\s+")
_BREAK = re.compile(r"[\t\n\v\f\r\x85\u2028\u2029]")


def one_line(text: str) -> str:
    """``text`` as one line: line breaks and tabs become a space, other control
    characters go. What backend-kit's single-line policy accepts."""

    if _BREAK.search(text):
        text = _SPACE_RUN.sub(lambda run: " " if _BREAK.search(run[0]) else run[0], text)
    return "".join(char for char in text if unicodedata.category(char) != "Cc")
