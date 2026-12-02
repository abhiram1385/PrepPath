"""Check the citations in a generated answer (our own code).

The answer cites passages as [1], [2] or [1, 3]. A citation is valid only if it
names a passage the model was given. Invalid ones are removed. An answer left
with no valid citation is not trusted and becomes a refusal.
"""

import re
from dataclasses import dataclass

from preppath.chat.prompt import NOT_IN_MATERIAL

MARK = re.compile(r"\[\s*(\d+(?:\s*,\s*\d+)*)\s*\]")


@dataclass
class Checked:
    text: str  # the answer with invalid citation marks removed
    cited: list[int]  # valid passage numbers, in order of first use
    removed: list[int]  # invalid numbers that were taken out
    refused: bool  # the model said the passages do not answer it, or cited nothing


def check(answer: str, passage_count: int) -> Checked:
    if NOT_IN_MATERIAL in answer:
        return Checked("", [], [], refused=True)
    cited, removed = [], []

    def keep_valid(match: re.Match) -> str:
        numbers = [int(n) for n in match.group(1).split(",")]
        good = [n for n in numbers if 1 <= n <= passage_count]
        removed.extend(n for n in numbers if n not in good)
        for n in good:
            if n not in cited:
                cited.append(n)
        return "".join(f"[{n}]" for n in good)

    text = MARK.sub(keep_valid, answer)
    text = re.sub(r"[ \t]+([.,;:])", r"\1", text).strip()
    return Checked(text, cited, removed, refused=not cited)
