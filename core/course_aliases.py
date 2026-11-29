"""
Centralized Course Alias Mapping System

Maps course abbreviations, alternate names, capitalization variations, and common
typos cleanly against enrolled SQLite Course rows, plus supports custom DB aliases
via CourseAlias (`map_course_alias`).
"""
from __future__ import annotations

import difflib
import re
from typing import Dict, List, Optional, Set, Tuple

from sqlalchemy.orm import Session

from database.models import Course, CourseAlias


# Each equivalence group maps abbreviations/common course titles <-> canonical names
_ALIAS_GROUPS: List[Set[str]] = [
    {"py", "python", "python programming", "python prog", "pyprog"},
    {"dsa", "ds", "data structures", "data structures and algorithms", "data structures & algorithms"},
    {"os", "operating system", "operating systems", "op sys"},
    {"se", "software engineering", "software engg", "swe"},
    {"stat", "stats", "statistics", "probability and statistics", "prob & stats", "prob and stats"},
    {"rm", "research methodology", "research methodolgy", "research methods"},
    {"cpcg", "c programming", "computer graphics", "c programming and computer graphics"},
    {"dbms", "database", "databases", "database management", "database management systems"},
    {"cn", "computer networks", "networks", "networking"},
    {"ai", "artificial intelligence"},
    {"ml", "machine learning"},
]


def _normalize(text: str) -> str:
    s = (text or "").strip().lower()
    s = s.replace("&", " and ")
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _expand_alias_forms(norm_text: str) -> Set[str]:
    forms: Set[str] = {norm_text} if norm_text else set()
    for grp in _ALIAS_GROUPS:
        if norm_text in grp:
            forms |= grp
    return forms


def get_custom_aliases(db: Session) -> Dict[str, int]:
    """Returns mapping of normalized alias -> course_id stored in SQLite."""
    try:
        rows = db.query(CourseAlias).all()
        return {_normalize(r.alias): r.course_id for r in rows if r.alias}
    except Exception:
        return {}


def add_course_alias(db: Session, course_id: int, alias: str) -> CourseAlias:
    """Persists a normalized custom alias for a course."""
    norm = _normalize(alias)
    if not norm:
        raise ValueError("Alias cannot be empty.")
    existing = db.query(CourseAlias).filter(CourseAlias.alias == norm).first()
    if existing:
        existing.course_id = course_id
        db.commit()
        db.refresh(existing)
        return existing
    row = CourseAlias(course_id=course_id, alias=norm)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def resolve_course_alias(
    query: Optional[str],
    courses: List[Course],
    db: Optional[Session] = None,
) -> Tuple[Optional[Course], List[Course]]:
    """
    Resolves a course mention/abbreviation/name against enrolled Course records.

    Resolution priority:
      1. Custom SQLite CourseAlias exact match
      2. Exact normalized Course.name match
      3. Built-in equivalence group match (e.g. PY <-> Python <-> Python Programming)
      4. Exact acronym or whole-word token match
      5. High-confidence fuzzy match (SequenceMatcher >= 0.84, handles minor spelling diffs)

    Returns:
        (matched_course_or_None, ambiguous_or_matching_candidates)
    """
    if not query or not courses:
        return None, []

    q_norm = _normalize(query)
    if not q_norm:
        return None, []

    course_by_id = {c.id: c for c in courses}

    # 1. Custom SQLite aliases
    if db is not None:
        custom_map = get_custom_aliases(db)
        if q_norm in custom_map and custom_map[q_norm] in course_by_id:
            c = course_by_id[custom_map[q_norm]]
            return c, [c]

    # 2. Exact normalized Course.name match
    for c in courses:
        if _normalize(c.name) == q_norm:
            return c, [c]

    # 3. Built-in alias group equivalence match
    q_forms = _expand_alias_forms(q_norm)
    group_matches: List[Course] = []
    for c in courses:
        c_norm = _normalize(c.name)
        c_forms = _expand_alias_forms(c_norm)
        if q_forms & c_forms:
            group_matches.append(c)

    if len(group_matches) == 1:
        return group_matches[0], group_matches
    if len(group_matches) > 1:
        return None, group_matches

    # 4. Acronym / substring / token match
    token_matches: List[Course] = []
    q_words = set(q_norm.split())
    for c in courses:
        c_norm = _normalize(c.name)
        c_words = c_norm.split()
        acronym = "".join(w[0] for w in c_words if w)
        if (
            q_norm == acronym
            or (len(q_norm) >= 3 and (q_norm in c_norm or c_norm in q_norm))
            or (q_words & set(c_words) and len(max(q_words & set(c_words), key=len)) >= 4)
        ):
            token_matches.append(c)

    if len(token_matches) == 1:
        return token_matches[0], token_matches
    if len(token_matches) > 1:
        return None, token_matches

    # 5. Fuzzy spelling tolerance (e.g., "Research Methodolgy" vs "Research Methodology")
    best_score = 0.0
    fuzzy_matches: List[Course] = []
    for c in courses:
        ratio = difflib.SequenceMatcher(None, q_norm, _normalize(c.name)).ratio()
        if ratio >= 0.84:
            if ratio > best_score + 0.02:
                best_score = ratio
                fuzzy_matches = [c]
            elif abs(ratio - best_score) <= 0.02:
                fuzzy_matches.append(c)

    if len(fuzzy_matches) == 1:
        return fuzzy_matches[0], fuzzy_matches
    if len(fuzzy_matches) > 1:
        return None, fuzzy_matches

    return None, []


def get_course_aliases_summary(courses: List[Course], db: Optional[Session] = None) -> Dict[str, List[str]]:
    """Builds a compact map of enrolled course -> known aliases for AI context grounding."""
    custom_rev: Dict[int, List[str]] = {}
    if db is not None:
        for al_str, cid in get_custom_aliases(db).items():
            custom_rev.setdefault(cid, []).append(al_str)

    out: Dict[str, List[str]] = {}
    for c in courses:
        c_norm = _normalize(c.name)
        forms = sorted(_expand_alias_forms(c_norm) | set(custom_rev.get(c.id, [])))
        out[c.name] = [f for f in forms if f != c_norm]
    return out
