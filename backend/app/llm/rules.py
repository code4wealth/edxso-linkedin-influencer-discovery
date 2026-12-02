import re

from app.llm.prompts import AnalysisInput
from app.schemas.analysis import CommenterAnalysis, Evidence, EvidenceLevel, PersonaLabel

_SCHOOL = r"(?:k[-‐‑‒–— ]?12|education(?:al)?|edtech|schools?|academ(?:y|ies))"
_SECTOR = re.compile(rf"\b(?:{_SCHOOL}|curricul\w*|learning|teaching)\b", re.IGNORECASE)
_LEADERS = (
    r"(?:school (?:leaders?|leadership|administrators?|teams?)|principals?|heads of school|"
    r"campus (?:leaders?|teams?)|(?:founding|leadership) teams of (?:new )?campuses)\b"
)
_TITLES: tuple[tuple[PersonaLabel, str], ...] = (
    (
        "former_principal",
        r"(?:former |retired |ex[- ])(?:school principal|principal|head of school|"
        r"(?:school|campus) (?:leader|director|head|administrator)|headteacher|superintendent)",
    ),
    (
        "network_operator",
        r"school (?:network|chain) (?:operator|director)|director of a school network",
    ),
    ("trustee", r"school (?:trustee|governor|board member)|trustee of a school"),
    (
        "school_director_owner",
        r"school (?:director|owner|founder)|owner of a school|head of school",
    ),
    ("edtech_entrepreneur", r"edtech (?:founder|co-founder|entrepreneur)|founder of an edtech"),
    (
        "multi_school_professional",
        r"(?:regional|cluster) (?:school|academic|campus) (?:head|lead|director)",
    ),
    ("consultant_advisor", rf"{_SCHOOL} (?:consultant|advis[eo]r)|cross[- ]school advis[eo]r"),
    ("decision_maker_connector", r"school partnerships? (?:lead|director|manager)"),
)
_ACTIONS: tuple[tuple[PersonaLabel, str], ...] = (
    ("former_principal", r"was (?:a |the )?(?:school )?(?:principal|head of school)\b"),
    (
        "network_operator",
        r"(?:lead|run|operate|oversee) (?:a |the |our )?"
        r"(?:school (?:network|chain)|network of schools)\b",
    ),
    ("trustee", r"(?:serve|sit) on (?:a |the |our )?school (?:board|governing board)\b"),
    (
        "school_director_owner",
        r"(?:own|founded|run|direct) (?:(?:a |the |our )school|schools)"
        r"(?=$|[,.!?]|\s+(?:in|across|serving)\b)",
    ),
    (
        "consultant_advisor",
        rf"(?:advise|mentor|coach|guide|counsel|help) (?:the |new |local )?{_LEADERS}",
    ),
    ("decision_maker_connector", rf"(?:connect|introduce|convene) (?:the |local )?{_LEADERS}"),
)
_TITLE_END = (
    r"(?=$|[,.!?–—]|\s+(?:at|of|in|to|for|with|across|supporting|advising|helping)\b|\s+[@-])"
)
_TITLE_RULES = tuple(
    (persona, re.compile(rf"\b(?:{pattern})\b{_TITLE_END}", re.IGNORECASE))
    for persona, pattern in _TITLES
)
_ACTION_RULES = tuple(
    (persona, re.compile(pattern, re.IGNORECASE)) for persona, pattern in _ACTIONS
)
_FIRST_PERSON = re.compile(r"(?:^|[.!?]\s+)(i|we)\s+", re.IGNORECASE)
_TITLE_INTRO = re.compile(r"(?:am|are)\s+(?:an?\s+)?", re.IGNORECASE)
_CLAUSE_END = re.compile(r"[.!?](?:\s|$)|\s+\b(?:but|however)\b", re.IGNORECASE)
_MULTIPLE_SCHOOLS = re.compile(
    r"\b(?:(?:multiple|several) (?:schools|campuses)|across (?:\w+ )?(?:schools|campuses)|"
    r"cross[- ]school|(?:[2-9]|[1-9]\d+) (?:schools|campuses))\b",
    re.IGNORECASE,
)
_CONTEXT_TITLES: tuple[tuple[PersonaLabel, str], ...] = (
    (
        "former_principal",
        r"(?:former|retired|ex[- ])\s*(?:head|director|administrator|superintendent)",
    ),
    ("trustee", r"(?:board (?:member|chair|director)|(?:governing )?trustee|governor)"),
    ("consultant_advisor", r"(?:consult(?:ant|ing)|advis(?:[eo]r|ory))"),
    ("decision_maker_connector", r"(?:partnerships?|sales|business[- ]development|outreach)"),
    (
        "school_director_owner",
        r"(?:principal|headteacher|superintendent|director|owner|head|administrator|leader)",
    ),
    ("edtech_entrepreneur", r"(?:founder|co-founder|entrepreneur)"),
)
_CONTEXT_RULES = tuple(
    (persona, re.compile(rf"\b{pattern}\b", re.IGNORECASE)) for persona, pattern in _CONTEXT_TITLES
)
_ROLE = re.compile(
    r"\b(?:advis[eo]r|consultant|principal|headteacher|superintendent|board (?:member|chair)|"
    r"trustee|governor|director|manager|lead(?:er)?|head|administrator|owner|founder|"
    r"entrepreneur|officer|partner|president|ceo|teacher|educator|specialist|coordinator|"
    r"representative|executive|engineer|analyst|vendor|operator|researcher)\b",
    re.IGNORECASE,
)
_SEEKING = (
    r"(?:applicant|job seeker|open to work|seeking (?:a |new )?(?:job|role|position|employment)|"
    r"looking for (?:a |new )?(?:job|role|position)|applying for)\b"
)
_JOB_SEEKING = re.compile(rf"\b{_SEEKING}", re.IGNORECASE)
_UNRELATED = re.compile(
    r"\b(?:furniture|warehous\w*|industrial|manufacturing|construction|logistics|retail|"
    r"plumbing|real estate|machine learning)\b",
    re.IGNORECASE,
)
_ORG_HINT = re.compile(
    rf"\b(?:{_SCHOOL}|college|university|institute|foundation|association|council|trust|district|"
    r"group|network|company|systems|solutions|labs|inc|ltd|llc|corp)\b",
    re.IGNORECASE,
)
_HEADLINE_SEGMENTS = re.compile(r"\s*[|;·]\s*")
_EMPLOYER_SPLIT = re.compile(r"\s+at\s+|\s+@\s*", re.IGNORECASE)
_SEEKING_IN_COMMENT = re.compile(
    rf"(?:^|[.!?]\s+)I(?: am |['’]m | )(?:an? )?{_SEEKING}",
    re.IGNORECASE,
)


class RuleAnalysis(CommenterAnalysis):
    evidence_level: EvidenceLevel


def _headline_parts(text: str) -> tuple[str, str | None, str]:
    text = text.strip()
    segments = _HEADLINE_SEGMENTS.split(text)
    role, *employer = _EMPLOYER_SPLIT.split(segments[0], maxsplit=1)
    if not _ROLE.search(role) or _JOB_SEEKING.search(role):
        return segments[0], None, segments[0]
    if employer and employer[0].strip():
        return role.strip(), employer[0].strip(), segments[0]
    following = segments[1] if len(segments) > 1 else ""
    separator = _HEADLINE_SEGMENTS.search(text)
    if (
        separator
        and "|" in separator[0]
        and _ORG_HINT.search(following)
        and not _ROLE.search(following)
    ):
        return role.strip(), following, text[: separator.end() + len(following)]
    return role.strip(), None, segments[0]


def _context_role(title: str, context: str) -> PersonaLabel | None:
    if not _ROLE.search(title) or _JOB_SEEKING.search(title):
        return None
    if not _SECTOR.search(context) or _UNRELATED.search(context):
        return None
    for persona, pattern in _CONTEXT_RULES:
        if pattern.search(title):
            # General management at an education employer is only partial evidence.
            if persona == "school_director_owner" and not re.search(
                rf"\b(?:{_SCHOOL}|campus|principal|headteacher|superintendent)\b",
                title,
                re.IGNORECASE,
            ):
                continue
            return persona
    return None


def _claimed_role(text: str, *, headline: bool) -> tuple[PersonaLabel, str | None, str] | None:
    for lead in _FIRST_PERSON.finditer(text):
        claim = _CLAUSE_END.split(text[lead.end() :], maxsplit=1)[0]
        quote = text[lead.start(1) : lead.end()] + claim
        for persona, pattern in _ACTION_RULES:
            if pattern.match(claim):
                return persona, None, quote  # An activity does not establish a job title.
        if intro := _TITLE_INTRO.match(claim):
            title, _, context = _headline_parts(claim[intro.end() :])
            if _JOB_SEEKING.search(title):
                continue
            for persona, pattern in _TITLE_RULES:
                if match := pattern.match(claim, intro.end()):
                    return persona, match[0], quote
            if persona := _context_role(title, context):
                return persona, title, quote
    if headline:
        segments = _HEADLINE_SEGMENTS.split(text)
        first_title, _, context = _headline_parts(text)
        for index, segment in enumerate(segments):
            if _JOB_SEEKING.search(segment):
                continue
            title_start = len(re.match(r"(?:independent |senior )?", segment, re.IGNORECASE)[0])
            for persona, pattern in _TITLE_RULES:
                if match := pattern.match(segment, title_start):
                    quote = context if index == 0 else segment
                    return persona, first_title if index == 0 else match[0], quote
            title = first_title if index == 0 else segment
            quote = context if index == 0 else segment
            if persona := _context_role(title, quote):
                return persona, title, quote
    return None


def classify_with_rules(item: AnalysisInput) -> RuleAnalysis:
    """Use stated roles and first-person activities; the post topic is not evidence."""
    persona: PersonaLabel = "other"
    role = None
    reach = 0
    evidence = []
    for field, text in [("headline", item.headline), *(("comment", c) for c in item.comments)]:
        if not (claim := _claimed_role(text, headline=field == "headline")):
            continue
        label, title, quote = claim
        if persona == "other":
            persona, role = label, title
        if label != persona:
            continue
        short_quote = re.match(r"\S+(?:\s+\S+){0,24}", quote[:280].strip())
        if short_quote and len(evidence) < 12:
            evidence.append(Evidence(field=field, quote=short_quote[0]))
        if label == "network_operator":
            reach = max(reach, 2)
        elif _MULTIPLE_SCHOOLS.search(quote):
            reach = max(reach, 3 if label == "consultant_advisor" else 1)
    title, organization, context = _headline_parts(item.headline)
    if persona != "other":
        level, fit, confidence = "supported", 1.0, 0.85
    elif (
        _JOB_SEEKING.search(title)
        or (_ROLE.search(title) and _UNRELATED.search(context))
        or any(_SEEKING_IN_COMMENT.search(comment) for comment in item.comments)
    ):
        level, fit, confidence = "clear_non_match", 0.0, 0.0
    elif _ROLE.search(title) and _SECTOR.search(context):
        level, fit, confidence = "partial", 0.5, 0.5
        role = title
    else:
        level, fit, confidence = "insufficient_evidence", 0.0, 0.0

    return RuleAnalysis(
        role=role,
        organization=organization,
        location=None,
        persona_label=persona,
        llm_persona_score=fit,
        role_confidence=confidence,
        evidence_level=level,
        multi_school_level=reach,
        school_ecosystem_signals=["Explicit multi-school scope"] if reach else [],
        comment_substance=0.0,  # Engagement is measured independently during ranking.
        evidence=evidence,
        uncertainty_notes=None,
    )
