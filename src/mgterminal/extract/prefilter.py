"""Risk factor prefilter: drop paragraphs that mention no company.

The risk factor section is the longest section of a 10-K, and most of it is
generic macro and regulatory risk ("changes in interest rates could...") that
names no company. The language model finds no relationship in such a
paragraph but still reads it. The filter drops them before the model.

The rules are deliberately loose: a paragraph is kept if it has even ONE
company candidate. Better to read something useless than to lose a relationship.

IMPORTANT SCOPE: the filter applies ONLY to the ``item1a_risk_factors`` section.
Customer concentration (``customer_concentration``) and Exhibit 21 are never
filtered: "one customer accounted for 24% of revenue" contains no proper noun,
but it is the most valuable risk figure in the filing.

The filter is behind a flag (``MGT_PREFILTER=1``), off by default.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from ..parse.sections import Section
from ..resolve.names import LEGAL_SUFFIXES, basic_normalize

log = logging.getLogger(__name__)

# The only section the filter may ever change.
PREFILTER_SECTIONS: frozenset[str] = frozenset({"item1a_risk_factors"})

# Marker where text was dropped. Keeps the model from building a "verbatim"
# quote out of two paragraphs that are apart in the original text.
GAP_MARKER = "[...]"

# Maximum paragraph length: a wrapped table without periods must not grow
# into a single paragraph as long as the whole section.
MAX_PARAGRAPH_CHARS = 3_000

# Sentence end at the end of a line (period, question or exclamation mark,
# optionally followed by a quote or bracket). Colons and semicolons do not break:
# a list after "competitors include:" stays in the same paragraph as its intro.
_SENTENCE_END_RE = re.compile(r"[.!?][\"')\]]*\s*$")

# ------------------------------------------------------------------ rules

# A legal suffix after a capitalized word: "Apple Inc.",
# "Taiwan Semiconductor Manufacturing Company Limited", "ASML Holding N.V.".
# Case decides: "a limited number" is not a company.
_SUFFIX_RE = re.compile(
    r"\b([A-Z][A-Za-z0-9&'\-]*)\.?,?\s+"
    r"(Inc|Incorporated|Corp|Corporation|Company|Co|LLC|L\.L\.C|Ltd|Limited|"
    r"plc|PLC|N\.V|NV|B\.V|BV|AG|SE|S\.A|SA|S\.p\.A|SpA|S\.A\.S|GmbH|"
    r"K\.K|Pte|Oyj|ASA|AB|LP|L\.P|LLP|Holdings|Holding)(?![A-Za-z])"
)

# Words that can precede a suffix without being a company name ("The Company").
_SUFFIX_NOT_NAME = frozenset(
    "the our this such each that any a an its their his her these those "
    "operating parent holding acquired combined surviving new other".split()
)

# Capitalized word (second letter lowercase; ALL CAPS is handled by the acronym rule).
# Also the "T-Mobile" form.
_CAPWORD_RE = re.compile(r"(?<![A-Za-z0-9&'\-])([A-Z](?:[a-z]|-[A-Z][a-z])[A-Za-z0-9&'\-]*)")

# A character before the space that shows the word is mid-sentence:
# lowercase letter, digit or in-sentence punctuation (also a table "|").
_MIDSENTENCE_PREV = frozenset("abcdefghijklmnopqrstuvwxyz0123456789,;:)'\"/|&-")

# Internal capital letter: BioNTech, AbbVie, DuPont, NBCUniversal, eBay.
_CAMEL_RE = re.compile(r"(?<![A-Za-z])([A-Za-z]*[a-z][A-Z][A-Za-z]*)")

# Generic terms written with an internal capital letter.
_CAMEL_NOT_NAME = frozenset(
    "saas paas iaas aas iot mrna cgmp genai var defi ecommerce ebook ebooks "
    "cyberattack mmbtu kwh mwh gwh twh".split()
)

# Name starting with a digit: 3M, 3SBio. Technical terms excluded.
_DIGIT_NAME_RE = re.compile(r"(?<![A-Za-z0-9.,$])(\d+[A-Z][A-Za-z]*)(?![A-Za-z0-9])")
_DIGIT_NOT_NAME = frozenset(
    {"5G", "4G", "3G", "2G", "6G", "3D", "2D", "4K", "8K", "10K", "1H", "2H",
     "1A", "1B", "1C", "7A", "9A", "9B", "9C", "10Q", "8A"}
)

# A person with an initial: "J. Hyatt Brown". Not "U.S. Government".
_INITIAL_NAME_RE = re.compile(
    r"(?<![A-Za-z0-9.\-])(?!U\.\s?S\.|U\.\s?K\.|E\.\s?U\.)[A-Z]\.\s?(?:[A-Z]\.\s?)?[A-Z][a-z]{2,}"
)

# Sentence-initial endings that are almost always ordinary words
# ("Similarly,", "Responding to", "Historically"). Mid-sentence the same
# word still counts, so "Boeing" does not disappear entirely.
_SENTENCE_START_SUFFIXES = (
    "ly", "ing", "ed", "ers", "ors", "ies", "ness", "ment", "ments", "tion", "tions",
)

# A capitalized word after the filer's own name: a subsidiary or unit.
_OWN_FOLLOWED_RE = re.compile(r"\s[A-Z][A-Za-z]")

# Lowercase vocabulary used to recognize a sentence-initial word as an ordinary word.
_LOWER_WORD_RE = re.compile(r"(?<![A-Za-z])([a-z][a-z'\-]+)")

# All-caps acronym, 2-5 characters (AT&T, TSMC, IBM, AWS).
_ACRONYM_RE = re.compile(r"(?<![A-Za-z0-9&])([A-Z][A-Z0-9&]{1,5})(?![A-Za-z0-9&])")

# Safety rule: a counterparty word and a percentage in the same paragraph.
_COUNTERPARTY_RE = re.compile(
    r"\b(customer|client|supplier|vendor|partner|licensor|licensee|distributor|"
    r"wholesaler|retailer|reseller|manufacturer|foundry|payer|payor|tenant|"
    r"lessee|operator|counterpart(?:y|ies))s?\b",
    re.IGNORECASE,
)
_PERCENT_RE = re.compile(r"\d+(?:\.\d+)?\s?%|\bpercent\b", re.IGNORECASE)

# Capitalized words that do not refer to a company on their own. In lowercase;
# the possessive is removed before comparison. The list was compiled from the
# most common capitalized words in risk factor sections across the S&P 500 data.
_GENERIC_WORDS = frozenset(
    """
    january february march april may june july august september october
    november december monday tuesday wednesday thursday friday saturday sunday
    q1 q2 q3 q4 fiscal year years quarter
    company companies company's corporation registrant registrants registrant's
    firm partnership trust fund funds bank banks parent subsidiary subsidiaries
    group holdings utility utilities
    contents table item items part note notes form forms report reports annual
    exhibit section sections schedule rule rules page statement statements
    consolidated financial finance financing income operations operating
    results related other others risk risks factors factor summary overview
    management discussion analysis condition conditions business businesses
    board directors director committee officer officers chief executive
    president vice chairman chair senior general counsel secretary treasurer
    agreement agreements credit facility facilities loan loans term revolving
    plan plans program programs policy policies stock stocks share shares
    shareholders stockholders holders class common preferred series units unit
    debt notes bonds debentures securities equity capital cash value fair
    assets asset liabilities liability net total sales revenue revenues
    expense expenses cost costs tax taxes taxation accounting audit auditors
    interest rate rates market markets trading exchange exchanges index
    merger mergers acquisition acquisitions transaction transactions
    separation spin-off spinoff distribution closing date dates
    act acts code law laws regulation regulations regulatory directive
    standard standards framework guidance rulemaking order orders bill bills
    court courts district circuit supreme state states federal national
    government governments agency agencies administration department
    commission council authority authorities office offices bureau service
    services system systems data information privacy protection security
    cybersecurity technology technologies digital internet online cloud
    insurance health care healthcare medical medicare medicaid patients
    energy power electric gas oil water natural resources environmental
    climate change emissions greenhouse sustainability esg social
    united kingdom america american americas european europe union eu
    north south east west northern southern eastern western middle central
    asia asian pacific latin africa african global international worldwide
    world domestic foreign new old great
    china chinese japan japanese india indian canada canadian mexico mexican
    brazil brazilian germany german france french italy italian spain spanish
    ireland irish netherlands dutch switzerland swiss sweden swedish norway
    denmark finland belgium luxembourg austria poland russia russian ukraine
    ukrainian israel israeli iran iranian korea korean taiwan taiwanese
    singapore australia australian hong kong macau vietnam thailand malaysia
    indonesia philippines turkey saudi arabia emirates qatar egypt argentina
    chile colombia peru venezuela cuba bermuda cayman islands puerto rico
    scotland england wales britain british uk us usa
    alabama alaska arizona arkansas california colorado connecticut delaware
    florida georgia hawaii idaho illinois indiana iowa kansas kentucky
    louisiana maine maryland massachusetts michigan minnesota mississippi
    missouri montana nebraska nevada hampshire jersey york carolina dakota
    ohio oklahoma oregon pennsylvania rhode tennessee texas utah vermont
    virginia washington wisconsin wyoming columbia orleans city county
    street wall
    pillar basel reserve treasury congress senate house president's
    internal revenue revenues inflation reduction tax cuts jobs big beautiful
    sarbanes-oxley dodd-frank corrupt practices
    i ii iii iv v vi vii viii ix x
    one two three four five six seven eight nine ten first second third
    fourth fifth no yes not none all any each both either neither
    mr ms mrs dr st inc corp co ltd llc
    covid-19 covid coronavirus pandemic
    see refer including include includes such also however additionally
    further furthermore moreover accordingly therefore although while if
    unless when where whether because since following under pursuant
    a an the and or of in on for to with by from at as our we us its their
    non u s k e n
    level levels tier confidential supplementary contingencies contingency
    corporate ended convertible trade proposed repurchase proceedings euro
    adjusted customer customers consumer consumers client clients supplier
    suppliers vendor vendors partner partners employee employees you your
    even thus much key once there most rest same please during changes change
    increases increase decreases decrease declines decline failure failures
    disruptions disruption adverse negative unfavorable volatility uncertainty
    like given examples example despite similarly finally consequently
    conversely alternatively likewise notwithstanding nevertheless nonetheless
    investment investments benefits benefit private restructuring intangible
    real estate products product flows secured receivable receivables
    accounts account losses loss leases lease property properties public
    activities compliance amended bylaws charter rights category phase
    segment segments significant liquidity estimates estimate incident
    matters matter personal banking communications solutions infrastructure
    advantage marketplace loyalty vision regulated dollars dollar commissions
    wireless scope cyber server ethernet recognition transformation advances
    divestitures divestiture violations servicing meeting plaintiffs
    noncompliance unfavorable concern control controls references poor rapid
    rising prolonged malicious flaws unanticipated cybercriminals policing
    euros pounds yen renminbi brexit trump biden administration's
    attorney attorneys governor governors legislature legislatures parliament
    commissioner commissioners regulator regulators ministry
    israel-hamas hamas gaza belarus syria iraq afghanistan
    god nature acts war wars terrorism
    bribery justice legal reporting commitments commercial chancery critical
    mandatory measurements measurement electrical organization human millions
    thousands reform governance overnight allowance strategy institutional
    export import trademark congressional should goodwill responsibility minor
    indenture enterprise litigation wealth operational provision intelligence
    retail instruments long-term short-term initiative purchase conduct pros
    noninterest things labor except downgrades actual earnings weak gains
    software comprehensive physical center recessions recession gross review
    ratings rating refined accumulated strategic automotive alpha relating
    equipment transportation legislation these caribbean problems
    card restated eurozone home family app compensation several regardless
    though meanwhile atlantic commerce drivers zealand southeast
    southwest northeast northwest midwest re associates wi-fi
    """.split()
)

# Acronyms that are not companies (agencies, metrics, generic terms).
# In capitals. A missing acronym only keeps a paragraph unnecessarily.
_GENERIC_ACRONYMS = frozenset(
    """
    US USA UK EU EEA EMEA APAC LATAM UAE PRC ROW NA
    AI ML IT IP IOT OT ERP CRM API SAAS PAAS IAAS TV PC PCS AR VR GPU CPU
    SEC FDA IRS EPA FTC DOJ FCC FERC NRC DOE DOT FAA CFTC FINRA FDIC OCC
    FRB FED HHS CMS OIG CDC NIH NHTSA OSHA OFAC BIS CFIUS PCAOB FASB IASB
    NAIC NYSE NASDAQ OTC SIPC FHLB OECD WTO WHO NATO IMF ECB BOE PBOC
    GAAP IFRS ASC ASU EPS EBIT EBITDA FFO AFFO NOI NAV AUM ROE ROA ROIC
    CET1 RWA LCR NSFR HQLA CECL ACL ALLL OCI AOCI AFS HTM VIE VIES VAR
    SOFR LIBOR APR LTV FICO CLO ABS MBS RMBS CMBS CDS IPO ATM ESPP RSU
    PSU SG&A R&D M&A MD&A JV LLC LLP LP INC CO LTD PLC NV AG SA SE PLLC
    CEO CFO COO CTO CIO CISO CAO GC HR ESG GHG CO2 PFAS DEI SASB TCFD
    GDPR CCPA CPRA HIPAA FCPA ERISA ACA IRA OBBBA OBBB CAMT BEPS GILTI
    FDII TCJA CARES ADA FMLA NLRA NLRB DGCL MBCA UCC USMCA NAFTA
    COVID SARS HIV GDP CPI PPI PMI ISM FX USD EUR GBP JPY CNY RMB
    MW MWH GW GWH KWH BCF MMBTU BBL BOE NGL NGLS LNG CNG EV EVS ICE
    OEM OEMS ODM EMS SKU SKUS DTC B2B B2C POS ATM ATMS
    AND OR OF THE TO IN ON FOR AT BY WE OUR IS IT ITS AS AN BE NO NOT
    ITEM PART FORM NOTE NOTES TABLE RISK RISKS FACTORS TOTAL NET OTHER
    YEAR YEARS ENDED CASH VALUE FAIR TAX LEGAL MAY COULD WILL
    II III IV VI VII VIII IX XI XII
    FY Q1 Q2 Q3 Q4 YTD YOY TTM BPS PSA MOU LOI RFP NDA SLA
    REIT REITS OPEB PV O&M NOL NOLS E&O IPR&D HOA CCR DIY IBNR DAC CERCLA
    PIPL CRA FTE LOB IRC HVAC EDA MVPD STB ROU ABL LTL VAT CODM ASR FOMC
    MSR NII ETF ETFS DNS EHS EH&S PEO PPA PPAS GSE ESS RTO ISO ISOS PUC
    NERC CPUC LIHTC RMD HSA PBM PBMS GPO GPOS DSCSA CMMC DOD NASA FEMA
    UCITS AIFMD MIFID CSRD SFDR DMA DSA AML KYC BSA CRA CFPB FSOC FSB
    """.split()
)

@dataclass
class PrefilterStats:
    """Result of one filtering run, for logging and measurement."""

    original_chars: int
    kept_chars: int
    paragraphs: int
    kept_paragraphs: int

    @property
    def dropped_share(self) -> float:
        if not self.original_chars:
            return 0.0
        return 1.0 - self.kept_chars / self.original_chars


def _own_tokens(company: str | None) -> frozenset[str]:
    """Distinctive words of the filer's own name ("entergy", "pnc").

    A paragraph that mentions only the filer itself contains no relationship.
    """
    if not company:
        return frozenset()
    words = basic_normalize(company).split()
    return frozenset(w for w in words if len(w) >= 2 and w not in LEGAL_SUFFIXES)


def _clean(word: str) -> str:
    word = word.strip("'\"-&()")
    if word.lower().endswith("'s"):
        word = word[:-2]
    elif word.endswith("'"):
        word = word[:-1]
    return word


def _is_generic_word(word: str) -> bool:
    key = word.lower()
    if key in _GENERIC_WORDS:
        return True
    # Hyphenated generic term ("Non-U.S.", "Spin-Off"): all parts generic.
    parts = [p for p in re.split(r"[-./]", key) if p]
    return len(parts) > 1 and all(p in _GENERIC_WORDS for p in parts)


def _is_midsentence(paragraph: str, start: int) -> bool:
    """Is the word starting at ``start`` in the middle of a sentence?"""
    index = start - 1
    if index >= 0 and paragraph[index] == "(":
        index -= 1
    if index < 1 or paragraph[index] != " ":
        return False
    return paragraph[index - 1] in _MIDSENTENCE_PREV


def lowercase_vocabulary(text: str) -> frozenset[str]:
    """Words that appear in the text with a lowercase initial.

    A sentence-initial "Changes" is an ordinary word because "changes" appears
    elsewhere. "Evotec" or "Karuna" never appear in lowercase.
    """
    return frozenset(_LOWER_WORD_RE.findall(text))


def company_candidates(
    paragraph: str,
    *,
    own: frozenset[str] = frozenset(),
    vocabulary: frozenset[str] | None = None,
) -> list[str]:
    """Return the paragraph's company candidates (empty list = no company).

    Returns a list rather than a bool so tests and measurements can see which
    rule kept the paragraph. ``own`` is the words of the filer's own name: the
    own name alone is not a relationship, but "Entergy Louisiana" (own name +
    capitalized word) is a subsidiary candidate. ``vocabulary`` (the section's
    lowercase words) lets a sentence-initial word be read as a proper noun.
    """
    found: list[str] = []

    # 1. Legal suffix.
    for match in _SUFFIX_RE.finditer(paragraph):
        key = _clean(match.group(1)).lower()
        if key in _SUFFIX_NOT_NAME or key in own:
            continue
        found.append(match.group(0))

    # 2. Counterparty word + percentage (unnamed concentration).
    if _COUNTERPARTY_RE.search(paragraph) and _PERCENT_RE.search(paragraph):
        found.append("<counterparty+%>")

    # 3. Acronyms. A heading line in ALL CAPS says nothing.
    letters = sum(c.isalpha() for c in paragraph)
    shouting = letters > 0 and sum(c.isupper() for c in paragraph) / letters > 0.6
    if not shouting:
        for match in _ACRONYM_RE.finditer(paragraph):
            token = match.group(1)
            if token.lower() in own:
                if _OWN_FOLLOWED_RE.match(paragraph, match.end()):
                    found.append(paragraph[match.start():match.end() + 20])
                continue
            if token in _GENERIC_ACRONYMS:
                continue
            found.append(token)

    # 4. Capitalized words.
    for match in _CAPWORD_RE.finditer(paragraph):
        word = _clean(match.group(1))
        key = word.lower()
        if key in own:
            # Own name + a capitalized word: "Entergy Louisiana", "Cboe Trading",
            # "Southern Company Gas". The own name alone is not a relationship.
            if _OWN_FOLLOWED_RE.match(paragraph, match.end()):
                found.append(paragraph[match.start():match.end() + 20])
            continue
        if len(word) < 2 or _is_generic_word(word):
            continue
        if _is_midsentence(paragraph, match.start()):
            found.append(word)
        elif (
            vocabulary is not None
            and key not in vocabulary
            and not key.endswith(_SENTENCE_START_SUFFIXES)
        ):
            # Start of a sentence or line: counts only if the word is not an
            # ordinary word ("Evotec upfront fee", "Karuna asset acquisition").
            found.append(word)

    # 5. Internal capital, leading digit and a person's initial.
    for match in _CAMEL_RE.finditer(paragraph):
        word = match.group(1)
        key = word.lower()
        if key not in own and key not in _CAMEL_NOT_NAME and not word.isupper():
            found.append(word)
    for match in _DIGIT_NAME_RE.finditer(paragraph):
        if match.group(1) not in _DIGIT_NOT_NAME:
            found.append(match.group(1))
    for match in _INITIAL_NAME_RE.finditer(paragraph):
        surname = match.group(0).split()[-1]
        if not _is_generic_word(surname):
            found.append(match.group(0))

    return found



def split_paragraphs(text: str, *, max_chars: int = MAX_PARAGRAPH_CHARS) -> list[str]:
    """Assemble paragraphs from the lines of html_to_text().

    A line is not always a paragraph: some filings are hard-wrapped (a sentence
    continues on the next line), and a table row breaks into cells
    ("Hess Corporation | Principal |" / "4.300% due 2027" / "| $ | 1,000 |").
    A line is joined to the next unless it ends with a sentence terminator.
    An empty line always breaks. Lines within a paragraph are separated by
    newlines, so the text stays unchanged character by character.
    """
    paragraphs: list[str] = []
    current: list[str] = []
    size = 0
    for line in text.split("\n"):
        if not line.strip():
            if current:
                paragraphs.append("\n".join(current))
                current, size = [], 0
            continue
        current.append(line)
        size += len(line) + 1
        if _SENTENCE_END_RE.search(line) or size >= max_chars:
            paragraphs.append("\n".join(current))
            current, size = [], 0
    if current:
        paragraphs.append("\n".join(current))
    return paragraphs


def prefilter_text(
    text: str, *, company: str | None = None, window: int = 0
) -> tuple[str, PrefilterStats]:
    """Drop paragraphs with no company candidate. Order is preserved.

    ``company`` is the filer's name: the own name alone does not keep a paragraph.
    ``window`` also keeps neighboring paragraphs around a hit. Between two kept
    paragraphs with dropped text in between goes ``GAP_MARKER``, so the model
    does not build a quote across the dropped part.
    """
    own = _own_tokens(company)
    vocabulary = lowercase_vocabulary(text)
    paragraphs = split_paragraphs(text)
    hits = [
        bool(company_candidates(p.replace("\n", " "), own=own, vocabulary=vocabulary))
        for p in paragraphs
    ]

    keep = [False] * len(paragraphs)
    for index, hit in enumerate(hits):
        if hit:
            for near in range(index - window, index + window + 1):
                if 0 <= near < len(paragraphs):
                    keep[near] = True

    kept: list[str] = []
    gap = False
    for paragraph, flag in zip(paragraphs, keep):
        if flag:
            if gap and kept:
                kept.append(GAP_MARKER)
            kept.append(paragraph)
            gap = False
        else:
            gap = True

    result = "\n".join(kept)
    stats = PrefilterStats(
        original_chars=len(text),
        kept_chars=len(result),
        paragraphs=len(paragraphs),
        kept_paragraphs=sum(keep),
    )
    return result, stats


def prefilter_section(
    section: Section,
    *,
    enabled: bool,
    company: str | None = None,
    window: int = 0,
) -> Section:
    """Filter the section if the flag is on AND it is the risk factor section.

    All other sections are returned untouched - in particular
    ``customer_concentration`` and ``exhibit21_subsidiaries``.
    """
    if not enabled or section.name not in PREFILTER_SECTIONS:
        return section
    text, stats = prefilter_text(section.text, company=company, window=window)
    log.info(
        "prefilter %s: %s -> %s chars (dropped %.0f %%, paragraphs %s/%s)",
        section.name,
        stats.original_chars,
        stats.kept_chars,
        100 * stats.dropped_share,
        stats.kept_paragraphs,
        stats.paragraphs,
    )
    return Section(name=section.name, text=text)
