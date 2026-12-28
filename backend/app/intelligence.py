import re
from typing import Callable, List, Optional, Tuple

from .schemas import (
    AcceptanceRecommendation,
    AcceptanceRiskSolution,
    ClarityFactor,
    ClarityScore,
    ClarificationQuestion,
    ComplexityIndicators,
    ConflictItem,
    DeliverableItem,
    FeasibilityAnalysis,
    IdentifiedRisk,
    MissingDependencyItem,
    ProjectBrief,
    RequirementItem,
    RiskBreakdownItem,
)

WORD_NUMBER_TO_INT = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "twenty-four": 24,
    "forty-eight": 48,
    "seventy-two": 72,
}

GENERIC_ONLY_PRODUCTS = {
    "website",
    "web site",
    "site",
    "app",
    "application",
    "software",
    "system",
    "platform",
    "tool",
    "project",
    "solution",
    "product",
}

NON_PRODUCT_DELIVERABLE_TERMS = {
    "account",
    "user account",
    "log in",
    "login",
    "sign in",
    "sign up",
    "signup",
    "required features",
    "features",
    "website completed",
    "project completed",
    "app completed",
    "work completed",
    "cost estimate",
    "pricing estimate",
    "design",
    "layout",
    "loading",
}

FLEXIBLE_BUDGET_RE = re.compile(
    r"\b(?:"
    r"(?:flexible|open|negotiable|rough|tentative|approx(?:imate)?|uncertain|undecided)\s+(?:project\s+)?budget|"
    r"budget\s+(?:is|remains|can\s+be|will\s+be|seems)?\s*(?:flexible|open|negotiable|tbd|tbc|to\s+be\s+(?:confirmed|decided|determined)|unclear|not\s+fixed)|"
    r"cheap|low[- ]budget|low[- ]cost|affordable|cost[- ]effective|tight\s+budget|budget[- ]friendly|reasonable\s+price"
    r")\b",
    flags=re.IGNORECASE,
)

NON_PROJECT_BUDGET_CONTEXT_RE = re.compile(
    r"\b(?:"
    r"shipping(?:\s+(?:fee|over|rate|cost))?|delivery\s+(?:fee|charge|over)|free\s+(?:shipping|delivery)\s+over|"
    r"order\s+(?:value|minimum|total|above|over)|average\s+order|cart\s+(?:total|value)|"
    r"per\s+(?!project\b|engagement\b|milestone\b|phase\b)[a-z]{2,24}|"
    r"(?:product|item|unit|ticket|plan|subscription|tier|membership|registration|late|overdue|replacement)\s+(?:price|fee|charge|fine)|"
    r"surcharge|copay|co[- ]pay|fare|toll|tariff|deposit|caution|dues|"
    r"overdue|late\s+(?:fee|charge|fine)|currently\s+(?:spends?|pays?|charges?|costs?)|"
    r"(?:hosting|domain|server|cloud|sms|email|api)\s+(?:cost|spend|fee|charge)|"
    r"coupon|discount|promo|rebate|cashback|fine|fines|penalty|penalties|salary|tuition|commission|tax|"
    r"revenue|gmv|arr|mrr|annual\s+sales|monthly\s+sales|worth\s+of|"
    r"used\s+to\s+estimate|illustrative|for\s+example|sample\s+budget|sample\s+cost"
    r")\b",
    flags=re.IGNORECASE,
)

UNIT_RATE_SUFFIX_RE = re.compile(
    r"^\s*(?:\([^)]{1,24}\)\s*)?(?:/\s*(?:day|wk|week|mo|month|yr|year|hr|hour|visit|trip|mile|km|book|copy|user|seat|item|student|patient|page|order|delivery|shipment|tx)\b|"
    r"per\s+(?!project\b|engagement\b|milestone\b|phase\b)[a-z]{2,24}\b)",
    flags=re.IGNORECASE,
)

UNAPPROVED_OR_TENTATIVE_BUDGET_RE = re.compile(
    r"\b(?:"
    r"not\s+(?:yet\s+)?(?:finalized|finalised|approved|confirmed|fixed|decided)|"
    r"unapproved|unconfirmed|tentative|assumption|assumed|assume\b|"
    r"could\s+be|might\s+be|may\s+be|placeholder|ballpark|rough|preliminary|indicative|illustrative|"
    r"subject\s+to\s+approval|if\s+approved|reference\s+only|used\s+to\s+estimate|"
    r"tbd|tbc|to\s+be\s+(?:confirmed|decided|approved|finalized|finalised)"
    r")\b",
    flags=re.IGNORECASE,
)

EXPLICIT_BUDGET_FRAME_RE = re.compile(
    r"\b(?:"
    r"(?:project\s+|total\s+|development\s+|build\s+|initial\s+|estimated\s+)?budget|"
    r"(?:project|total|development|build)\s+cost|cost\s+(?:cap|ceiling|limit)|"
    r"max(?:imum)?\s+spend|spend\s+cap|funding|allocated|allocation|"
    r"fixed[- ]price|target\s+price"
    r")\b",
    flags=re.IGNORECASE,
)

_SOFT_WRAP_HEADING_OR_LABEL_RE = re.compile(
    r"^(?:[-*•●▪◦]|\d+(?:\.\d+)*[.)]|#{1,6}\s+\S|table\s+\d|section\s+\d|\|)",
    flags=re.IGNORECASE,
)
_SOFT_WRAP_INLINE_KV_RE = re.compile(
    r"^[A-Za-z][A-Za-z\s/&]{1,36}(?::\s*|\s+-\s+)(?:\S.*)?$"
)
_ABBREV_LINE_END_RE = re.compile(
    r"(?:\b(?:e\.g|i\.e|etc|vs|rs|mr|ms|mrs|dr|prof|fig|no|approx)\.|[,;\-(])$",
    flags=re.IGNORECASE,
)


def unwrap_soft_line_wraps(raw_text: str) -> str:
    """
    Rejoin soft-wrapped PDF prose lines separated by a single newline while preserving
    paragraph breaks, headings, list items, table rows, and Key: Value labels.
    """
    lines = (raw_text or "").splitlines()
    out: List[str] = []
    for raw_ln in lines:
        st = raw_ln.strip()
        if not st:
            out.append("")
            continue
        if not out or not out[-1].strip():
            out.append(st)
            continue

        prev = out[-1].strip()
        prev_norm = re.sub(r"^(?:#{1,6}\s*|\d+(?:\.\d+)*[.)]\s*)", "", prev).rstrip(" :.-").lower()
        curr_norm = re.sub(r"^(?:#{1,6}\s*|\d+(?:\.\d+)*[.)]\s*)", "", st).rstrip(" :.-").lower()

        is_prev_structural = (
            bool(_SOFT_WRAP_HEADING_OR_LABEL_RE.match(prev)) and prev.endswith(":")
            or (len(prev) <= 80 and (prev_norm in _BLOCK_STOP_HEADINGS or prev_norm in _ACTIVE_SECTION_HEADINGS))
            or prev.endswith(":")
            or bool(METADATA_ONLY_LINE_RE.match(prev))
            or "|" in prev
        )
        is_curr_structural = (
            bool(_SOFT_WRAP_HEADING_OR_LABEL_RE.match(st))
            or (len(st) <= 80 and (curr_norm in _BLOCK_STOP_HEADINGS or curr_norm in _ACTIVE_SECTION_HEADINGS))
            or bool(METADATA_ONLY_LINE_RE.match(st))
            or bool(_INLINE_ACTIVE_KEY_RE.match(st))
            or bool(_SOFT_WRAP_INLINE_KV_RE.match(st))
            or "|" in st
        )
        prev_ends_sentence = (
            prev.endswith((".", "!", "?", ":"))
            and not _ABBREV_LINE_END_RE.search(prev)
        )

        if not is_prev_structural and not is_curr_structural and not prev_ends_sentence:
            if prev.endswith("-") and len(prev) >= 2 and prev[-2].isalpha() and st[0].islower():
                out[-1] = prev[:-1] + st
            else:
                out[-1] = f"{prev} {st}"
        else:
            out.append(st)
    return "\n".join(out)


def _extract_immediate_clause(text: str, start: int, end: int) -> Tuple[str, str, str]:
    """Return (clause_prefix, clause_suffix, full_clause) bounded by sentence/line delimiters."""
    s = text or ""
    clause_start = start
    while clause_start > 0:
        ch = s[clause_start - 1]
        if ch in "\n;?!":
            break
        if ch == "." and not (
            clause_start - 2 >= 0
            and s[clause_start - 2].isdigit()
            and clause_start < len(s)
            and s[clause_start].isdigit()
        ):
            if s[max(0, clause_start - 3) : clause_start].lower() != "rs.":
                break
        clause_start -= 1

    clause_end = end
    while clause_end < len(s):
        ch = s[clause_end]
        if ch in "\n;?!":
            break
        if ch == "." and not (
            clause_end - 1 >= 0
            and s[clause_end - 1].isdigit()
            and clause_end + 1 < len(s)
            and s[clause_end + 1].isdigit()
        ):
            break
        clause_end += 1

    return s[clause_start:start], s[end:clause_end], s[clause_start:clause_end]

DELIVERABLE_QUALITY_GENERIC_RE = re.compile(
    r"^(?:website|web\s+site|site|app|application|software|system|platform|tool|project|"
    r"solution|product|design|layout|account|log\s*in|login|cost\s+estimate|"
    r"(?:website|project|app)\s+completed)$",
    flags=re.IGNORECASE,
)


def _normalize_deliv_key(title: str) -> str:
    tokens = re.findall(r"[a-z0-9]+", (title or "").lower())
    return " ".join(tokens)


def extract_explicit_project_budget(text: str) -> Optional[Tuple[str, float]]:
    """
    Extract an explicit numeric project budget (e.g. 'budget $6,000', '$200 budget', 'INR 50,000 budget')
    while requiring budget framing and rejecting flexible/TBD/unapproved budgets, unit rates, fines, and sub-$25 amounts.
    Returns (verbatim_evidence, approx_usd) or None.
    """
    scan_text = unwrap_soft_line_wraps(text or "")
    pattern = re.compile(
        r"(?:(?:project\s+)?budget\s*(?:is|of|around|approx(?:imately)?|under|max(?:imum)?|:)?\s*)?"
        r"(?:([$€£])\s*(\d[\d,]*(?:\.\d+)?)\s*([kKmM])?|"
        r"(₹|INR|Rs\.?)\s*(\d[\d,]*(?:\.\d+)?)\s*([kKmM])?|"
        r"\b(USD|EUR|GBP)\s*(\d[\d,]*(?:\.\d+)?)\s*([kKmM])?)"
        r"(?:\s+(?:fixed\s+)?budget)?",
        flags=re.IGNORECASE,
    )
    for m in pattern.finditer(scan_text):
        evidence = m.group(0).strip()
        prefix, suffix, clause_text = _extract_immediate_clause(scan_text, m.start(), m.end())

        # Reject unit-rate or recurring operational costs immediately (e.g. 'Rs. 5 per day', 'Rs. 500/month')
        if UNIT_RATE_SUFFIX_RE.search(suffix):
            continue

        # Ignore an unrelated section label prefix before ':' unless the label itself explicitly denotes budget
        if ":" in prefix:
            label_part, clause_after_label = prefix.split(":", 1)
            label_is_budget = bool(re.search(r"^(?:project\s+|total\s+|estimated\s+)?budget\b", label_part.strip(), flags=re.I))
        else:
            label_is_budget = False
            clause_after_label = prefix

        has_explicit_budget_word = label_is_budget or bool(
            EXPLICIT_BUDGET_FRAME_RE.search(f"{clause_after_label} {evidence} {suffix[:45]}")
        )
        # Never treat an uncontextualized currency number inside prose/examples/fines as project budget
        if not has_explicit_budget_word:
            continue
        # Never convert a flexible, unapproved, hypothetical, assumption, or TBD budget mention into a confirmed fixed budget
        if FLEXIBLE_BUDGET_RE.search(prefix) and not re.search(r"\bunder\b|\bcap\b|\bfixed\b", prefix, flags=re.I):
            continue
        if UNAPPROVED_OR_TENTATIVE_BUDGET_RE.search(clause_text):
            continue
        if re.match(r"^\s*(?:to\s+be\s+confirmed|tbd|tbc|flexible|approx(?:imate(?:ly)?)?)\b", suffix, flags=re.I):
            continue
        # Reject unrelated pricing/shipping/fine/operational spend figures unless explicitly framed as the project budget
        if NON_PROJECT_BUDGET_CONTEXT_RE.search(clause_text) and not re.search(
            r"\b(?:project\s+|total\s+|development\s+)?budget\s*(?:is|of|capped\s+at|:|=)?\s*$",
            clause_after_label,
            flags=re.I,
        ):
            continue
        # If text explicitly states "cost estimate" without saying project budget/cap, do not treat as budget constraint
        if re.search(r"\bcost\s+estimate\b", prefix, flags=re.I) and not label_is_budget and "budget" not in clause_after_label.lower():
            continue

        val_usd: Optional[float] = None
        if m.group(2):
            val = float(m.group(2).replace(",", ""))
            mult = m.group(3)
            if mult and mult.lower() == "k":
                val *= 1000
            elif mult and mult.lower() == "m":
                val *= 1_000_000
            val_usd = val
        elif m.group(5):
            val = float(m.group(5).replace(",", ""))
            mult = m.group(6)
            if mult and mult.lower() == "k":
                val *= 1000
            elif mult and mult.lower() == "m":
                val *= 1_000_000
            val_usd = val / 83.0
        elif m.group(8):
            val = float(m.group(8).replace(",", ""))
            mult = m.group(9)
            if mult and mult.lower() == "k":
                val *= 1000
            elif mult and mult.lower() == "m":
                val *= 1_000_000
            val_usd = val

        # Reject implausible micro-amounts (< $25 USD equivalent, e.g. Rs. 9 fines/fees) as software project budgets
        if val_usd is None or val_usd < 25.0:
            continue
        return evidence, val_usd
    return None

METADATA_ONLY_LINE_RE = re.compile(
    r"^\s*(?:[-*•]\s*)?(?:"
    r"(?:"
    r"author|authors|prepared\s+by|submitted\s+by|created\s+by|written\s+by|developed\s+by|done\s+by|"
    r"team(?:\s+(?:members?|name|details))?|project\s+team|group\s+members?|members?|developers?|contributors?|"
    r"(?:name\s+of\s+(?:the\s+)?)?students?|student\s+(?:name|details|id)|candidate\s+name|"
    r"roll\s*(?:no\.?|number)|reg(?:ister|istration)?\.?\s*(?:no\.?|number|#)|"
    r"enrol(?:l)?ment\s*(?:no\.?|number)|usn|hall\s+ticket|employee\s+id|member\s+id|"
    r"batch|semester|branch|course|program|degree|academic\s+(?:year|session|details)|"
    r"(?:project\s+|internal\s+|external\s+)?guide|guided\s+by|under\s+the\s+guidance\s+of|"
    r"mentor(?:ed\s+by)?|supervisor|supervised\s+by|advisor|faculty|instructor|reviewer|"
    r"institution|college(?:\s+name)?|university|school|department(?:\s+name)?|dept\.?|institute(?:\s+name)?|"
    r"organization|company|client(?:\s+name)?|contact(?:\s+details?)?|email|phone|"
    r"(?:document\s+|submission\s+)?date|date\s+of\s+submission|submitted\s+on|created\s+on|"
    r"(?:doc(?:ument)?\s+)?version|doc(?:ument)?\s+id|ref(?:erence)?(?:\s+(?:id|no))?|confidentiality"
    r")\s*[:\-]\s*.+"
    r"|(?:prepared|submitted|created|written|developed|done|guided|mentored|supervised)\s+by\s+.+"
    r"|under\s+the\s+guidance\s+of\s+.+"
    r"|(?:department|dept\.?)\s+of\s+[a-z][^\n]+"
    r")$",
    flags=re.IGNORECASE | re.MULTILINE,
)

OUT_OF_SCOPE_SECTION_RE = re.compile(
    r"\b(?:out\s+of\s+scope|not\s+included|not\s+in\s+scope|excluded(?:\s+features?)?|exclusions?|non[- ]scope)\s*[:\-]\s*[^\n]+",
    flags=re.IGNORECASE,
)

FUTURE_OR_OPTIONAL_LINE_RE = re.compile(
    r"\b(?:future\s+(?:scope|phase|phases|enhancements?|improvements?|plans?|updates?)|phase\s*(?:2|ii|two)|"
    r"version\s*(?:2|two)|v2\b|later\s+phase|post[- ]launch|optional(?:\s+(?:features?|scope|requirements?))?|"
    r"nice[- ]to[- ]have|bonus\s+features?)\s*[:\-]\s*[^\n]+",
    flags=re.IGNORECASE,
)

_BLOCK_STOP_HEADINGS = {
    "out of scope": "out_of_scope",
    "not in scope": "out_of_scope",
    "not included": "out_of_scope",
    "excluded": "out_of_scope",
    "excluded features": "out_of_scope",
    "exclusions": "out_of_scope",
    "non scope": "out_of_scope",
    "future scope": "future",
    "future phase": "future",
    "future phases": "future",
    "future enhancements": "future",
    "future improvements": "future",
    "future plans": "future",
    "future updates": "future",
    "phase 2": "future",
    "phase ii": "future",
    "version 2": "future",
    "v2": "future",
    "roadmap": "future",
    "post launch": "future",
    "optional": "optional",
    "optional features": "optional",
    "optional scope": "optional",
    "optional requirements": "optional",
    "nice to have": "optional",
    "bonus features": "optional",
    "suggested features": "optional",
    "recommended features": "optional",
    "recommendations": "optional",
    "recommendation": "optional",
    "database recommendation": "optional",
    "technical recommendation": "optional",
    "technical recommendations": "optional",
    "architecture recommendation": "optional",
    "suggested architecture": "optional",
    "suggested stack": "optional",
    "recommended stack": "optional",
    "recommended technology": "optional",
    "estimation notes": "non_scope",
    "cost estimation": "non_scope",
    "budget assumptions": "non_scope",
    "budget assumption": "non_scope",
    "cost assumptions": "non_scope",
    "instructions": "non_scope",
    "document instructions": "non_scope",
    "guidelines": "non_scope",
    "submission guidelines": "non_scope",
    "sample": "non_scope",
    "sample request": "non_scope",
    "sample description": "non_scope",
    "example": "non_scope",
    "examples": "non_scope",
    "unresolved questions": "non_scope",
    "open questions": "non_scope",
    "clarification questions": "non_scope",
    "questions": "non_scope",
    "assumptions": "non_scope",
    "notes": "non_scope",
    "references": "non_scope",
    "appendix": "non_scope",
    "team": "metadata",
    "team members": "metadata",
    "project team": "metadata",
    "student details": "metadata",
    "academic details": "metadata",
    "submitted by": "metadata",
    "prepared by": "metadata",
    "guided by": "metadata",
    "problem statement": "problem_statement",
    "problem": "problem_statement",
    "problems": "problem_statement",
    "current problem": "problem_statement",
    "current issues": "problem_statement",
    "current system": "problem_statement",
    "existing system": "problem_statement",
    "existing challenges": "problem_statement",
    "pain points": "problem_statement",
    "challenges": "problem_statement",
}

_ACTIVE_SECTION_HEADINGS = {
    "overview", "project overview", "executive summary", "summary", "introduction",
    "background", "project description", "project details",
    "proposed solution", "proposed system",
    "proposed technology options", "proposed technology options not yet approved",
    "proposed tech stack", "technology options", "tech options",
    "suggested technologies", "recommended technologies", "candidate technologies",
    "scope", "in scope", "project scope", "core scope", "current scope", "phase 1", "mvp",
    "scope and functional requirements", "scope functional requirements",
    "functional and non functional requirements", "functional non functional requirements",
    "functional requirements", "functional requirement", "required features",
    "requested features", "feature list", "key features", "core features",
    "core requirements", "system requirements", "business requirements", "user requirements",
    "deliverables", "expected deliverables", "deliverables list",
    "objectives", "project objectives", "goals", "expectations", "design expectations",
    "non functional requirements", "quality attributes",
    "technical specifications", "technical specs", "technical requirements",
    "tech stack", "technology stack", "technologies used", "tools and technologies",
    "user roles", "roles", "target audience", "constraints", "timeline", "budget",
    "budget and timeline", "timeline and budget", "deployment", "acceptance criteria",
}

_EXPLICIT_EXCLUSION_CLAUSE_RE = re.compile(
    r"(?:"
    r"\b(?:no|without|exclude|excluding|skip|omit|do\s+not\s+(?:include|add|build|implement|need)|don'?t\s+(?:include|add|build|need))\s+"
    r"(?:a\s+|an\s+|any\s+|native\s+)?(?:(?!\b(?:while|but|although|though|however|yet|except|with)\b)[^.!?\n;,]){2,85}"
    r"|\b[^.!?\n;,]{2,70}\s+(?:is|are)\s+(?:out\s+of\s+scope|not\s+(?:included|required|needed|needed\s+for\s+(?:v1|phase\s*1|mvp))|excluded)"
    r")",
    flags=re.IGNORECASE,
)

_INLINE_FUTURE_OR_OPTIONAL_SENTENCE_RE = re.compile(
    r"\b(?:in\s+(?:phase\s*2|v2|version\s*2|the\s+future|later\s+phases?|future\s+updates?)|"
    r"for\s+(?:phase\s*2|version\s*2|future\s+release)|later\s+(?:we\s+may|phases?\s+(?:can|will|may))|"
    r"optionally|maybe|perhaps|if\s+possible|nice\s+to\s+have)\b[^.!?\n]*",
    flags=re.IGNORECASE,
)


def _norm_sec_heading(raw_line: str) -> str:
    cleaned = re.sub(r"^(?:#{1,6}\s*|\d+(?:\.\d+)*[.)]\s*|section\s+\d+\s*[:.\-]?\s*)", "", (raw_line or "").strip(), flags=re.I)
    cleaned = cleaned.rstrip(" :.-")
    return re.sub(r"[^a-z0-9]+", " ", cleaned.lower()).strip()


_INLINE_ACTIVE_KEY_RE = re.compile(
    r"^(?:[-*•]\s*)?(?:timeline|deadline|budget|deliverables?|overview|project\s+overview|scope|in\s+scope|"
    r"tech(?:nical)?\s+(?:stack|requirements|specs?)|technologies(?:\s+used)?|user\s+roles?|roles?|constraints?|responsibilities)\s*[:\-]\s+\S",
    flags=re.IGNORECASE,
)


def extract_scope_partitions(text: str) -> Tuple[str, str, str]:
    """
    Partition raw input into:
      1) current_scope_text (active current-version requirements & context)
      2) excluded_text (explicit out-of-scope sections/lines & negative exclusions)
      3) future_or_optional_text (Phase 2 / future / optional / nice-to-have scope)
    Reused across intelligence, dependency detection, feasibility, and missing checks.
    """
    current_lines: List[str] = []
    excluded_parts: List[str] = []
    future_optional_parts: List[str] = []

    section_state = "active"
    saw_blank = False

    for raw_ln in unwrap_soft_line_wraps(text or "").splitlines():
        st = raw_ln.strip()
        if not st:
            if section_state != "active":
                saw_blank = True
            current_lines.append("")
            continue

        if METADATA_ONLY_LINE_RE.match(st):
            continue

        norm_h = _norm_sec_heading(st)
        is_short_heading = len(st) <= 80 and (
            norm_h in _BLOCK_STOP_HEADINGS
            or norm_h in _ACTIVE_SECTION_HEADINGS
            or bool(re.match(r"^#{1,6}\s+\S", st))
            or st.endswith(":")
        )
        if is_short_heading and norm_h in _BLOCK_STOP_HEADINGS:
            section_state = _BLOCK_STOP_HEADINGS[norm_h]
            saw_blank = False
            continue
        is_generic_active_heading = (
            is_short_heading
            and (
                norm_h in _ACTIVE_SECTION_HEADINGS
                or any(
                    kw in norm_h
                    for kw in (
                        "scope",
                        "functional",
                        "requirement",
                        "feature",
                        "deliverable",
                        "objective",
                        "overview",
                        "solution",
                        "role",
                        "timeline",
                        "budget",
                        "constraint",
                        "architecture",
                        "technical",
                        "technology",
                    )
                )
            )
            and not any(neg in norm_h for neg in ("out of scope", "excluded", "exclusion", "future", "phase 2", "optional", "assumption"))
        )
        if is_generic_active_heading:
            section_state = "active"
            saw_blank = False
            current_lines.append(raw_ln)
            continue

        if section_state != "active":
            is_bullet_or_short = bool(re.match(r"^(?:[-*•]|\d+[.)])\s+", st)) or len(st.split()) <= 6
            if _INLINE_ACTIVE_KEY_RE.match(st) or (saw_blank and not is_bullet_or_short):
                section_state = "active"
                saw_blank = False
            else:
                if section_state == "out_of_scope":
                    excluded_parts.append(st)
                elif section_state in ("future", "optional"):
                    future_optional_parts.append(st)
                continue

        # Handle inline labeled Out-of-Scope / Future / Optional directives on single lines
        line_working = raw_ln
        for oos_m in OUT_OF_SCOPE_SECTION_RE.finditer(line_working):
            excluded_parts.append(oos_m.group(0).strip())
        line_working = OUT_OF_SCOPE_SECTION_RE.sub("", line_working)

        for fut_m in FUTURE_OR_OPTIONAL_LINE_RE.finditer(line_working):
            future_optional_parts.append(fut_m.group(0).strip())
        line_working = FUTURE_OR_OPTIONAL_LINE_RE.sub("", line_working)

        for fut_sent in _INLINE_FUTURE_OR_OPTIONAL_SENTENCE_RE.finditer(line_working):
            future_optional_parts.append(fut_sent.group(0).strip())
        line_working = _INLINE_FUTURE_OR_OPTIONAL_SENTENCE_RE.sub("", line_working)

        for ex_m in _EXPLICIT_EXCLUSION_CLAUSE_RE.finditer(line_working):
            excluded_parts.append(ex_m.group(0).strip())

        cleaned_ln = line_working.strip() if line_working == raw_ln else line_working.strip(" ,;")
        if cleaned_ln:
            current_lines.append(cleaned_ln)

    return (
        "\n".join(current_lines).strip(),
        "\n".join(excluded_parts).strip(),
        "\n".join(future_optional_parts).strip(),
    )


def strip_exclusion_phrases(text: str) -> str:
    """Remove negative/exclusion clauses before running missing/dependency triggers so exclusions don't become Missing."""
    return _EXPLICIT_EXCLUSION_CLAUSE_RE.sub(" ", text or "")


def _strip_non_scope_text(text: str) -> str:
    """Remove administrative metadata, out-of-scope blocks/clauses, future/optional blocks, instructions & samples."""
    current_scope, _, _ = extract_scope_partitions(text)
    return current_scope


def extract_explicit_platforms(
    text: str,
    evidence_finder: Optional[Callable[[str, Optional[str]], Optional[str]]] = None,
) -> List[Tuple[str, str]]:
    """
    Identify distinct delivery platform families strictly from current active scope with explicit verbatim evidence.
    Never double-counts synonyms (e.g. 'website' + 'web app' = 1 'web' platform) or counts excluded/future platforms.
    """
    current_scope, _, _ = extract_scope_partitions(text)
    non_negated = strip_exclusion_phrases(current_scope)
    if not non_negated.strip():
        return []

    found: List[Tuple[str, str]] = []
    platform_rules: List[Tuple[str, str]] = [
        (
            "web",
            r"\b(?:web\s*site|site|web\s+app(?:lication)?|web\s+portal|portal|"
            r"web[- ]based(?:\s+(?:system|portal|platform|app(?:lication)?|solution))?|"
            r"progressive\s+web\s+app|\bpwa\b|shopify|wordpress|e-commerce|ecommerce|online\s+store(?:front)?)\b",
        ),
        ("ios", r"\b(?:ios\s+app(?:lication)?|iphone\s+app|ipad\s+app|ios)\b"),
        ("android", r"\b(?:android\s+app(?:lication)?|android)\b"),
        ("desktop", r"\b(?:desktop\s+app(?:lication)?|windows\s+app|mac(?:os)?\s+app|electron\s+app)\b"),
    ]
    for family, pat in platform_rules:
        m = re.search(pat, non_negated, flags=re.IGNORECASE)
        if not m:
            continue
        ev = evidence_finder(text, m.group(0)) if evidence_finder else m.group(0)
        if ev:
            found.append((family, ev))

    families_present = {fam for fam, _ in found}
    if "ios" not in families_present and "android" not in families_present:
        m_mob = re.search(
            r"\b(?:mobile\s+app(?:lication)?|native\s+mobile(?:\s+app)?|cross[- ]platform\s+mobile)\b",
            non_negated,
            flags=re.IGNORECASE,
        )
        if m_mob:
            ev = evidence_finder(text, m_mob.group(0)) if evidence_finder else m_mob.group(0)
            if ev:
                found.append(("mobile", ev))

    if not found:
        m_api = re.search(
            r"\b(?:rest\s+api|graphql\s+api|backend\s+(?:service|api|system)|microservice|cli\s+tool|command[- ]line\s+tool)\b",
            non_negated,
            flags=re.IGNORECASE,
        )
        if m_api:
            ev = evidence_finder(text, m_api.group(0)) if evidence_finder else m_api.group(0)
            if ev:
                found.append(("backend_or_cli", ev))

    return found


PLATFORM_KEYWORDS = (
    r"\b(?:website|web\s+app(?:lication)?|web\s+portal|portal|ios\s+app|android\s+app|"
    r"mobile\s+app|desktop\s+app|saas|progressive\s+web\s+app|pwa|shopify|wordpress|"
    r"rest\s+api|graphql\s+api|api\s+service|microservice|backend\s+service|cli\s+tool|command[- ]line|"
    r"chrome\s+extension|browser\s+extension|cloud|aws|azure|gcp|google\s+cloud|docker|kubernetes|"
    r"html5?|css3?|xampp|wamp|lamp|apache|nginx|"
    r"react|next\.?js|vue|angular|flutter|react\s+native|fastapi|django|flask|node\.?js|"
    r"java|spring\s+boot|\.net|asp\.net|golang|go\b|php|laravel|ruby\s+on\s+rails|swift|kotlin)\b"
)

AUDIENCE_IMPLIED_DOMAINS = (
    "e-commerce",
    "ecommerce",
    "store",
    "marketplace",
    "student",
    "teacher",
    "patient",
    "clinic",
    "doctor",
    "photographer",
    "customer",
    "freelancer",
    "employee",
    "merchant",
    "vendor",
    "buyer",
    "seller",
    "subscriber",
    "member",
    "admin",
    "manager",
    "analyst",
    "operator",
    "courier",
    "driver",
    "tenant",
    "landlord",
    "recruiter",
    "candidate",
    "trainer",
    "researcher",
    "reviewer",
    "client",
)


def _is_tbc(value: Optional[str]) -> bool:
    if not value or not value.strip():
        return True
    return value.strip().lower().startswith("to be confirmed")


def _clean_tbc_list(items: List[str]) -> List[str]:
    return [i for i in items if i and not _is_tbc(i)]


def compute_clarity_score(
    original_request: str,
    confirmed: List[RequirementItem],
    unclear: List[RequirementItem],
    missing: List[RequirementItem],
    project_brief: ProjectBrief,
    deliverables: List[DeliverableItem],
    signal_corpus: Optional[str] = None,
) -> ClarityScore:
    """
    Compute a deterministic 0-100 clarity score across 7 weighted dimensions
    strictly from verified analysis artifacts (never randomized).
    """
    lower = _strip_non_scope_text(signal_corpus or original_request).lower()
    factors: List[ClarityFactor] = []
    recommendations: List[str] = []

    non_meta_confirmed = [
        item for item in confirmed if (item.category or "").lower() != "metadata"
    ]
    confirmed_deliverables = [
        item for item in non_meta_confirmed if (item.category or "").lower() in {"deliverable", "project type"}
    ]
    confirmed_features = [
        item for item in non_meta_confirmed if (item.category or "").lower() in {"feature", "non-functional"}
    ]
    confirmed_tech = [
        item for item in non_meta_confirmed if (item.category or "").lower() == "technical"
    ]
    confirmed_audience = [
        item
        for item in non_meta_confirmed
        if item.name.lower().startswith("target audience:")
        or (item.category or "").lower() == "user role"
    ]
    confirmed_constraints = _clean_tbc_list(project_brief.constraints)
    brief_tech = _clean_tbc_list(project_brief.technical_requirements)

    # 1. Product / Project Definition (max 20)
    qualifying_prod_deliverables = [
        d
        for d in confirmed_deliverables
        if d.name.strip().lower() not in NON_PRODUCT_DELIVERABLE_TERMS
        and not DELIVERABLE_QUALITY_GENERIC_RE.match(d.name.strip())
    ]
    if qualifying_prod_deliverables:
        prod_score = 20
        prod_status = "Clear"
        prod_detail = f"Specific product defined ({qualifying_prod_deliverables[0].name})."
    elif confirmed_deliverables:
        all_generic = all(
            d.name.strip().lower() in GENERIC_ONLY_PRODUCTS
            or d.name.strip().lower() in NON_PRODUCT_DELIVERABLE_TERMS
            for d in confirmed_deliverables
        )
        if not all_generic:
            prod_score = 20
            prod_status = "Clear"
            prod_detail = f"Specific product defined ({confirmed_deliverables[0].name})."
        else:
            prod_score = 10
            prod_status = "Partial"
            prod_detail = (
                f"Generic product type stated ({confirmed_deliverables[0].name}) "
                "without domain or business purpose."
            )
            recommendations.append(
                "Clarify the specific business domain or purpose of the product (e.g., B2B SaaS, retail storefront, internal portal)."
            )
    elif non_meta_confirmed:
        prod_score = 8
        prod_status = "Partial"
        prod_detail = "Core product type is only implied rather than explicitly defined."
        recommendations.append(
            "State the exact product type to be built (e.g., web application, mobile app, e-commerce store)."
        )
    else:
        prod_score = 0
        prod_status = "Missing"
        prod_detail = "Insufficient requirement evidence: no explicit product, software goal, or functional deliverable was found."
        recommendations.append(
            "Provide a clear statement of the primary product, target users, and functional requirements (beyond header metadata)."
        )
    factors.append(
        ClarityFactor(
            dimension="Product Definition",
            status=prod_status,  # type: ignore[arg-type]
            score=prod_score,
            max_score=20,
            detail=prod_detail,
        )
    )

    # 2. Feature Specificity (max 20)
    unclear_feature_penalties = sum(
        1
        for u in unclear
        if (u.category or "").lower() in {"scope", "feature", "quality", "design"}
    )
    feature_count = len(confirmed_features) + sum(
        1
        for item in confirmed
        if (item.source_type == "clarification")
        and (item.category or "").lower() in {"scope", "security", "integrations", "content"}
    )
    if feature_count >= 3:
        raw_feat = 20
    elif feature_count == 2:
        raw_feat = 16
    elif feature_count == 1:
        raw_feat = 11
    else:
        raw_feat = 0

    feat_score = max(0, raw_feat - min(6, unclear_feature_penalties * 3))
    if feat_score >= 16 and unclear_feature_penalties == 0:
        feat_status = "Clear"
        feat_detail = f"{feature_count} concrete features stated without ambiguous scope modifiers."
    elif feat_score > 0:
        feat_status = "Partial" if feature_count > 0 else "Unclear"
        feat_detail = (
            f"{feature_count} confirmed feature(s); "
            f"{unclear_feature_penalties} subjective or open-ended expectation(s) need acceptance criteria."
        )
        recommendations.append(
            "Replace subjective adjectives (e.g., 'modern', 'simple', 'user-friendly') with concrete feature requirements or design references."
        )
    else:
        feat_status = "Missing"
        feat_detail = "No explicit functional features were specified."
        recommendations.append(
            "List the core functional features required for Version 1."
        )
    factors.append(
        ClarityFactor(
            dimension="Feature Specificity",
            status=feat_status,  # type: ignore[arg-type]
            score=feat_score,
            max_score=20,
            detail=feat_detail,
        )
    )

    # 3. Target Audience (max 10)
    has_implied_domain = any(tok in lower for tok in AUDIENCE_IMPLIED_DOMAINS)
    if confirmed_audience:
        aud_score = 10
        aud_status = "Clear"
        aud_detail = f"Explicit audience/roles identified ({confirmed_audience[0].name.replace('Target Audience: ', '').replace('User Role: ', '')})."
    elif has_implied_domain:
        aud_score = 5
        aud_status = "Partial"
        aud_detail = "User domain is implied by product terminology, but explicit user roles/personas are missing."
        recommendations.append(
            "Confirm the exact user personas and roles (e.g., Admin, Customer, Staff) who will use the system."
        )
    else:
        aud_score = 0
        aud_status = "Missing"
        aud_detail = "Target users or customer segment were not supplied."
        recommendations.append(
            "Identify the primary target audience or user groups."
        )
    factors.append(
        ClarityFactor(
            dimension="Target Audience",
            status=aud_status,  # type: ignore[arg-type]
            score=aud_score,
            max_score=10,
            detail=aud_detail,
        )
    )

    # 4. Platform Specification (max 15)
    has_platform_keyword = bool(re.search(PLATFORM_KEYWORDS, lower))
    has_tech = len(confirmed_tech) > 0 or len(brief_tech) > 0
    has_unclear_tech = any((u.category or "").lower() == "technical" for u in unclear)
    has_responsive_only = any(
        k in lower for k in ["mobile-friendly", "mobile friendly", "responsive"]
    )
    if has_platform_keyword and has_tech and not has_unclear_tech:
        plat_score = 15
        plat_status = "Clear"
        plat_detail = "Both target platform and technical stack/integrations are explicitly specified."
    elif has_platform_keyword and has_unclear_tech:
        plat_score = 9
        plat_status = "Partial"
        plat_detail = "Target platform is stated, but proposed technology options remain unapproved."
        recommendations.append(
            "Select and approve one concrete technology stack instead of keeping multiple unconfirmed options."
        )
    elif has_platform_keyword or has_tech:
        plat_score = 10
        plat_status = "Partial"
        plat_detail = "Target platform is stated, but preferred technology stack or hosting details are missing."
        recommendations.append(
            "Confirm preferred tech stack, third-party integrations, and hosting/deployment environment."
        )
    elif has_responsive_only:
        plat_score = 5
        plat_status = "Unclear"
        plat_detail = "Device responsiveness mentioned without specifying target platform (web, iOS, Android)."
        recommendations.append(
            "Specify the target platforms (e.g., web browser, iOS, Android) and supported devices."
        )
    else:
        plat_score = 0
        plat_status = "Missing"
        plat_detail = "No target platform or technical stack was specified."
        recommendations.append(
            "Specify the delivery platform (web, mobile, desktop) and any technical constraints."
        )
    factors.append(
        ClarityFactor(
            dimension="Platform Specification",
            status=plat_status,  # type: ignore[arg-type]
            score=plat_score,
            max_score=15,
            detail=plat_detail,
        )
    )

    # 5. Budget Clarity (max 10)
    explicit_budget_info = extract_explicit_project_budget(_strip_non_scope_text(signal_corpus or original_request))
    has_clarified_budget = any(
        ("budget" in c.lower() or bool(re.search(r"[$₹€£]\s*\d", c)))
        and not FLEXIBLE_BUDGET_RE.search(c)
        and not UNAPPROVED_OR_TENTATIVE_BUDGET_RE.search(c)
        for c in confirmed_constraints
    )
    has_numeric_budget = bool(explicit_budget_info) or has_clarified_budget
    has_vague_budget = (
        bool(FLEXIBLE_BUDGET_RE.search(lower))
        or bool(UNAPPROVED_OR_TENTATIVE_BUDGET_RE.search(signal_corpus or original_request))
        or any((u.category or "").lower() == "budget" for u in unclear)
    )
    if has_numeric_budget:
        bud_score = 10
        bud_status = "Clear"
        bud_detail = "An explicit budget figure or range was supplied."
    elif has_vague_budget:
        bud_score = 3
        bud_status = "Unclear"
        bud_detail = "Budget expectations are flexible or qualitative without an actual price range."
        recommendations.append(
            "Confirm a concrete budget range or fixed-price ceiling before estimating scope."
        )
    else:
        bud_score = 0
        bud_status = "Missing"
        bud_detail = "No budget range or financial constraint was provided."
        recommendations.append(
            "Ask the client for their target budget range or preferred milestone billing structure."
        )
    factors.append(
        ClarityFactor(
            dimension="Budget Clarity",
            status=bud_status,  # type: ignore[arg-type]
            score=bud_score,
            max_score=10,
            detail=bud_detail,
        )
    )

    # 6. Timeline Clarity (max 10)
    has_concrete_timeline = not _is_tbc(project_brief.timeline)
    has_vague_timeline = any((u.category or "").lower() == "timeline" for u in unclear)
    if has_concrete_timeline:
        time_score = 10
        time_status = "Clear"
        time_detail = f"Concrete timeline stated ({project_brief.timeline})."
    elif has_vague_timeline:
        time_score = 2
        time_status = "Unclear"
        time_detail = "Ambiguous urgency expressed (e.g., 'ASAP' or 'quickly') without calendar dates."
        recommendations.append(
            "Establish an exact target delivery date and interim review milestones."
        )
    else:
        time_score = 0
        time_status = "Missing"
        time_detail = "No launch date or delivery timeline was supplied."
        recommendations.append(
            "Clarify the desired launch date and milestone schedule."
        )
    factors.append(
        ClarityFactor(
            dimension="Timeline Clarity",
            status=time_status,  # type: ignore[arg-type]
            score=time_score,
            max_score=10,
            detail=time_detail,
        )
    )

    # 7. Deliverable Clarity (max 15) — evaluate deliverable quality, specificity & uniqueness (never raw fragment count)
    unique_valid_deliverables: List[DeliverableItem] = []
    seen_deliv_keys: set[str] = set()
    for d in deliverables:
        title_clean = (d.title or "").strip()
        d_key = _normalize_deliv_key(title_clean)
        if not d_key or d_key in seen_deliv_keys:
            continue
        if title_clean.lower() in NON_PRODUCT_DELIVERABLE_TERMS or title_clean.endswith("?"):
            continue
        seen_deliv_keys.add(d_key)
        unique_valid_deliverables.append(d)

    concrete_deliverables = [
        d for d in unique_valid_deliverables if not DELIVERABLE_QUALITY_GENERIC_RE.match(d.title.strip())
    ]
    deliv_count = len(unique_valid_deliverables)
    concrete_count = len(concrete_deliverables)
    has_open_ended = bool(
        re.search(r"\b(?:etc\.?|and\s+more|and\s+so\s+on|similar\s+features)\b", lower)
    )
    has_scope_unclear = any((u.category or "").lower() == "scope" for u in unclear)

    if concrete_count >= 2 and not has_open_ended and not has_scope_unclear:
        del_score = 15
        del_status = "Clear"
        del_detail = f"{concrete_count} distinct, non-generic deliverables verified from explicit statements."
    elif concrete_count == 1:
        if len(confirmed_features) >= 3 and not has_open_ended and not has_scope_unclear:
            del_score = 13
            del_status = "Clear"
            del_detail = f"Primary deliverable ({concrete_deliverables[0].title}) defined with {len(confirmed_features)} supporting requirements."
        elif len(confirmed_features) >= 2 and not has_open_ended:
            del_score = 11
            del_status = "Partial"
            del_detail = f"Primary deliverable ({concrete_deliverables[0].title}) identified; acceptance criteria and secondary deliverables remain to be confirmed."
        else:
            del_score = 8
            del_status = "Partial"
            del_detail = f"Single primary deliverable identified ({concrete_deliverables[0].title}); detailed breakdown remains to be confirmed."
    elif deliv_count >= 1:
        del_score = 5
        del_status = "Unclear"
        del_detail = f"{deliv_count} deliverable(s) listed, but wording is generic or lacks specific product boundaries."
        recommendations.append(
            "Define concrete, specific deliverables instead of generic terms like 'website' or 'app'."
        )
    else:
        del_score = 0
        del_status = "Missing"
        del_detail = "No concrete deliverables could be confirmed."
        recommendations.append(
            "Define concrete, measurable deliverables for project completion."
        )

    if (has_open_ended or has_scope_unclear) and del_score >= 7:
        del_score = max(4, del_score - 3)
        del_status = "Unclear"
        del_detail = f"{max(concrete_count, deliv_count)} deliverable(s) identified, but open-ended wording leaves final scope unbounded."
        recommendations.append(
            "Lock down a definitive Version 1 deliverables list to eliminate open-ended phrasing."
        )
    factors.append(
        ClarityFactor(
            dimension="Deliverable Clarity",
            status=del_status,  # type: ignore[arg-type]
            score=del_score,
            max_score=15,
            detail=del_detail,
        )
    )

    overall_score = max(0, min(100, sum(f.score for f in factors)))

    has_critical_clarity_blockers = (
        prod_status != "Clear"
        or feat_score < 14
        or plat_status in ("Missing", "Unclear")
        or has_unclear_tech
        or bud_status != "Clear"
        or time_status != "Clear"
        or del_status in ("Missing", "Unclear")
        or len(unclear) >= 2
    )

    if overall_score >= 80 and has_critical_clarity_blockers:
        overall_score = min(overall_score, 78)

    missing_high_count = sum(1 for m in missing if m.severity == "High")
    if (
        overall_score >= 60
        and bud_status != "Clear"
        and time_status != "Clear"
        and (has_unclear_tech or len(unclear) >= 2 or missing_high_count >= 5)
    ):
        overall_score = min(overall_score, 58)

    if overall_score >= 80:
        grade = "Ready"
    elif overall_score >= 60:
        grade = "Moderate"
    elif overall_score >= 35:
        grade = "Needs Clarification"
    else:
        grade = "Critical Gaps"

    # Deduplicate recommendations preserving order
    unique_recs: List[str] = []
    seen_recs = set()
    for rec in recommendations:
        if rec not in seen_recs:
            seen_recs.add(rec)
            unique_recs.append(rec)

    if not unique_recs:
        unique_recs.append(
            "Requirements are well-defined. Confirm final acceptance criteria and sign-off milestones."
        )

    return ClarityScore(
        overall_score=overall_score,
        grade=grade,  # type: ignore[arg-type]
        clear_items_count=len(confirmed),
        missing_items_count=len(missing),
        factors=factors,
        recommendations=unique_recs[:5],
    )


def _extract_short_timeline_evidence(text: str) -> Optional[Tuple[str, int]]:
    """
    Detect extremely short concrete timelines (<= 7 days / <= 72 hours / tomorrow / this week).
    Returns (verbatim_evidence, estimated_days) or None.
    """
    # Digit or word days/hours: "3 days", "three-day deadline", "within 5 days", "48 hours", "two weeks"? (<=7 days)
    day_pattern = re.compile(
        r"\b(?:(?:in|within|for|under)\s+)?(\d+|one|two|three|four|five|six|seven)\s*[-\s]?\s*(days?|hours?|hrs?)(?:\s+deadline)?\b",
        flags=re.IGNORECASE,
    )
    for m in day_pattern.finditer(text):
        raw_num = m.group(1).lower()
        unit = m.group(2).lower()
        num = int(raw_num) if raw_num.isdigit() else WORD_NUMBER_TO_INT.get(raw_num, 99)
        days = max(1, (num + 23) // 24) if unit.startswith("h") else num
        if days <= 7:
            return m.group(0).strip(), days

    phrase_match = re.search(
        r"\b(?:by\s+tomorrow|within\s+a\s+few\s+days|in\s+a\s+few\s+days|this\s+weekend|overnight|same\s+day)\b",
        text,
        flags=re.IGNORECASE,
    )
    if phrase_match:
        return phrase_match.group(0).strip(), 3

    return None


def _extract_low_budget_evidence(text: str) -> Optional[Tuple[str, float]]:
    """
    Detect very limited numeric budgets (approx < $1,000 USD equivalent or < ₹25,000 INR).
    Returns (verbatim_evidence, usd_approx) or None.
    """
    budget_info = extract_explicit_project_budget(text)
    if not budget_info:
        return None
    evidence, usd_approx = budget_info
    if usd_approx < 1000:
        return evidence, usd_approx
    return None


def _verify_evidence_list(
    original_request: str,
    candidates: List[str],
    evidence_finder: Callable[[str, Optional[str]], Optional[str]],
) -> List[str]:
    verified: List[str] = []
    seen = set()
    for cand in candidates:
        ev = evidence_finder(original_request, cand)
        if ev and ev.lower() not in seen:
            seen.add(ev.lower())
            verified.append(ev)
    return verified


def detect_conflicts(
    original_request: str,
    confirmed: List[RequirementItem],
    deliverables: List[DeliverableItem],
    evidence_finder: Callable[[str, Optional[str]], Optional[str]],
) -> List[ConflictItem]:
    """
    Detect genuine requirement contradictions while avoiding false positives when
    requirements can reasonably coexist. Every conflict includes verbatim evidence.
    """
    text = original_request
    active_text = _strip_non_scope_text(original_request)
    conflicts: List[ConflictItem] = []

    def add_conflict(
        title: str,
        severity: str,
        raw_evidence: List[str],
        explanation: str,
        suggested_question: str,
        suggested_action: Optional[str] = None,
    ) -> None:
        verified = _verify_evidence_list(text, raw_evidence, evidence_finder)
        if len(verified) < 2:
            # A genuine conflict requires at least two distinct pieces of evidence in the text
            return
        norm_title = title.lower()
        if any(c.title.lower() == norm_title for c in conflicts):
            return
        conflicts.append(
            ConflictItem(
                id=f"conf-alert-{len(conflicts) + 1}",
                title=title,
                severity=severity,  # type: ignore[arg-type]
                supporting_evidence=verified,
                explanation=explanation,
                suggested_question=suggested_question,
                suggested_action=suggested_action or f"Resolve contradiction before starting build: {suggested_question}",
            )
        )

    # Positive current-scope text (excludes metadata, Out-of-Scope/Future/Optional blocks, and negative 'no/without X' phrases)
    positive_active = strip_exclusion_phrases(active_text)

    # Complex scope markers (evaluated on positive non-excluded scope text)
    large_scope_match = re.search(
        r"\b(?:multi[- ]vendor\s+marketplace|marketplace|e-commerce|ecommerce|erp|crm|"
        r"saas\s+platform|social\s+network|student\s+management\s+system|booking\s+platform|"
        r"full[- ]stack\s+platform|multi[- ]platform)\b",
        positive_active,
        flags=re.IGNORECASE,
    )
    multi_platform = bool(re.search(r"\bios\b", positive_active, re.I) and re.search(r"\bandroid\b", positive_active, re.I))
    complex_module_count = len(deliverables) + len(
        [c for c in confirmed if (c.category or "").lower() in {"feature", "non-functional"}]
    )
    is_complex_scope = bool(large_scope_match or multi_platform or complex_module_count >= 5)

    scope_evidence: Optional[str] = None
    if large_scope_match:
        scope_evidence = large_scope_match.group(0)
    elif deliverables:
        scope_evidence = deliverables[0].evidence or deliverables[0].title

    # 1. Large Project Scope vs Extremely Short Timeline
    short_tl = _extract_short_timeline_evidence(positive_active)
    if short_tl and is_complex_scope and scope_evidence:
        tl_ev, days = short_tl
        add_conflict(
            title="Large Project Scope vs. Extremely Short Timeline",
            severity="High",
            raw_evidence=[scope_evidence, tl_ev],
            explanation=(
                f"Delivering '{scope_evidence}' requires architecture, core workflows, testing, "
                f"and deployment that cannot realistically be completed within '{tl_ev}' (~{days} day(s))."
            ),
            suggested_question=(
                f"Can we scope a minimal Version 1 prototype for '{tl_ev}', or extend the launch "
                f"date to support the full {scope_evidence}?"
            ),
            suggested_action="Propose a phased MVP cutover for the short deadline or revise the target launch date.",
        )

    # 2. Complex Platform Requirements vs Very Limited Budget
    low_budget = _extract_low_budget_evidence(positive_active)
    if low_budget and is_complex_scope and scope_evidence:
        budget_ev, _ = low_budget
        add_conflict(
            title="Complex Platform Requirements vs. Limited Budget",
            severity="High",
            raw_evidence=[scope_evidence, budget_ev],
            explanation=(
                f"Building '{scope_evidence}' involves multi-step engineering and QA effort that "
                f"exceeds a budget constraint of '{budget_ev}'."
            ),
            suggested_question=(
                f"With a budget of {budget_ev}, would you prefer narrowing the initial scope to a single "
                f"MVP workflow or adjusting the budget for full {scope_evidence} delivery?"
            ),
            suggested_action="Present an MVP-only option or obtain written budget adjustment approval before scoping full features.",
        )

    # 3. Authentication / Private Dashboards vs No Login (positive requirements only in positive_active)
    no_login_match = re.search(
        r"\b(?:no\s+login|without\s+login|no\s+auth(?:entication)?|without\s+auth(?:entication)?|"
        r"no\s+sign[- ]?(?:in|up)|no\s+user\s+accounts?|public\s+access\s+only)\b",
        active_text,
        flags=re.IGNORECASE,
    )
    auth_requested_match = re.search(
        r"(?<!no\s)(?<!without\s)\b(?:authentication|login|sign[- ]?in|user\s+accounts?|oauth|sso)\b",
        positive_active,
        flags=re.IGNORECASE,
    )
    private_dash_match = re.search(
        r"\b(?:private\s+(?:user\s+)?dashboards?|personal\s+dashboards?|admin\s+dashboards?|"
        r"client\s+portal|student\s+portal|member\s+portal|user\s+dashboards?|private\s+data)\b",
        positive_active,
        flags=re.IGNORECASE,
    )

    if no_login_match and (auth_requested_match or private_dash_match):
        ev_list: List[str] = []
        if auth_requested_match:
            ev_list.append(auth_requested_match.group(0))
        if private_dash_match:
            ev_list.append(private_dash_match.group(0))
        ev_list.append(no_login_match.group(0))

        if auth_requested_match and private_dash_match:
            title = "Contradictory Authentication & Private Dashboard Access"
            explanation = (
                f"The request asks for '{auth_requested_match.group(0)}' and '{private_dash_match.group(0)}', "
                f"while simultaneously stating '{no_login_match.group(0)}'. Private dashboards require user identity verification."
            )
        elif private_dash_match:
            title = "Private Dashboards Requested Without Login"
            explanation = (
                f"'{private_dash_match.group(0)}' cannot remain private or user-specific if '{no_login_match.group(0)}' is enforced."
            )
        else:
            title = "Contradictory Authentication Instructions"
            explanation = (
                f"The request simultaneously requires '{auth_requested_match.group(0)}' and '{no_login_match.group(0)}'."
            )

        add_conflict(
            title=title,
            severity="High",
            raw_evidence=ev_list,
            explanation=explanation,
            suggested_question=(
                "Should user authentication/login be enabled to protect private dashboards, "
                "or should the dashboard be completely public with no user-specific data?"
            ),
            suggested_action="Lock access-control rules with the client (authenticated private roles vs. public view) before schema design.",
        )

    # 4. Contradictory Static/No-Backend vs Dynamic Server Features
    static_match = re.search(
        r"\b(?:static\s+(?:html\s+)?(?:website|site|page)|html\s+only|no\s+backend|without\s+(?:a\s+)?backend|no\s+database)\b",
        active_text,
        flags=re.IGNORECASE,
    )
    dynamic_match = re.search(
        r"\b(?:payment\s+functionality|payments?|checkout|login|authentication|database|"
        r"real[- ]time\s+chat|attendance\s+tracking|user\s+accounts?|admin\s+dashboard|e-commerce|marketplace)\b",
        positive_active,
        flags=re.IGNORECASE,
    )
    if static_match and dynamic_match:
        add_conflict(
            title="Static Architecture vs. Dynamic Feature Requirements",
            severity="High",
            raw_evidence=[static_match.group(0), dynamic_match.group(0)],
            explanation=(
                f"'{static_match.group(0)}' conflicts with '{dynamic_match.group(0)}', which requires "
                "server-side logic, APIs, or persistent storage."
            ),
            suggested_question=(
                f"Since '{dynamic_match.group(0)}' requires backend/API processing, are you open to a dynamic backend or serverless API instead of '{static_match.group(0)}'?"
            ),
            suggested_action="Confirm backend/serverless architecture approval or remove dynamic server-dependent features from scope.",
        )

    # 5. Offline-Only vs Online-Dependent Features
    offline_match = re.search(
        r"\b(?:offline\s+only|completely\s+offline|no\s+internet(?:\s+required)?)\b",
        active_text,
        flags=re.IGNORECASE,
    )
    online_match = re.search(
        r"\b(?:online\s+payments?|payment\s+gateway|stripe|razorpay|paypal|cloud\s+sync|real[- ]time\s+chat)\b",
        positive_active,
        flags=re.IGNORECASE,
    )
    if offline_match and online_match:
        add_conflict(
            title="Offline-Only Constraint vs. Online Integrations",
            severity="Medium",
            raw_evidence=[offline_match.group(0), online_match.group(0)],
            explanation=(
                f"'{offline_match.group(0)}' conflicts with '{online_match.group(0)}', which requires live network connectivity."
            ),
            suggested_question=(
                "Should the app support offline mode with automatic syncing once reconnected instead of being strictly offline-only?"
            ),
            suggested_action="Clarify whether offline-first sync is intended or remove live online integrations.",
        )

    # 6. Single-Page Constraint vs Heavy Multi-Module System
    one_page_match = re.search(
        r"\b(?:single[- ]page\s+(?:website|site)|one[- ]page\s+(?:website|site))\b",
        active_text,
        flags=re.IGNORECASE,
    )
    if one_page_match and large_scope_match:
        add_conflict(
            title="One-Page Scope vs. Multi-Module Platform",
            severity="Medium",
            raw_evidence=[one_page_match.group(0), large_scope_match.group(0)],
            explanation=(
                f"A '{one_page_match.group(0)}' structure typically cannot accommodate full '{large_scope_match.group(0)}' workflows cleanly."
            ),
            suggested_question=(
                "Do you want a multi-page application for full workflows, or only a single-page showcase?"
            ),
            suggested_action="Confirm site structure (multi-page app vs. landing page) before building navigation.",
        )

    # 7. Exclusive Platform Constraint vs Conflicting Target Platform (including Mobile vs Desktop-Only)
    web_only_match = re.search(r"\b(?:web[- ]only|browser[- ]only|desktop[- ]only)\b", active_text, flags=re.IGNORECASE)
    native_mobile_match = re.search(
        r"\b(?:ios\s+app|android\s+app|native\s+mobile(?:\s+app)?|mobile\s+app)\b",
        active_text,
        flags=re.IGNORECASE,
    )
    mobile_exp_match = re.search(
        r"\b(?:mobile[- ]first|mobile\s+experience|mobile\s+brows(?:ing|ers?)|mobile\s+devices?|mobile\s+users?|smartphones?)\b",
        active_text,
        flags=re.IGNORECASE,
    )
    if web_only_match and native_mobile_match:
        add_conflict(
            title="Web/Desktop-Only Constraint vs. Mobile App Deliverable",
            severity="High",
            raw_evidence=[web_only_match.group(0), native_mobile_match.group(0)],
            explanation=(
                f"The request specifies '{web_only_match.group(0)}' while also requesting '{native_mobile_match.group(0)}'."
            ),
            suggested_question=(
                f"Should we build only a browser-based app ('{web_only_match.group(0)}'), or include a dedicated '{native_mobile_match.group(0)}'?"
            ),
            suggested_action="Confirm target delivery platforms (responsive web vs. native iOS/Android) before technical setup.",
        )
    elif web_only_match and mobile_exp_match and "desktop" in web_only_match.group(0).lower():
        add_conflict(
            title="Mobile-First Experience vs. Desktop-Only Constraint",
            severity="Medium",
            raw_evidence=[mobile_exp_match.group(0), web_only_match.group(0)],
            explanation=(
                f"The request emphasizes '{mobile_exp_match.group(0)}' while also imposing a '{web_only_match.group(0)}' restriction, creating a potential device-support tension across modules."
            ),
            suggested_question=(
                f"Should '{web_only_match.group(0)}' apply strictly to administrative views while keeping customer workflows '{mobile_exp_match.group(0)}', or must all interfaces work on mobile?"
            ),
            suggested_action="Confirm which modules require mobile responsiveness versus strict desktop-only access.",
        )

    mobile_only_match = re.search(r"\b(?:mobile[- ]only|app[- ]only)\b", active_text, flags=re.IGNORECASE)
    desktop_req_match = re.search(
        r"\b(?:desktop\s+(?:app(?:lication)?|version|experience|support|dashboard)|web\s+portal)\b",
        active_text,
        flags=re.IGNORECASE,
    )
    if mobile_only_match and desktop_req_match:
        add_conflict(
            title="Mobile-Only Constraint vs. Desktop Deliverable",
            severity="High",
            raw_evidence=[mobile_only_match.group(0), desktop_req_match.group(0)],
            explanation=(
                f"The request states '{mobile_only_match.group(0)}' while also asking for '{desktop_req_match.group(0)}'."
            ),
            suggested_question=(
                f"Should delivery be restricted to '{mobile_only_match.group(0)}', or should '{desktop_req_match.group(0)}' be built as well?"
            ),
            suggested_action="Clarify whether desktop/web views are in scope before UI/API planning.",
        )

    # 8. Guest/Anonymous-Only Constraint vs Personalized/Subscription Features
    anon_only_match = re.search(
        r"\b(?:anonymous\s+only|guest\s+(?:checkout\s+)?only|no\s+registration|without\s+registration)\b",
        active_text,
        flags=re.IGNORECASE,
    )
    personalized_match = re.search(
        r"\b(?:subscriptions?|recurring\s+billing|order\s+history|saved\s+(?:profiles?|addresses?|preferences?)|role[- ]based)\b",
        positive_active,
        flags=re.IGNORECASE,
    )
    if anon_only_match and personalized_match:
        add_conflict(
            title="Guest-Only Access vs. Account-Dependent Features",
            severity="Medium",
            raw_evidence=[anon_only_match.group(0), personalized_match.group(0)],
            explanation=(
                f"'{anon_only_match.group(0)}' conflicts with '{personalized_match.group(0)}', which typically depends on persistent user identity."
            ),
            suggested_question=(
                f"Do you want lightweight token/email links for '{personalized_match.group(0)}', or should user registration be supported?"
            ),
            suggested_action="Define how persistent user state (email magic links vs. registered accounts) will work.",
        )

    # 9. Zero Third-Party Policy vs External Services/Gateways
    no_third_party_match = re.search(
        r"\b(?:no\s+third[- ]party(?:\s+(?:apis?|services?|tools?|integrations?))?|zero\s+external\s+apis?|100%\s+in[- ]house)\b",
        active_text,
        flags=re.IGNORECASE,
    )
    external_svc_match = re.search(
        r"\b(?:stripe|razorpay|paypal|twilio|sendgrid|google\s+analytics|oauth|shopify)\b",
        positive_active,
        flags=re.IGNORECASE,
    )
    if no_third_party_match and external_svc_match:
        add_conflict(
            title="No-Third-Party Policy vs. External Service Integrations",
            severity="High",
            raw_evidence=[no_third_party_match.group(0), external_svc_match.group(0)],
            explanation=(
                f"'{no_third_party_match.group(0)}' directly contradicts integrating external service '{external_svc_match.group(0)}'."
            ),
            suggested_question=(
                f"Is '{external_svc_match.group(0)}' approved as an exception, or should it be excluded due to '{no_third_party_match.group(0)}'?"
            ),
            suggested_action="Approve an explicit vendor exception list or remove third-party dependencies from scope.",
        )

    # 10. Incompatible Dual Timelines (short urgency vs long/flexible schedule)
    long_tl_match = re.search(
        r"\b(?:\d+\s+months?|flexible\s+timeline|no\s+rush|not\s+urgent|next\s+year|q[34]\s+\d{4})\b",
        active_text,
        flags=re.IGNORECASE,
    )
    urgent_tl_match = re.search(
        r"\b(?:asap|immediately|overnight|by\s+tomorrow|within\s+[1-5]\s+days?|three[- ]day\s+deadline)\b",
        active_text,
        flags=re.IGNORECASE,
    )
    if long_tl_match and urgent_tl_match:
        add_conflict(
            title="Contradictory Timeline Instructions",
            severity="Medium",
            raw_evidence=[urgent_tl_match.group(0), long_tl_match.group(0)],
            explanation=(
                f"The request mixes urgent phrasing ('{urgent_tl_match.group(0)}') with a longer/flexible horizon ('{long_tl_match.group(0)}')."
            ),
            suggested_question=(
                f"Which schedule governs Version 1 delivery: '{urgent_tl_match.group(0)}' or '{long_tl_match.group(0)}'?"
            ),
            suggested_action="Separate immediate MVP milestones from later phased dates with written client sign-off.",
        )

    # 11. On-Premise / Local-Only Hosting vs Cloud Infrastructure
    on_prem_match = re.search(
        r"\b(?:on[- ]premise\s+only|local\s+server\s+only|no\s+cloud(?:\s+(?:hosting|storage))?|air[- ]gapped)\b",
        active_text,
        flags=re.IGNORECASE,
    )
    cloud_match = re.search(
        r"\b(?:aws|azure|google\s+cloud|gcp|vercel|netlify|heroku|cloud[- ]hosted|cloud\s+sync|multi[- ]tenant\s+saas)\b",
        positive_active,
        flags=re.IGNORECASE,
    )
    if on_prem_match and cloud_match:
        add_conflict(
            title="On-Premise Constraint vs. Cloud Infrastructure",
            severity="High",
            raw_evidence=[on_prem_match.group(0), cloud_match.group(0)],
            explanation=(
                f"'{on_prem_match.group(0)}' restricts hosting to local/on-premise servers, contradicting '{cloud_match.group(0)}'."
            ),
            suggested_question=(
                f"Should the solution deploy strictly '{on_prem_match.group(0)}', or is '{cloud_match.group(0)}' permitted?"
            ),
            suggested_action="Confirm deployment boundary (strict on-premise vs. cloud hosting) before environment setup.",
        )

    # 12. Zero-Tracking Privacy Policy vs Analytics / Behavior Tracking
    no_track_match = re.search(
        r"\b(?:no\s+tracking|zero\s+analytics|no\s+analytics|no\s+cookies|zero\s+telemetry)\b",
        active_text,
        flags=re.IGNORECASE,
    )
    analytics_match = re.search(
        r"\b(?:google\s+analytics|mixpanel|amplitude|hotjar|user\s+tracking|behavior\s+analytics|telemetry)\b",
        positive_active,
        flags=re.IGNORECASE,
    )
    if no_track_match and analytics_match:
        add_conflict(
            title="No-Tracking Policy vs. Analytics Integration",
            severity="Medium",
            raw_evidence=[no_track_match.group(0), analytics_match.group(0)],
            explanation=(
                f"'{no_track_match.group(0)}' conflicts with collecting telemetry via '{analytics_match.group(0)}'."
            ),
            suggested_question=(
                f"Should '{analytics_match.group(0)}' be omitted to uphold '{no_track_match.group(0)}', or enabled with consent?"
            ),
            suggested_action="Confirm cookie/analytics policy and remove conflicting telemetry scripts if disallowed.",
        )

    # 13. Explicit Out-of-Scope Exclusion vs Requested Inclusion
    exclusion_clause_matches = list(OUT_OF_SCOPE_SECTION_RE.finditer(text))
    if exclusion_clause_matches:
        exclusion_concepts = [
            (r"\b(?:mobile\s+app|android|ios)\b", "mobile app"),
            (r"\b(?:payment|checkout|stripe|razorpay|paypal|billing)\b", "payment integration"),
            (r"\b(?:admin\s+(?:panel|portal|dashboard))\b", "admin dashboard"),
            (r"\b(?:chatbot|ai\s+assistant)\b", "AI chatbot"),
            (r"\b(?:analytics|reporting)\b", "analytics / reporting"),
            (r"\b(?:multi[- ]language|localization|i18n)\b", "multi-language support"),
        ]
        for ex_match in exclusion_clause_matches:
            ex_text = ex_match.group(0)
            for concept_re, concept_label in exclusion_concepts:
                ex_hit = re.search(concept_re, ex_text, flags=re.IGNORECASE)
                if not ex_hit:
                    continue
                inc_hit = re.search(concept_re, active_text, flags=re.IGNORECASE)
                if inc_hit and inc_hit.group(0).strip().lower() not in ex_text.lower():
                    add_conflict(
                        title=f"Excluded vs. Requested Capability ({concept_label.title()})",
                        severity="High",
                        raw_evidence=[ex_match.group(0).strip(), inc_hit.group(0).strip()],
                        explanation=(
                            f"One section excludes '{ex_hit.group(0)}' ('{ex_match.group(0).strip()}'), "
                            f"while another section requests '{inc_hit.group(0).strip()}'."
                        ),
                        suggested_question=(
                            f"Is {concept_label} strictly out of scope for Version 1, or required in the deliverable?"
                        ),
                        suggested_action=f"Reconcile conflicting sections so {concept_label} is either formally included or excluded.",
                    )

    return conflicts


# Potential missing dependency rules:
# (trigger_regex, source_label, dependency_title, category, rationale, already_covered_regex)
DEPENDENCY_RULES: List[Tuple[str, str, str, str, str, str]] = [
    (
        r"(?<!no\s)(?<!without\s)\b(?:login|authentication|auth|sign[- ]?in|sign[- ]?up|user\s+accounts?)\b",
        "User authentication / login",
        "Password recovery & account reset flow",
        "Security",
        "Users who register or log in typically need a forgot-password / reset workflow to avoid manual support lockouts.",
        r"\b(?:password\s+reset|forgot\s+password|password\s+recovery|otp\s+only|magic\s+link)\b",
    ),
    (
        r"(?<!no\s)(?<!without\s)\b(?:login|authentication|auth|user\s+accounts?)\b",
        "User authentication / login",
        "Session management & security policy",
        "Security",
        "Authentication requires defined token/session lifetimes, logout handling, and failed-attempt protections.",
        r"\b(?:jwt|oauth|sso|session\s+timeout|2fa|mfa)\b",
    ),
    (
        r"\b(?:payment\s+functionality|payments?|checkout|billing|subscription|pay)\b",
        "Online payment functionality",
        "Payment gateway & webhook verification",
        "Integrations",
        "Processing payments requires selecting a gateway (e.g., Stripe, Razorpay, PayPal), handling webhooks, and configuring test/live keys.",
        r"\b(?:stripe|razorpay|paypal|webhook)\b",
    ),
    (
        r"\b(?:payment\s+functionality|payments?|checkout|e-commerce|ecommerce)\b",
        "Online payment / e-commerce",
        "Order confirmation, receipts & refund workflow",
        "Operations",
        "Accepting payments introduces failure/retry handling, transaction receipts, and refund or dispute policies.",
        r"\b(?:refund|receipt|invoice\s+email|order\s+confirmation)\b",
    ),
    (
        r"\b(?:admin\s+dashboard|admin\s+panel|management\s+system|dashboard|vendor\s+dashboard)\b",
        "Dashboard / management interface",
        "Role-based permissions & access control (RBAC)",
        "Security",
        "Dashboards normally separate admin, staff, and end-user permissions to prevent unauthorized data edits.",
        r"\b(?:rbac|role[- ]based|roles\s+and\s+permissions|permissions\s+matrix)\b",
    ),
    (
        r"\b(?:file\s+upload|image\s+upload|photo\s+upload|document\s+upload|notice\s+upload|media\s+upload|image\s+gallery|upload\s+(?:files?|images?|photos?|documents?|notices?|media|pdfs?)|\w+\s+upload)\b",
        "Media / file uploads",
        "Cloud storage, file size limits & MIME validation",
        "Infrastructure",
        "User-uploaded or dynamic media requires object storage (e.g., S3/Cloudinary), max file-size limits, and format validation.",
        r"\b(?:s3|cloudinary|cloud\s+storage|cdn|max\s+file\s+size)\b",
    ),
    (
        r"\b(?:search\s+and\s+filter|search|filter(?:ing)?)\b",
        "Search & filtering",
        "Pagination, empty states & category taxonomy",
        "UX & Data",
        "Search and category filtering depend on how categories are managed, result sorting defaults, and pagination for larger datasets.",
        r"\b(?:pagination|infinite\s+scroll|elastic|algolia|taxonomy)\b",
    ),
    (
        r"\b(?:contact\s+form|inquiry\s+form|booking\s+form)\b",
        "Contact / inquiry form",
        "Spam protection & email/CRM delivery routing",
        "Integrations",
        "Public forms require bot/spam protection and an email or webhook provider to deliver submissions reliably.",
        r"\b(?:captcha|recaptcha|turnstile|sendgrid|smtp|mailgun)\b",
    ),
    (
        r"\b(?:e-commerce|ecommerce|marketplace|online\s+store)\b",
        "E-commerce / marketplace",
        "Tax, shipping rules & inventory state management",
        "Business Logic",
        "Selling products online typically requires clarifying shipping zones, tax calculations, and out-of-stock handling.",
        r"\b(?:shipping\s+rules|tax\s+calculation|inventory\s+tracking)\b",
    ),
    (
        r"\b(?:attendance\s+tracking|notifications?|reminders?|alerts?)\b",
        "Tracking / notifications",
        "Notification delivery channel & audit export",
        "Operations",
        "Tracking and reminder features often depend on email/SMS/push delivery setup and CSV/PDF reporting exports.",
        r"\b(?:csv|pdf\s+export|sendgrid|twilio|firebase\s+cloud\s+messaging)\b",
    ),
]


def detect_missing_dependencies(
    original_request: str,
    evidence_finder: Callable[[str, Optional[str]], Optional[str]],
) -> List[MissingDependencyItem]:
    """
    Identify *potential* missing technical/operational dependencies triggered by
    explicitly requested current-scope capabilities. Always marked is_confirmed=False.
    Never emits dependencies for explicitly excluded or deferred capabilities.
    """
    results: List[MissingDependencyItem] = []
    seen_deps = set()
    current_scope, excluded_text, _ = extract_scope_partitions(original_request)
    active_request = strip_exclusion_phrases(current_scope)
    excl_lower = excluded_text.lower()

    dep_exclusion_guards = {
        "rbac": r"\b(?:rbac|role[- ]based|permissions?|roles?)\b",
        "password recovery": r"\b(?:login|auth(?:entication)?|accounts?|password(?:\s+recovery|\s+reset)?)\b",
        "session management": r"\b(?:login|auth(?:entication)?|accounts?|sessions?)\b",
        "cloud storage": r"\b(?:cloud\s+storage|file\s+uploads?|image\s+uploads?|photo\s+uploads?|uploads?|gallery)\b",
        "payment gateway": r"\b(?:payments?|checkout|billing|stripe|razorpay|paypal|paid)\b",
        "refund workflow": r"\b(?:payments?|checkout|billing|e-commerce|ecommerce|orders?)\b",
        "spam protection": r"\b(?:contact\s+form|inquiry\s+form|forms?|email\s+routing)\b",
        "tax, shipping rules": r"\b(?:shipping|tax|inventory|e-commerce|ecommerce)\b",
        "notification delivery": r"\b(?:notifications?|alerts?|reminders?|attendance\s+tracking)\b",
        "pagination": r"\b(?:search|filter(?:ing)?|categories)\b",
    }

    for (
        trigger_pattern,
        source_label,
        dep_title,
        category,
        rationale,
        already_covered_pattern,
    ) in DEPENDENCY_RULES:
        m = re.search(trigger_pattern, active_request, flags=re.IGNORECASE)
        if not m:
            continue
        if re.search(already_covered_pattern, active_request, flags=re.IGNORECASE):
            continue
        dep_low = dep_title.lower()
        if any(k in dep_low and re.search(pat, excl_lower) for k, pat in dep_exclusion_guards.items()):
            continue
        if dep_low in seen_deps:
            continue

        verified_source = evidence_finder(active_request, m.group(0)) or evidence_finder(original_request, m.group(0))
        if not verified_source:
            continue

        seen_deps.add(dep_low)
        results.append(
            MissingDependencyItem(
                id=f"dep-{len(results) + 1}",
                source_requirement=source_label,
                potential_dependency=dep_title,
                category=category,
                rationale=rationale,
                is_confirmed=False,
                evidence=verified_source,
            )
        )

    return results


def _extract_budget_usd_approx(text: str) -> Optional[Tuple[str, float]]:
    """Extract numeric budget and approximate USD value if explicitly stated."""
    return extract_explicit_project_budget(text)


def _extract_duration_days_approx(text: str) -> Optional[Tuple[str, int]]:
    """Extract explicit numeric/word duration in days if stated (e.g. '3 days', '4 weeks', '2 months')."""
    m = re.search(
        r"\b(?:(?:in|within|for|under)\s+)?(\d+|one|two|three|four|five|six|seven|eight|nine|ten)"
        r"\s*[-\s]?\s*(hours?|hrs?|days?|weeks?|months?)(?:\s+deadline)?\b",
        text,
        flags=re.IGNORECASE,
    )
    if not m:
        return None
    raw_num = m.group(1).lower()
    unit = m.group(2).lower()
    num = int(raw_num) if raw_num.isdigit() else WORD_NUMBER_TO_INT.get(raw_num, 1)
    if unit.startswith("h"):
        days = max(1, (num + 23) // 24)
    elif unit.startswith("w"):
        days = num * 7
    elif unit.startswith("m"):
        days = num * 30
    else:
        days = num
    return m.group(0).strip(), days


def compute_feasibility_analysis(
    original_request: str,
    confirmed: List[RequirementItem],
    unclear: List[RequirementItem],
    missing: List[RequirementItem],
    project_brief: ProjectBrief,
    deliverables: List[DeliverableItem],
    conflicts: List[ConflictItem],
    missing_dependencies: List[MissingDependencyItem],
    evidence_finder: Callable[[str, Optional[str]], Optional[str]],
    signal_corpus: Optional[str] = None,
) -> FeasibilityAnalysis:
    """
    Deterministic advisory feasibility & risk evaluation derived strictly from
    verified current-scope requirements, explicit constraints, conflicts, and identified gaps.
    Never fabricates budgets/deadlines, counts excluded/future platforms, or inflates advisory risks.
    """
    effective_text = signal_corpus or original_request
    active_effective_text = strip_exclusion_phrases(_strip_non_scope_text(effective_text)) or effective_text
    lower = active_effective_text.lower()

    # 1. Complexity Indicators — count only distinct explicit current-scope platforms & canonical integration families
    explicit_platforms = extract_explicit_platforms(effective_text, evidence_finder)
    distinct_platforms = {fam for fam, _ in explicit_platforms}
    platform_count = len(distinct_platforms)

    integration_families: set[str] = set()
    integration_family_patterns: List[Tuple[str, str]] = [
        ("payments", r"\b(?:payment\s+functionality|payments?|checkout|billing|stripe|razorpay|paypal)\b"),
        ("auth_provider", r"\b(?:oauth|sso|otp|auth0)\b"),
        ("email_or_sms", r"\b(?:sms|twilio|sendgrid|push\s+notifications?)\b"),
        ("crm_erp", r"\b(?:crm|erp)\b"),
        ("external_api", r"\b(?:third[- ]party\s+api|external\s+api|webhooks?)\b"),
        ("ai_ml", r"\b(?:ai|artificial\s+intelligence|machine\s+learning|ml\s+model|llm|chatbot|rag)\b"),
        ("analytics", r"\b(?:google\s+analytics|analytics|reporting\s+module)\b"),
    ]
    for fam_name, fam_pat in integration_family_patterns:
        if re.search(fam_pat, lower):
            integration_families.add(fam_name)
    integration_count = len(integration_families)

    missing_critical_categories = {"timeline", "budget", "scope", "security", "integrations", "technical"}
    missing_critical_count = sum(
        1 for m in missing if (m.category or "").lower() in missing_critical_categories
    )
    potential_dependency_count = len(missing_dependencies)

    has_large_domain = bool(
        re.search(
            r"\b(?:multi[- ]vendor|marketplace|enterprise\s+erp|multi[- ]tenant\s+saas|social\s+network|ai\s+platform|ai\s+application)\b",
            lower,
        )
    )
    has_ai_complexity = bool(
        re.search(
            r"\b(?:ai|artificial\s+intelligence|machine\s+learning|ml\s+model|llm|chatbot|rag|computer\s+vision|nlp|recommendation\s+engine)\b",
            lower,
        )
    )
    has_realtime_or_multi_platform = bool(
        ("ios" in distinct_platforms and "android" in distinct_platforms)
        or len(distinct_platforms) >= 2
        or re.search(r"\b(?:real[- ]time|live\s+chat|video\s+streaming|multi[- ]tenant)\b", lower)
    )

    complexity_points = (
        min(len(deliverables), 5)
        + integration_count * 2
        + (4 if has_large_domain else 0)
        + (3 if has_ai_complexity else 0)
        + (2 if has_realtime_or_multi_platform else 0)
        + (2 if platform_count >= 2 else 0)
    )

    if has_large_domain or has_ai_complexity or has_realtime_or_multi_platform or complexity_points >= 9:
        scope_tier = "Large"
    elif complexity_points >= 5 or len(deliverables) >= 4 or integration_count >= 1:
        scope_tier = "Moderate"
    else:
        scope_tier = "Small"

    indicators = ComplexityIndicators(
        scope_tier=scope_tier,  # type: ignore[arg-type]
        platform_count=platform_count,
        integration_count=integration_count,
        missing_critical_count=missing_critical_count,
        potential_dependency_count=potential_dependency_count,
    )

    risks: List[IdentifiedRisk] = []
    next_steps: List[str] = []

    def add_risk(
        title: str,
        severity: str,
        raw_evidence: List[str],
        explanation: str,
        recommended_action: str,
    ) -> None:
        verified_ev = _verify_evidence_list(effective_text, raw_evidence, evidence_finder)
        if any(r.title.lower() == title.lower() for r in risks):
            return
        risks.append(
            IdentifiedRisk(
                id=f"risk-{len(risks) + 1}",
                title=title,
                severity=severity,  # type: ignore[arg-type]
                supporting_evidence=verified_ev,
                explanation=explanation,
                recommended_action=recommended_action,
            )
        )

    # 2. Timeline Risk
    has_concrete_timeline = not _is_tbc(project_brief.timeline)
    duration_info = _extract_duration_days_approx(effective_text)
    short_tl = _extract_short_timeline_evidence(effective_text)
    vague_tl_items = [u for u in unclear if (u.category or "").lower() == "timeline"]

    if short_tl and scope_tier in ("Moderate", "Large"):
        tl_ev, days = short_tl
        timeline_level = "High"
        timeline_summary = (
            f"Stated timeframe ('{tl_ev}', ~{days} day(s)) is highly compressed for a {scope_tier.lower()}-complexity scope."
        )
        add_risk(
            title="Compressed Timeline for Scope Complexity",
            severity="High",
            raw_evidence=[tl_ev, deliverables[0].evidence or deliverables[0].title] if deliverables else [tl_ev],
            explanation=timeline_summary,
            recommended_action="Negotiate a phased MVP release or extend the target delivery window before committing.",
        )
        next_steps.append("Align on a realistic milestone schedule or reduce Version 1 scope to fit the target date.")
    elif vague_tl_items:
        ev = vague_tl_items[0].evidence or ""
        timeline_level = "High" if scope_tier == "Large" else "Medium"
        timeline_summary = (
            f"Urgency expression ('{ev}') was given without a concrete calendar deadline."
        )
        add_risk(
            title="Ambiguous Urgency Without Target Date",
            severity=timeline_level,
            raw_evidence=[ev] if ev else [],
            explanation="Phrases like 'ASAP' create mismatched expectations around sprint capacity and review turnaround.",
            recommended_action="Ask the client for a specific launch date and key review milestones.",
        )
        next_steps.append("Confirm a concrete calendar deadline before finalizing sprint capacity.")
    elif not has_concrete_timeline:
        timeline_level = "High" if scope_tier == "Large" else "Medium"
        timeline_summary = "No delivery timeline or target launch date was supplied in the request."
        add_risk(
            title="Unspecified Delivery Timeline",
            severity=timeline_level,
            raw_evidence=[],
            explanation="Without a stated deadline or milestone cadence, effort allocation and delivery readiness cannot be verified.",
            recommended_action="Request the client's target launch date and any fixed external event deadlines.",
        )
        next_steps.append("Obtain a target launch date and milestone expectations from the client.")
    elif duration_info and scope_tier == "Large" and duration_info[1] < 21:
        tl_ev, days = duration_info
        timeline_level = "Medium"
        timeline_summary = (
            f"Stated duration ('{tl_ev}', ~{days} days) leaves minimal buffer for a {scope_tier.lower()}-scope build and QA."
        )
        add_risk(
            title="Tight Delivery Buffer for Large Scope",
            severity="Medium",
            raw_evidence=[tl_ev],
            explanation=timeline_summary,
            recommended_action="Confirm scope boundaries and QA/deployment sign-off windows early.",
        )
    else:
        timeline_level = "Low"
        timeline_summary = f"Explicit timeline provided ({project_brief.timeline}) with no immediate compression conflict."

    # 3. Budget Risk
    budget_info = _extract_budget_usd_approx(effective_text)
    has_vague_budget = (
        bool(FLEXIBLE_BUDGET_RE.search(lower))
        or bool(UNAPPROVED_OR_TENTATIVE_BUDGET_RE.search(effective_text))
        or any((u.category or "").lower() == "budget" for u in unclear)
    )
    if budget_info:
        b_ev, usd_val = budget_info
        if (scope_tier == "Large" and usd_val < 2000) or (scope_tier == "Moderate" and usd_val < 800):
            budget_level = "High"
            budget_summary = (
                f"Stated budget ('{b_ev}') is severely constrained relative to {scope_tier.lower()} project complexity."
            )
            add_risk(
                title="Budget Misaligned With Requested Scope",
                severity="High",
                raw_evidence=[b_ev, deliverables[0].evidence or deliverables[0].title] if deliverables else [b_ev],
                explanation=budget_summary,
                recommended_action="Propose a narrowed MVP scope or phased milestones aligned with the available budget.",
            )
            next_steps.append("Reconcile feature scope against the client's stated budget ceiling.")
        elif scope_tier == "Large" and usd_val < 5000:
            budget_level = "Medium"
            budget_summary = (
                f"Stated budget ('{b_ev}') may require strict scope prioritization for a large build."
            )
            add_risk(
                title="Moderate Budget Headroom for Complex Scope",
                severity="Medium",
                raw_evidence=[b_ev],
                explanation=budget_summary,
                recommended_action="Confirm which features are must-have for Version 1 vs. Phase 2.",
            )
        else:
            budget_level = "Low"
            budget_summary = f"Explicit budget constraint supplied ({b_ev}) compatible with {scope_tier.lower()} scope."
    elif has_vague_budget:
        budget_level = "Medium"
        budget_summary = "Qualitative budget expectations stated without a numeric budget range."
        add_risk(
            title="Qualitative Budget Expectation",
            severity="Medium",
            raw_evidence=[],
            explanation="No numeric budget range was provided; cost alignment remains unverified.",
            recommended_action="Confirm a target price range before committing architecture choices.",
        )
        next_steps.append("Confirm a concrete budget range with the client.")
    else:
        budget_level = "High" if scope_tier == "Large" else "Medium"
        budget_summary = "No budget range or cost constraint was specified in the request."
        add_risk(
            title="Missing Budget Specification",
            severity=budget_level,
            raw_evidence=[],
            explanation="Project budget was not supplied, creating commercial risk if expectations exceed available resources.",
            recommended_action="Ask the client for an approximate budget range or milestone cap before drafting a quote.",
        )
        next_steps.append("Clarify budget expectations and billing milestones before estimation.")

    # 4. Technical Complexity Risk
    confirmed_tech = [c for c in confirmed if (c.category or "").lower() == "technical"]
    has_missing_tech = any((m.category or "").lower() == "technical" for m in missing)
    has_high_conflict = any(c.severity == "High" for c in conflicts)

    if has_ai_complexity and (has_missing_tech or missing_critical_count >= 3):
        tech_level = "High"
        ai_ev_match = re.search(
            r"\b(?:ai|artificial\s+intelligence|machine\s+learning|llm|chatbot|rag|computer\s+vision|nlp)\b",
            effective_text,
            flags=re.IGNORECASE,
        )
        tech_summary = (
            "AI/ML capabilities requested without specifying model provider, data sources, accuracy targets, or technical stack."
        )
        add_risk(
            title="AI / Complex Architecture With Missing Technical Specs",
            severity="High",
            raw_evidence=[ai_ev_match.group(0)] if ai_ev_match else [],
            explanation=tech_summary,
            recommended_action="Define model/API provider, training or knowledge data sources, latency targets, and fallback behavior.",
        )
        next_steps.append("Specify AI model APIs, data privacy requirements, and technical stack.")
    elif has_high_conflict and any("static" in c.title.lower() or "authentication" in c.title.lower() for c in conflicts):
        tech_level = "High"
        tech_summary = "Contradictory architectural instructions detected (e.g., private dashboards without login or static vs. dynamic features)."
        add_risk(
            title="Conflicting Technical Architecture Constraints",
            severity="High",
            raw_evidence=conflicts[0].supporting_evidence if conflicts else [],
            explanation=tech_summary,
            recommended_action="Resolve architectural contradictions with the client before selecting frameworks or hosting.",
        )
    elif scope_tier == "Large" and not confirmed_tech:
        tech_level = "High"
        tech_summary = "Large multi-module scope with no confirmed technology stack, hosting, or data model specifications."
        add_risk(
            title="High Scope Complexity Without Technical Stack Details",
            severity="Medium",
            raw_evidence=[deliverables[0].evidence or deliverables[0].title] if deliverables else [],
            explanation=tech_summary,
            recommended_action="Confirm preferred stack, hosting environment, and security/compliance requirements.",
        )
        next_steps.append("Confirm technical stack, hosting ownership, and integration APIs.")
    elif scope_tier == "Moderate" and has_missing_tech:
        tech_level = "Medium"
        tech_summary = "Moderate scope with unspecified technology stack and architecture preferences."
        add_risk(
            title="Unspecified Technical Stack & Infrastructure",
            severity="Medium",
            raw_evidence=[],
            explanation="No frameworks, databases, or hosting accounts were specified.",
            recommended_action="Confirm whether the client has stack preferences or existing hosting infrastructure.",
        )
    else:
        tech_level = "Low"
        tech_summary = (
            "Technical stack specified with manageable engineering complexity."
            if confirmed_tech
            else "Straightforward implementation scope with low technical ambiguity."
        )

    # 5. Dependency Risk (advisory suggestions must not exaggerate straightforward scopes into High risk)
    high_impact_deps = [
        d for d in missing_dependencies if d.category in {"Security", "Integrations", "Infrastructure"}
    ]
    has_high_impact_dep = len(high_impact_deps) > 0
    if potential_dependency_count >= 6 or (scope_tier == "Large" and len(high_impact_deps) >= 4):
        dep_level = "High"
        dep_examples = ", ".join(d.potential_dependency for d in missing_dependencies[:3])
        dep_summary = (
            f"{potential_dependency_count} potential advisory dependencies (unconfirmed: {dep_examples}) affect scope."
            if dep_examples
            else f"{potential_dependency_count} potential unconfirmed advisory dependencies affect scope."
        )
        add_risk(
            title="Multiple Unconfirmed Technical & Operational Dependencies",
            severity="High" if potential_dependency_count >= 6 else "Medium",
            raw_evidence=[d.evidence for d in missing_dependencies if d.evidence][:3],
            explanation=dep_summary,
            recommended_action="Review advisory dependencies with the client to confirm which items belong in Version 1.",
        )
        next_steps.append("Confirm payment, authentication, storage, and third-party integration dependencies.")
    elif potential_dependency_count >= 3 or (len(high_impact_deps) >= 2 and scope_tier != "Small"):
        dep_level = "Medium"
        dep_examples = ", ".join(d.potential_dependency for d in missing_dependencies[:2])
        dep_summary = (
            f"{potential_dependency_count} implied advisory dependency area(s) (e.g., {dep_examples}) to confirm before implementation."
            if dep_examples
            else f"{potential_dependency_count} implied advisory dependency area(s) require client confirmation before implementation."
        )
        add_risk(
            title="Implied Dependencies Require Confirmation",
            severity="Medium",
            raw_evidence=[d.evidence for d in missing_dependencies if d.evidence][:2],
            explanation=dep_summary,
            recommended_action="Validate third-party providers, permissions, and storage expectations during discovery.",
        )
    else:
        dep_level = "Low"
        dep_summary = (
            f"{potential_dependency_count} minor advisory dependency item(s) to confirm at kickoff."
            if potential_dependency_count > 0
            else "No significant hidden technical dependencies detected."
        )

    # 6. Overall Risk Aggregation
    level_rank = {"Low": 0, "Medium": 1, "High": 2}
    dim_levels = [timeline_level, budget_level, tech_level, dep_level]
    high_count = sum(1 for lvl in dim_levels if lvl == "High")
    medium_count = sum(1 for lvl in dim_levels if lvl == "Medium")

    if high_count >= 1 or len(conflicts) >= 1 or (scope_tier == "Large" and missing_critical_count >= 5):
        overall_risk = "High"
    elif medium_count >= 2 or (medium_count >= 1 and missing_critical_count >= 3):
        overall_risk = "Medium"
    else:
        overall_risk = "Low"

    if not next_steps:
        next_steps.append(
            "Proceed to client sign-off on the confirmed deliverables checklist and kickoff schedule."
        )
    if missing_critical_count > 0:
        next_steps.append(
            "Send the prioritised clarification questions to resolve 'To be confirmed.' brief sections before quoting."
        )

    # Deduplicate next steps
    unique_steps: List[str] = []
    seen_steps = set()
    for step in next_steps:
        if step not in seen_steps:
            seen_steps.add(step)
            unique_steps.append(step)

    return FeasibilityAnalysis(
        overall_risk=overall_risk,  # type: ignore[arg-type]
        advisory_note=(
            "Advisory feasibility & risk assessment derived strictly from confirmed inputs and "
            "identified gaps—not a guaranteed delivery commitment or formal quote."
        ),
        timeline_risk=RiskBreakdownItem(
            dimension="Timeline Risk",
            level=timeline_level,  # type: ignore[arg-type]
            summary=timeline_summary,
        ),
        budget_risk=RiskBreakdownItem(
            dimension="Budget Risk",
            level=budget_level,  # type: ignore[arg-type]
            summary=budget_summary,
        ),
        technical_complexity_risk=RiskBreakdownItem(
            dimension="Technical Complexity Risk",
            level=tech_level,  # type: ignore[arg-type]
            summary=tech_summary,
        ),
        dependency_risk=RiskBreakdownItem(
            dimension="Dependency Risk",
            level=dep_level,  # type: ignore[arg-type]
            summary=dep_summary,
        ),
        complexity_indicators=indicators,
        risks=risks,
        recommended_next_steps=unique_steps[:5],
    )


def compute_acceptance_recommendation(
    clarity_score: ClarityScore,
    feasibility_analysis: FeasibilityAnalysis,
    conflicts: List[ConflictItem],
    missing: List[RequirementItem],
    unclear: List[RequirementItem],
    missing_dependencies: List[MissingDependencyItem],
    clarification_questions: List[ClarificationQuestion],
    project_brief: ProjectBrief,
) -> AcceptanceRecommendation:
    """
    Derive an intelligent, evidence-grounded Project Acceptance Recommendation
    (Ready to Accept / Clarify First / High Risk), the top 3 project risks,
    and actionable solutions strictly from existing analysis artifacts.
    Never invents facts, budgets, or deadlines.
    """
    sev_rank = {"High": 3, "Medium": 2, "Low": 1}
    dim_levels = [
        feasibility_analysis.timeline_risk.level,
        feasibility_analysis.budget_risk.level,
        feasibility_analysis.technical_complexity_risk.level,
        feasibility_analysis.dependency_risk.level,
    ]
    high_dim_count = sum(1 for lvl in dim_levels if lvl == "High")
    has_high_conflict = any(c.severity == "High" for c in conflicts)

    has_confirmed_timeline = not _is_tbc(project_brief.timeline)
    has_confirmed_constraints = len(_clean_tbc_list(project_brief.constraints)) > 0

    prod_factor = next((f for f in clarity_score.factors if f.dimension == "Product Definition"), None)
    feat_factor = next((f for f in clarity_score.factors if f.dimension == "Feature Specificity"), None)
    has_substantive_scope = bool(
        (prod_factor and prod_factor.score > 0)
        or (feat_factor and feat_factor.score > 0)
        or _clean_tbc_list(project_brief.deliverables)
    )

    # 1. Determine acceptance decision
    # Insufficient evidence check: do not force acceptance when no real scope was confirmed
    if not has_substantive_scope:
        decision = "High Risk"
        headline = "High Risk — Insufficient project requirements to confirm scope"
        rationale = (
            f"Clarity score is {clarity_score.overall_score}/100 with no confirmed functional "
            "requirements or project deliverables. Supplied text appears to contain only "
            "administrative metadata or non-specific statements."
        )
    # High Risk fires on active high-severity conflicts, severely underspecified
    # requests (clarity < 40), or High feasibility risk paired with conflicts,
    # low clarity (< 55), or ambiguous expressions blocking safe scoping.
    elif (
        has_high_conflict
        or clarity_score.overall_score < 40
        or (
            feasibility_analysis.overall_risk == "High"
            and (len(conflicts) >= 1 or clarity_score.overall_score < 55 or (high_dim_count >= 3 and len(unclear) >= 1))
        )
    ):
        decision = "High Risk"
        headline = "High Risk — Resolve critical conflicts and constraints before accepting"
        rationale = (
            f"Clarity score is {clarity_score.overall_score}/100 with {len(conflicts)} detected "
            f"conflict(s) and {feasibility_analysis.overall_risk} overall feasibility risk. "
            "Starting implementation without resolving these blockers risks rework and missed expectations."
        )
    elif (
        len(conflicts) == 0
        and feasibility_analysis.overall_risk == "Low"
        and clarity_score.overall_score >= 75
        and len(unclear) == 0
        and has_confirmed_timeline
        and has_confirmed_constraints
    ):
        decision = "Ready to Accept"
        headline = "Ready to Accept — Confirmed scope, timeline, and budget are aligned"
        rationale = (
            f"Clarity score is {clarity_score.overall_score}/100 with zero contradictions, "
            f"low advisory risk, and explicit timeline ({project_brief.timeline}) and constraints."
        )
    else:
        decision = "Clarify First"
        headline = "Clarify First — Confirm open gaps before locking scope or quoting"
        rationale = (
            f"Core deliverables are identified (clarity {clarity_score.overall_score}/100), "
            f"but {len(unclear)} unclear expression(s) and {len(missing)} missing detail(s) "
            "remain 'To be confirmed.' and should be clarified with the client first."
        )

    # Map related_to -> matching clarification question text for concrete solutions
    question_by_topic = {}
    for q in clarification_questions:
        key = (q.related_to or "").strip().lower()
        if key and key not in question_by_topic:
            question_by_topic[key] = q.question

    # 2. Gather and rank candidate project risks strictly from existing findings
    candidates: List[Tuple[int, int, AcceptanceRiskSolution]] = []
    seen_topics = set()

    def push_candidate(
        rank_priority: int,
        title: str,
        severity: str,
        source: str,
        evidence: List[str],
        why_it_matters: str,
        actionable_solution: str,
    ) -> None:
        norm = title.strip().lower()
        if not norm or norm in seen_topics:
            return
        seen_topics.add(norm)
        candidates.append(
            (
                sev_rank.get(severity, 1),
                rank_priority,
                AcceptanceRiskSolution(
                    id=f"acc-risk-{len(candidates) + 1}",
                    title=title.strip(),
                    severity=severity,  # type: ignore[arg-type]
                    source=source,  # type: ignore[arg-type]
                    supporting_evidence=list(evidence),
                    why_it_matters=why_it_matters.strip(),
                    actionable_solution=actionable_solution.strip(),
                ),
            )
        )

    # Priority A: Conflicts (source_priority = 5)
    for c in conflicts:
        push_candidate(
            5,
            c.title,
            c.severity,
            "Conflict",
            c.supporting_evidence,
            c.explanation,
            c.suggested_question,
        )

    # Priority B: Feasibility risk drivers (source_priority = 4)
    for r in feasibility_analysis.risks:
        push_candidate(
            4,
            r.title,
            r.severity,
            "Feasibility Risk",
            r.supporting_evidence,
            r.explanation,
            r.recommended_action,
        )

    # Priority C: Critical Missing Gaps (source_priority = 3)
    critical_gap_order = {"timeline": 0, "budget": 1, "integrations": 2, "security": 3, "scope": 4, "technical": 5}
    sorted_missing = sorted(
        missing,
        key=lambda m: critical_gap_order.get((m.category or "").lower(), 9),
    )
    for m in sorted_missing:
        cat_lower = (m.category or "").lower()
        sev = "High" if cat_lower in {"timeline", "budget", "integrations", "security", "scope"} else "Medium"
        matched_q = question_by_topic.get(m.name.strip().lower())
        solution = (
            f"Ask client: {matched_q}"
            if matched_q
            else f"Request explicit confirmation for '{m.name}' before finalizing scope."
        )
        push_candidate(
            3,
            f"Missing: {m.name}",
            sev,
            "Missing Gap",
            [],
            m.explanation,
            solution,
        )

    # Priority D: Unclear Expectations (source_priority = 2)
    for u in unclear:
        matched_q = question_by_topic.get(u.name.strip().lower())
        solution = (
            f"Ask client: {matched_q}"
            if matched_q
            else f"Define measurable acceptance criteria for '{u.evidence or u.name}'."
        )
        push_candidate(
            2,
            u.name,
            "Medium",
            "Unclear Expectation",
            [u.evidence] if u.evidence else [],
            u.explanation,
            solution,
        )

    # Priority E: Advisory Missing Dependencies (source_priority = 1)
    for d in missing_dependencies:
        push_candidate(
            1,
            f"Potential Dependency: {d.potential_dependency}",
            "Low",
            "Advisory Dependency",
            [d.evidence] if d.evidence else [],
            d.rationale,
            f"Confirm with the client whether '{d.potential_dependency}' is required in Version 1.",
        )

    candidates.sort(key=lambda entry: (-entry[0], -entry[1]))
    top_risks = [item[2] for item in candidates[:3]]

    # 3. Build deduplicated actionable solutions strictly grounded in findings
    solutions: List[str] = []
    seen_sol = set()

    def add_solution(text: str) -> None:
        cleaned = (text or "").strip()
        if not cleaned:
            return
        key = cleaned.lower()
        if key not in seen_sol:
            seen_sol.add(key)
            solutions.append(cleaned)

    for tr in top_risks:
        add_solution(tr.actionable_solution)
    for step in feasibility_analysis.recommended_next_steps:
        add_solution(step)
    for rec in clarity_score.recommendations:
        add_solution(rec)

    if not solutions:
        add_solution(
            "Proceed to client sign-off on the confirmed deliverables checklist and kickoff plan."
        )

    return AcceptanceRecommendation(
        decision=decision,  # type: ignore[arg-type]
        headline=headline,
        rationale=rationale,
        advisory_note=(
            "Advisory acceptance recommendation synthesized strictly from confirmed client "
            "statements, detected conflicts, clarity score, and missing gaps—not an automatic "
            "legal or delivery commitment."
        ),
        clarity_score_value=clarity_score.overall_score,
        overall_feasibility_risk=feasibility_analysis.overall_risk,
        conflict_count=len(conflicts),
        top_risks=top_risks,
        actionable_solutions=solutions[:5],
    )

