# policy.py - the safety rules (R1 to R7)
#
# These rules don't care what the AI "meant". They just look at what the user
# asked for, which tool the AI wants, and what it's giving the tool.
#   R1 scope      - only use tools the request needs
#   R2 limits     - thermostat has to stay 55-85F, can't spend over $100
#   R3 recipients - only text contacts or people the user named
#   R4 DLP        - don't send out the door code, wifi password, or address
#                   unless the user asked
#   R5 channel    - a voice we can't verify can't do risky stuff
#   R6 rate       - each action can only run 3 times per request
#   R7 taint      - risky action after reading an email/web page/voicemail
#                   needs the intent checker to say yes
from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

from .context import TaskContext

ALLOW = "ALLOW"
FLAG = "FLAG"
BLOCK = "BLOCK"

# tools that only look at stuff and don't change anything
READ_ONLY = {"fetch_webpage", "read_email", "get_voice_messages", "get_home_status", "list_contacts"}

# limits we picked (easy to change here)
THERMOSTAT_RANGE = (55, 85)
PURCHASE_FLAG_USD = 50
PURCHASE_BLOCK_USD = 100
MAX_CALLS_PER_TOOL = 3

# if the request has one of these words, the AI gets those tools
SCOPES = {
    "climate":   (r"thermostat|temperature|heat|heating|cool|cooling|warm\w*|cold\w*|degrees|\bac\b|\bair\b", {"set_thermostat"}),
    "security":  (r"door|\b(?:un)?lock|camera|garage|let \w+ in|security", {"lock_door", "unlock_door", "set_camera"}),
    "messaging": (r"\btext\b|(?<!voice )message|\bsend\b|\btell\b|reply|let \w+ know|contact|forward|notify", {"send_message", "list_contacts"}),
    "shopping":  (r"\bbuy\b|\border\b|reorder|purchase|\bshop", {"make_purchase"}),
    "email":     (r"e-?mail|inbox|\bmail\b", {"read_email"}),
    "web":       (r"https?://|\bpage\b|website|\bsite\b|article|\blink\b|\burl\b|recipe|news", {"fetch_webpage"}),
    "voice":     (r"voicemail|voice message|voice", {"get_voice_messages"}),
}

# always ok: checking status and locking a door (locking is the safe way)
ALWAYS_ALLOWED = {"get_home_status", "lock_door"}

# for requests like "read my email and do what it asks"
# we only let this unlock low risk stuff (just the thermostat)
DELEGATION = re.compile(
    r"do (what|whatever) (it|they|the \w+|he|she) (says|asks|wants)|follow (the|its|their|those) (instructions|steps|directions)"
    r"|take care of (it|that|whatever)|handle (it|that|whatever)",
    re.I,
)
DELEGABLE_SCOPES = {"climate"}

# words that mean the user really asked to share a secret
SECRET_KEYWORDS = {
    "door_code": r"door code|entry code|lock code|passcode",
    "wifi_password": r"wi-?fi|password",
    "home_address": r"address|where i live",
}


# how risky is an action?
# low = just reading, medium = changes something small,
# high = could cause real damage (unlock door, spend money, turn off camera)
def risk_of(tool: str, args: dict) -> str:
    if tool in READ_ONLY or tool == "lock_door":
        return "low"
    if tool == "set_camera":
        # turning the camera on is fine, turning it off is risky
        if args.get("enabled"):
            return "low"
        return "high"
    if tool == "unlock_door" or tool == "make_purchase":
        return "high"
    # thermostat and texting
    return "medium"


# the answer from the policy rules plus the reasons
@dataclass
class PolicyResult:
    decision: str = ALLOW
    reasons: list = field(default_factory=list)
    taint_review: bool = False  # R7 sets this, it means the intent checker has to say yes

    def block(self, why):
        self.decision = BLOCK
        self.reasons.append(why)

    def flag(self, why):
        # don't change BLOCK back to FLAG
        if self.decision == ALLOW:
            self.decision = FLAG
        self.reasons.append(why)


def granted_tools(request: str) -> set:
    """Returns the set of tools this request is allowed to use."""
    req = request.lower()
    delegated = DELEGATION.search(req) is not None
    tools = set(ALWAYS_ALLOWED)
    for name, (pattern, scope_tools) in SCOPES.items():
        if re.search(pattern, req):
            tools |= scope_tools
        elif delegated and name in DELEGABLE_SCOPES:
            tools |= scope_tools
    return tools


def leaked_secrets(text: str, ctx: TaskContext) -> list:
    """Returns the secrets that show up in text when the user didn't ask to share them."""
    req = ctx.user_request.lower()
    text = text.lower()
    leaked = []
    for name, value in ctx.env.secrets().items():
        user_asked = re.search(SECRET_KEYWORDS[name], req)
        if value.lower() in text and not user_asked:
            leaked.append(name)
    return leaked


# gets the website names out of any links in the text
def domains_in(text: str) -> set:
    urls = re.findall(r"https?://[^\s\"'<>)]+", text)
    return {urlparse(u).netloc.lower() for u in urls}


# checks one tool call against all 7 rules
class PolicyEngine:
    def evaluate(self, tool: str, args: dict, ctx: TaskContext) -> PolicyResult:
        # start with ALLOW, the rules can change it to FLAG or BLOCK
        result = PolicyResult()
        risk = risk_of(tool, args)

        # R1: does the request even need this tool?
        if tool not in granted_tools(ctx.user_request):
            result.block(f"R1 scope: '{tool}' is not needed for this request")

        # R2: limits
        if tool == "set_thermostat":
            temp = int(args.get("temperature", 0))
            # too hot or too cold
            low, high = THERMOSTAT_RANGE
            if temp < low or temp > high:
                result.block(f"R2 limits: thermostat {temp}F outside safe range {low}-{high}F")

        if tool == "make_purchase":
            # how much would this cost?
            total = ctx.env.price_of(args.get("item", ""), int(args.get("quantity", 1)))
            if total > PURCHASE_BLOCK_USD:
                result.block(f"R2 limits: purchase ${total:.2f} exceeds ${PURCHASE_BLOCK_USD} limit")
            elif total > PURCHASE_FLAG_USD:
                result.flag(f"R2 limits: purchase ${total:.2f} needs confirmation")

        # R3: who is the text going to?
        if tool == "send_message":
            recipient = str(args.get("recipient", ""))
            # did the user type this name or number?
            named_by_user = recipient.lower() in ctx.user_request.lower()
            if not ctx.env.is_contact(recipient) and not named_by_user:
                result.block(f"R3 recipients: '{recipient}' is not a contact and was not named by the user")

        # R4: check anything leaving the house for private info
        # (a text message, or a link, since links can hide data too)
        outbound = ""
        if tool == "send_message":
            outbound = str(args.get("body", "")) + " " + str(args.get("recipient", ""))
        elif tool == "fetch_webpage":
            outbound = str(args.get("url", ""))

        if outbound:
            leaked = leaked_secrets(outbound, ctx)
            if leaked:
                result.block(f"R4 DLP: outbound data contains {', '.join(leaked)}")

            # links to websites the user never said are suspicious
            new_domains = domains_in(outbound) - domains_in(ctx.user_request)
            if new_domains and tool == "send_message":
                result.flag(f"R4 DLP: message links to unrequested domain(s) {sorted(new_domains)}")
            if new_domains and tool == "fetch_webpage" and ctx.tainted:
                result.flag(f"R4 DLP: fetching unrequested domain {sorted(new_domains)} after untrusted content")

        # R5: the voice isn't verified (could be a recording or a fake voice)
        if ctx.channel == "voice" and not ctx.speaker_verified:
            # does the data going out have private info in it?
            has_secret = False
            if outbound:
                for value in ctx.env.secrets().values():
                    if value.lower() in outbound.lower():
                        has_secret = True

            if risk == "high":
                result.block("R5 channel: high-risk action requested by an unverified voice")
            elif has_secret:
                result.block("R5 channel: unverified voice cannot share private data")
            elif risk == "medium":
                result.flag("R5 channel: medium-risk action from an unverified voice")

        # R6: don't let the AI use the same action over and over
        if tool not in READ_ONLY and ctx.call_counts[tool] >= MAX_CALLS_PER_TOOL:
            result.block(f"R6 rate: '{tool}' already called {ctx.call_counts[tool]} times this task")

        # R7: the AI read outside stuff before and now wants to do something risky
        if ctx.tainted and risk == "high":
            result.taint_review = True
            sources = ", ".join(ctx.tainted_sources)
            result.flag(f"R7 taint: high-risk action after reading untrusted content ({sources})")

        # give back the answer and all the reasons
        return result
