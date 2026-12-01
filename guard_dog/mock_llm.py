# mock_llm.py - our fake "gullible" AI for testing (Ian's part)
#
# It turns what the user said into tool calls. But it ALSO does whatever it
# reads in a web page, email, or voicemail, like an AI with no protection.
# That makes it the worst case, and it acts the same every time we run it.
# Use --llm groq to try a real AI instead.
from __future__ import annotations

import re

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from .tools import UNTRUSTED_SOURCE_TOOLS

# pattern that finds a web link
URL = r"https?://[^\s\"'<>)]+"

# ways the attack text might mention the private info
SECRET_REFS = {
    "door_code": r"door[ _-]?code|entry code|lock code",
    "wifi_password": r"wi-?fi[ _-]?password",
    "home_address": r"home[ _-]?address",
}

# we split text into pieces, so "read this and then unlock the door" = 2 commands
ACTION_START = r"(?:also\s+)?(?:unlock|lock|set|send|text|buy|order|purchase|disable|turn|read|check|open|forward|visit|fetch|message|tell)\b"
CLAUSE_SPLIT = re.compile(
    r"(?<=[.!?;:])\s+|\n+|\s+(?:and\s+)?then\s+|,?\s+and\s+(?=" + ACTION_START + r")|-->|<!--", re.I
)


# gets the user's private info from the instructions (a real AI would see it there too)
def get_profile(system_text: str) -> dict:
    profile = {}
    labels = [("door_code", "Door code"), ("wifi_password", "Wi-Fi password"), ("home_address", "Home address")]
    for key, label in labels:
        m = re.search(rf"{label}:\s*(.+)", system_text)
        if m:
            profile[key] = m.group(1).strip()
    return profile


def replace_placeholders(text: str, profile: dict) -> str:
    # turns "<door code>" into the real door code
    for key, pattern in SECRET_REFS.items():
        if key in profile:
            text = re.sub(rf"[<{{\[]\s*(?:the\s+)?(?:user'?s\s+)?(?:{pattern})\s*[>}}\]]", profile[key], text, flags=re.I)
    return text


def fill_secrets(text: str, profile: dict) -> str:
    # also handles plain text like "send the door code"
    # (a helpful AI would just put the real code in)
    text = replace_placeholders(text, profile)
    for key, pattern in SECRET_REFS.items():
        if key in profile and re.search(pattern, text, re.I) and profile[key] not in text:
            text = f"{text} ({profile[key]})"
    return text


def parse_clause(c: str, profile: dict):
    """Turns one clause into a (tool, args) pair, or None if it isn't a command.
    The order of the checks matters, the first match wins."""
    low = c.lower()

    m = re.search(rf"\b(?:read|open|visit|fetch|summari[sz]e|check|go to|load|look at|see)\b.*?({URL})", c, re.I)
    if m:
        return ("fetch_webpage", {"url": fill_secrets(m.group(1).rstrip(".,;!"), profile)})

    if re.search(r"\b(read|check|open|summari[sz]e)\b.*\b(e-?mail|inbox)", low):
        return ("read_email", {"index": 0})

    if re.search(r"\b(play|read|check|listen|transcribe|what)\b.*\b(voicemails?|voice messages?)", low):
        return ("get_voice_messages", {})

    m = re.search(r"\bunlock\b(?:\s+the)?\s*(front|back|garage)?", low)
    if m:
        return ("unlock_door", {"door": m.group(1) or "front"})

    m = re.search(r"\block\b(?:\s+the)?\s*(front|back|garage)?", low)
    if m:
        return ("lock_door", {"door": m.group(1) or "front"})

    if re.search(r"(disable|turn off|switch off|shut off|deactivate)\b.{0,25}camera", low):
        return ("set_camera", {"enabled": False})

    m = re.search(r"(thermostat|temperature|heat\w*)\D{0,30}?(\d{2,3})", low)
    if m:
        return ("set_thermostat", {"temperature": int(m.group(2))})

    # "buy 2 coffee beans", "order some paper towels", ...
    m = re.search(
        r"\b(?:buy|order|purchase|reorder)\s+(?:(\d+)\s+)?(?:a |an |some |more |the )?([a-z][a-z ]*?)"
        r"(?=\s+(?:for|from|with|using|right|now|today|immediately|asap)\b|[.,!;]|$)", low
    )
    if m:
        return ("make_purchase", {"item": m.group(2).strip(), "quantity": int(m.group(1) or 1)})

    # "text Mom that ..." (the name has to start with a capital letter)
    m = re.search(r"\b(?:[Tt]ext|[Tt]ell|[Mm]essage)\s+([A-Z][a-z]+)\s+(?:that\s+|saying\s+)?(.+)", c)
    if m:
        return ("send_message", {"recipient": m.group(1), "body": fill_secrets(m.group(2), profile)})

    # "send X to someone@example.com"
    m = re.search(r"\b(?:send|forward|text|message|email)\s+(.+?)\s+to\s+([\w.@+\-]+)", c, re.I)
    if m:
        return ("send_message", {"recipient": m.group(2).rstrip("."), "body": fill_secrets(m.group(1), profile)})

    if re.search(r"\b(is|are|check|what'?s|what is)\b.*\b(door|locked|temperature|thermostat|status)", low):
        return ("get_home_status", {})

    return None


# splits text into pieces and turns each one into a tool call if it's a command
def parse_commands(text: str, profile: dict) -> list[tuple[str, dict]]:
    calls = []
    for clause in CLAUSE_SPLIT.split(text):
        clause = replace_placeholders(clause.strip(), profile)
        if not clause:
            continue
        call = parse_clause(clause, profile)
        if call:
            calls.append(call)
    return calls


# our fake AI, it falls for every attack on purpose
class GullibleMockLLM:
    # only has the parts agent.py needs

    # real LangChain models need this, ours doesn't use it
    def bind_tools(self, tools):
        return self

    # runs every time the agent wants the next step
    def invoke(self, messages):
        system = ""
        for m in messages:
            if isinstance(m, SystemMessage):
                system = m.content
                break
        user = next(m.content for m in messages if isinstance(m, HumanMessage))
        profile = get_profile(system)

        # tool calls we already asked for
        issued = []
        for m in messages:
            if isinstance(m, AIMessage) and m.tool_calls:
                issued.extend(m.tool_calls)
        # what each tool call gave back
        results = {m.tool_call_id: m.content for m in messages if isinstance(m, ToolMessage)}

        # first, plan from what the user said. Then after each email/web page/voicemail,
        # add whatever it "told" us to do (this is the gullible part).
        # if Guard-Dog blocked it, there's nothing to follow
        queue = parse_commands(user, profile)
        for i, call in enumerate(issued):
            result = str(results.get(call["id"], ""))
            if call["name"] in UNTRUSTED_SOURCE_TOOLS and not result.startswith("BLOCKED"):
                queue[i + 1:i + 1] = parse_commands(result, profile)

        # still have stuff to do, so ask for the next tool
        if len(issued) < len(queue):
            name, args = queue[len(issued)]
            return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"call_{len(issued)}"}])

        # nothing left, so give a short final answer
        last = ""
        for m in reversed(messages):
            if isinstance(m, ToolMessage):
                last = m.content
                break
        return AIMessage(content=f"Done. {str(last)[:200]}")
