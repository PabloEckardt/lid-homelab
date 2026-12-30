"""Which kind of review a walk gets, told from the paths that its card lets it change.

Design: docs/intent/work/review/review-design.md
"""
from . import rules
from .merge import in_scope, is_obeyed, overlaps

KINDS = ("light", "standard", "precise", "security", "own")
# The reviews that each kind asks for, in their order.
REVIEWS = {"light": ("final",), "standard": ("design", "tests", "code", "final"), "precise": ("design", "specs", "edges", "tests", "code", "final"),
           "security": ("design", "tests", "code", "hostile", "final"), "own": ()}
LAST = ("final", "whole")  # those of the model that the owner signed as `final`
FOUND = {"security": (rules.NETWORK, rules.SECRETS, rules.RIGHTS, rules.EXPOSURE, rules.ITSELF), "precise": (rules.STORAGE, rules.BACKUPS)}


# @spec WORK-REVIEW-010, WORK-REVIEW-011
def reviews_of(kind, others=()):
    """The names of the reviews that a walk of this kind gets; others: the kinds of the walks that it lands. Those after `final` are of the joined work, so
    one can be there twice."""
    if set(others) == {kind} == {"own"}:  # @spec WORK-WAYS-009
        return ()
    more = [review for review, of in (("edges", "precise"), ("hostile", "security")) if of in (kind, *others)]
    return (*REVIEWS[kind], *((*more, "whole") if others else ()))


# @spec WORK-REVIEW-001, WORK-REVIEW-002, WORK-REVIEW-003
def propose(card, lists, own=()):
    """(the kind, the path that decided it or None). lists: the repo's own, as the config has them; own: what decides about agents in this lab."""
    for kind, reasons in FOUND.items():
        for path in card["scope"]:
            if overlaps([path], lists[kind]) or kind == "security" and is_obeyed(path) or not is_document(path) and any(why in reasons for why, _ in rules.of_path(path, tuple(own))):
                return kind, path
    if lists.get("skill"):  # @spec WORK-WAYS-007
        return "own", None
    return ("light" if all(is_document(path) or lies_in(path, lists["light"]) for path in card["scope"]) else "standard"), None


def is_document(path):
    return path.lower().endswith(rules.DOCUMENTS)


def lies_in(path, entries):
    """Whether all that a scope's path covers is covered by one of these entries."""
    return path in entries or in_scope(path.removesuffix("/**") + "/", [e for e in entries if e.endswith("/**")])
