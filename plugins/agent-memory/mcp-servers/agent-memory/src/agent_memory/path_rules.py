"""File patterns on project memories, and the index file the hooks read them from.

A project memory can name the files it is a rule for with glob patterns relative to the
project root, such as `packages/**/*.ts`. The hooks show such a memory to the agent when it
reads or edits a matching file. Hooks run plain bash, so each pattern is stored in the
index as a POSIX extended regular expression, which bash matches with `[[ =~ ]]`.
"""

import re

MAX_PATTERNS = 20
MAX_PATTERN_LENGTH = 200

# Glob syntax: `*` matches within one path segment, `**` across segments, `?` one character
# other than `/`, and `{a,b}` either alternative. A pattern without a `/` matches the file
# name in any folder, as in .gitignore.
_UNSUPPORTED = re.compile(r"[\[\]\\\t\r\n]")
_ERE_SPECIAL = set(".^$+()|")


def check_patterns(patterns: list[str]) -> tuple[list[str], list[str]]:
    """The cleaned patterns and the reasons any are rejected."""
    cleaned, reasons = [], []
    for raw in patterns:
        pattern = raw.strip()
        while pattern.startswith("./"):
            pattern = pattern[2:]
        if not pattern:
            continue
        if pattern.startswith("/") or re.match(r"^[A-Za-z]:", pattern) or pattern.startswith("~"):
            reasons.append(f"Path pattern {raw!r} must be relative to the project root, not absolute.")
        elif ".." in pattern.split("/"):
            reasons.append(f"Path pattern {raw!r} must stay inside the project root (no '..').")
        elif _UNSUPPORTED.search(pattern):
            reasons.append(f"Path pattern {raw!r} uses unsupported characters ([, ], backslash, tab, or newline).")
        elif len(pattern) > MAX_PATTERN_LENGTH:
            reasons.append(f"Path pattern {raw!r} is longer than {MAX_PATTERN_LENGTH} characters.")
        elif _brace_error(pattern):
            reasons.append(f"Path pattern {raw!r} has unbalanced or nested braces.")
        elif pattern not in cleaned:
            cleaned.append(pattern)
    if len(cleaned) > MAX_PATTERNS:
        reasons.append(f"At most {MAX_PATTERNS} path patterns per memory.")
    return cleaned, reasons


def _brace_error(pattern: str) -> bool:
    depth = 0
    for ch in pattern:
        if ch == "{":
            depth += 1
            if depth > 1:
                return True
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return True
    return depth != 0


def glob_to_regex(pattern: str) -> str:
    """An anchored regular expression, valid both in Python and as a POSIX ERE, for a checked pattern."""
    if "/" not in pattern:
        pattern = "**/" + pattern
    out, i, in_braces = [], 0, False
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        elif pattern[i] in "{}":
            in_braces = pattern[i] == "{"
            out.append("(" if in_braces else ")")
            i += 1
        elif pattern[i] == "," and in_braces:
            out.append("|")
            i += 1
        elif pattern[i] in _ERE_SPECIAL:
            out.append("\\" + pattern[i])
            i += 1
        else:
            out.append(pattern[i])
            i += 1
    return "^" + "".join(out) + "$"


def one_line(text: str) -> str:
    """`text` with tabs and line breaks turned into spaces, for one field of the index."""
    return re.sub(r"[\t\r\n]+", " ", text).strip()
