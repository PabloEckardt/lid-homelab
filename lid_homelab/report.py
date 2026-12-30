"""The page that a walk leaves in the repo about how it was done, and whether it is in its form.

Design: docs/intent/work/review/review-design.md, "The report"
"""
import collections
import re

from .merge import plain
from .record import text_problem

MOST = 32 * 1024
HEAD = ("review", "model", "found", "mended")
PARTS = ("What changed", "Reviews", "Tried", "Decided", "Left", "Not checked")
HOW = "`reviews.md` of the skill walk shows how it is written"


def path_of(epic, walk):
    return f"docs/walks/{epic}/{walk}.md"


def parts_of(text):
    """[(heading, what stands below it)], first of all with the heading "" what is above the first one. A heading inside a fenced block is none."""
    found, fence = [("", [])], ""
    for line in text.splitlines():
        if fence:
            fence = "" if re.fullmatch(rf"\s*{fence[0]}{{{len(fence)},}}\s*", line) else fence
        elif opens := re.match(r"\s*(`{3,}(?=[^`]*$)|~{3,})", line):
            fence = opens[1]
        if not fence and (head := re.fullmatch(r"## +(.*?)\s*", line)):
            found.append((head[1], []))
        else:
            found[-1][1].append(line)
    return [(head, "\n".join(lines).strip()) for head, lines in found]


def cells(line):
    return tuple(cell.strip() for cell in re.split(r"(?<!\\)\|", line.strip().strip("|")))


def table_of(text):
    """(the rows (review, model, found, mended) of the first table in a text that has these headings, all else that it says)"""
    lines = text.splitlines()
    first = next((n for n, line in enumerate(lines[:-1]) if line.strip().startswith("|") and tuple(map(str.lower, cells(line))) == HEAD
                  and re.fullmatch(r"\|(\s*:?-+:?\s*\|){3}\s*:?-+:?\s*\|?", lines[n + 1].strip())), None)
    if first is None:
        return [], text
    last = next((n for n in range(first, len(lines)) if not lines[n].strip().startswith("|")), len(lines))
    rows, other = [], lines[:first]
    for line in lines[first + 2:last]:
        if len(row := cells(line)) == 4:
            rows.append(row)
        else:
            other.append(line)
    return rows, "\n".join(other + lines[last:]).strip()


def text_in(lab, tree, path):
    """What a file in a tree says; None where there is no such file, and False where it is too much or no text."""
    listed = lab.git("ls-tree", "-z", "-l", tree, "--", path)[1].decode(errors="replace").split()
    if not listed or listed[0] not in ("100644", "100755"):
        return None
    if int(listed[3]) > MOST:
        return False
    try:
        return lab.git("cat-file", "blob", listed[2])[1].decode()
    except UnicodeDecodeError:
        return False


# @spec WORK-PAGE-082
def shown(lab, tree, epic, walk):
    """A walk's report as the page has it: {path, parts: [[heading, text]], reviews: the table's rows}, or None where the tree has none that can be read.
    Between them, the parts and the rows have all that the report says."""
    text = text_in(lab, tree, path_of(epic, walk))
    if not text:
        return None
    parts, reviews = [], []
    for head, said in parts_of(re.sub(r"\A\s*# +", "", text)):
        if head == "Reviews" and not reviews:
            reviews, said = table_of(said)
            parts.append((head, said))
        elif head or said:
            parts.append((head, said))
    return {"path": path_of(epic, walk), "parts": parts, "reviews": reviews}


def blob(lab, tree, path):
    """What git knows a file in a tree by, or None where there is none."""
    return lab.git("ls-tree", "-z", tree, "--", path)[1].decode(errors="replace").partition("\t")[0] or None


# @spec WORK-REVIEW-014, WORK-REVIEW-015
def left_as_it_was(lab, tree, epic, walk, commit, returned, others):
    """Reasons to return work for a report that stands still or does not. returned: the commits that were returned since the walk began; others: {the name
    of a walk whose work is gathered: the commit in which it was}, whose reports stay as they are there."""
    path, found = path_of(epic, walk), []
    for before in returned:
        if (not lab.git("merge-base", "--is-ancestor", before, commit, ok=(0, 1, 128))[0] and blob(lab, before, path) == blob(lab, commit, path)
                and lab.git("diff-tree", "-r", "--name-only", before, commit)[1]):
            found.append(f"{path}: the work has changed since it was returned, and its report has not. Have the change looked at, and say there what came back and what you did")
            break
    for other, gathered in others.items():
        if blob(lab, tree, path_of(epic, other)) != blob(lab, gathered, path_of(epic, other)):
            found.append(f"{path_of(epic, other)} is the word of {other} and stays as it was gathered: git checkout {gathered} -- {path_of(epic, other)}")
    return found


# @spec WORK-REVIEW-012
def problems_of(lab, tree, epic, walk, reviews, plants):
    """What is wrong with the report of a walk's work, as reasons to return it. reviews: the names of those that it has to tell of, one twice where it was
    made twice, or none where
    any review will do; plants: whether it has to say which fault was planted."""
    path = path_of(epic, walk)
    text = text_in(lab, tree, path)
    if text is None:
        return [f"the walk's report is missing: {path}", HOW]
    if why := "is not a text of at most 32 KiB" if text is False else text_problem(re.sub(r"(?m)^[ \t]*\|.*", lambda row: re.sub(r"[ \t]+", " ", row[0]), text)):  # blanks line up a table
        return [f"{path} {why}", HOW]
    parts, found = parts_of(text)[1:], []
    if tuple(head for head, _ in parts) != PARTS:
        found.append(f"its headings have to be {', '.join(f'`## {part}`' for part in PARTS)}, each once and in this order")
    said = dict(reversed(parts))
    if empty := [part for part in PARTS if part in said and not said[part]]:
        found.append(f"nothing stands below {', '.join(f'`## {part}`' for part in empty)}")
    rows, other = table_of(said.get("Reviews", ""))
    if missing := [*(collections.Counter(reviews) - collections.Counter(row[0].strip("`").lower() for row in rows if all(row))).elements(),
                   *([] if reviews or any(map(all, rows)) else ["at least one review"])]:
        odd = " One of its rows has not four cells; a `|` within a cell is written `\\|`." if any(line.strip().startswith("|") for line in other.splitlines()) else ""
        found.append(f"the table below `## Reviews` has no whole row for {', '.join(missing)}" + (f", or not as many as were asked for.{odd}" if odd or len(set(reviews)) < len(reviews) else "") if rows else
                     "below `## Reviews` has to stand a table that begins with the lines `| Review | Model | Found | Mended |` and `|---|---|---|---|`, "
                     f"with a row for {', '.join(missing)}")
    if plants and not re.search(r"^[-*\s]*Planted: *\S", said.get("Tried", ""), re.M):
        found.append("below `## Tried` no line begins with `Planted:` and says which fault was planted and what noticed it, or why none could be")
    return [f"{path}: {plain(one, 600)}" for one in found] + ([HOW] if found else [])
