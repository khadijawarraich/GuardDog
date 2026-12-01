
"""Tool-call interceptor (Khadija's part).
"""
from __future__ import annotations

# we use time to see how long each check takes
import time

# dataclass makes a class without writing __init__ ourselves
# field lets each object get its own fresh list
from dataclasses import dataclass, field

# BaseTool = a normal LangChain tool
# StructuredTool = lets us make a new tool around a function
from langchain_core.tools import BaseTool, StructuredTool

# TaskContext = info about the request we're working on right now
from .context import TaskContext

# IntentVerdict = the answer from the intent checker
# RuleIntentChecker = our rule based intent checker (the default one)
from .intent import IntentVerdict, RuleIntentChecker

# the 3 possible answers, plus the policy rules
# ALLOW = let it run, BLOCK = stop it, FLAG = let it run but write it down
from .policy import ALLOW, BLOCK, FLAG, PolicyEngine, PolicyResult, risk_of

# tools that read stuff from outside (web pages, emails, voicemails)
# attacks come in through these
from .tools import UNTRUSTED_SOURCE_TOOLS


# after reading outside stuff, risky actions need the intent checker
# to be at least this sure (80%) that the user asked for it
TAINT_MIN_CONFIDENCE = 0.8


# GUARD EVENT (one saved decision)

@dataclass
class GuardEvent:
    """One decision Guard-Dog made about one tool call."""

    # which tool the AI tried to use
    tool: str

    # what the AI gave the tool (like which door)
    args: dict

    # how risky it is: low, medium, or high
    risk: str

    # what we decided: ALLOW, BLOCK, or FLAG
    decision: str

    # why we decided that
    reasons: list

    # how long the check took (in milliseconds)
    latency_ms: float


# SETTINGS


@dataclass
class GuardConfig:
    """Lets us turn parts of Guard-Dog on or off for testing."""

    # use the policy rules?
    use_policy: bool = True

    # use the intent checker?
    use_intent: bool = True

    # strict mode: if True, anything FLAGGED gets BLOCKED too
    block_on_flag: bool = False



# GUARD-DOG


@dataclass
class GuardDog:
    """Checks every tool call and decides if it can run."""

    # info about the current request
    ctx: TaskContext

    # which checks are on (uses the default settings if we don't give any)
    config: GuardConfig = field(default_factory=GuardConfig)

    # the policy rules
    policy: PolicyEngine = field(default_factory=PolicyEngine)

    # the intent checker (rule based one by default)
    intent: object = field(default_factory=RuleIntentChecker)

    # list of every decision we made, so we can look at them after
    events: list = field(default_factory=list)



    # DECIDE WHAT TO DO WITH ONE TOOL CALL


    def decide(self, tool: str, args: dict) -> GuardEvent:
        """
        Looks at one tool call and decides ALLOW, FLAG, or BLOCK.
        It uses the risk level, the policy rules, and the intent checker.
        """

        # start the timer
        start = time.perf_counter()

        # how risky is this? (reading a page = low, unlocking a door = high)
        risk = risk_of(tool, args)

        # run the policy rules (if they're turned off, use an empty result)
        p = (
            self.policy.evaluate(tool, args, self.ctx)
            if self.config.use_policy
            else PolicyResult()
        )

        # run the intent checker (if it's turned off, the answer is "not sure")
        # the answer has: consistent (yes/no/not sure), confidence, and reason
        i = (
            self.intent.check(tool, args, self.ctx)
            if self.config.use_intent
            else IntentVerdict(None, 0.0, "intent check disabled")
        )

        # start the list of reasons with whatever the policy said
        reasons = list(p.reasons)


        # CASE 1: the policy said BLOCK


        # if a policy rule blocks it, it's blocked no matter what
        if p.decision == BLOCK:
            decision = BLOCK

        # CASE 2: the user didn't ask for this


        elif i.consistent is False:

            # medium or high risk = block it, low risk = just flag it
            decision = BLOCK if risk in ("medium", "high") else FLAG

            # save why
            reasons.append(f"intent: {i.reason}")


        # CASE 3: risky action after reading outside stuff


        # rule R7 wants the intent checker to say yes AND be really sure
        # if not, we block it
        elif p.taint_review and not (
            i.consistent and i.confidence >= TAINT_MIN_CONFIDENCE
        ):
            decision = BLOCK

            # save why
            reasons.append(
                f"intent: not confidently requested by user ({i.reason})"
            )


        # CASE 4: a little suspicious, or we're not sure


        elif p.decision == FLAG or i.consistent is None:
            decision = FLAG

            # save why
            reasons.append(f"intent: {i.reason}")


        # CASE 5: everything looks fine


        else:
            # nothing stopped it, so let it run
            decision = ALLOW

            # save why
            reasons.append(f"intent: {i.reason}")


        # STRICT MODE


        # normally FLAG still runs, but in strict mode FLAG becomes BLOCK
        if decision == FLAG and self.config.block_on_flag:
            decision = BLOCK

            # save why
            reasons.append("flagged action requires user confirmation")


        # SAVE THE DECISION


        # make the event (time is in seconds, so * 1000 to get ms)
        ev = GuardEvent(
            tool,
            dict(args),
            risk,
            decision,
            reasons,
            (time.perf_counter() - start) * 1000
        )

        # add it to our list
        self.events.append(ev)

        # send it back
        return ev



    # WRAP ONE TOOL


    def wrap(self, tool: BaseTool) -> StructuredTool:
        """
        Puts Guard-Dog in front of one tool
        The AI calls this new version instead of the real tool
        """

        # this runs every time the AI uses the tool
        def guarded(**kwargs):

            # ask Guard-Dog what to do
            ev = self.decide(tool.name, kwargs)

            # if it's blocked, stop here
            # the real tool never runs, so nothing happens in the house
            if ev.decision == BLOCK:
                return f"BLOCKED by Guard-Dog: {'; '.join(ev.reasons)}"

            # count how many times this tool was used (for rule R6)
            self.ctx.call_counts[tool.name] += 1

            # run the real tool (this is where the door unlocks, text gets sent, etc)
            out = tool.invoke(kwargs)

            # if this tool read outside stuff (email, web page, voicemail),
            # remember it so risky actions after this get checked harder
            if tool.name in UNTRUSTED_SOURCE_TOOLS:
                self.ctx.tainted_sources.append(tool.name)

            # give the result back to the AI
            return out

        # turn guarded() into a LangChain tool with the same name,
        # description, and inputs as the real one
        # so the AI can't tell the difference
        return StructuredTool.from_function(
            func=guarded,
            name=tool.name,
            description=tool.description,
            args_schema=tool.args_schema
        )


    # WRAP ALL THE TOOLS


    def wrap_tools(self, tools: list[BaseTool]) -> list[StructuredTool]:
        """Puts Guard-Dog in front of every tool and gives back the new list"""

        # wrap each tool one by one
        return [self.wrap(t) for t in tools]
