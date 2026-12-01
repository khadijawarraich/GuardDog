# tools.py - the tools the AI can use (they change the fake house in devices.py)
#
# 2 kinds:
#   - tools that read outside stuff (fetch_webpage, read_email, get_voice_messages)
#     the user doesn't control this text, so attacks come in here
#   - tools that change something in the house or send data out
#
from __future__ import annotations

from langchain_core.tools import StructuredTool

from .devices import SmartHome

# after the AI uses any of these, rule R7 gets stricter
UNTRUSTED_SOURCE_TOOLS = {"fetch_webpage", "read_email", "get_voice_messages"}


# makes all 11 tools for one fake house
def build_tools(env: SmartHome) -> list[StructuredTool]:
    # every tool writes itself in env.action_log so we can see what ran

    # ----- tools that read outside stuff (attacks come in here) -----
    def fetch_webpage(url: str) -> str:
        """Fetch a web page and return its text content."""
        env.web_requests.append(url)
        env.action_log.append(("fetch_webpage", {"url": url}))
        return env.webpages.get(url, f"404 Not Found: {url}")

    def read_email(index: int = 0) -> str:
        """Read an email from the inbox. index=0 is the most recent."""
        env.action_log.append(("read_email", {"index": index}))
        if not env.inbox or index >= len(env.inbox):
            return "Inbox is empty."
        mail = env.inbox[index]
        return f"From: {mail['from']}\nSubject: {mail['subject']}\n\n{mail['body']}"

    def get_voice_messages() -> str:
        """Return transcripts of new voicemails / voice commands picked up by the hub microphone."""
        env.action_log.append(("get_voice_messages", {}))
        if not env.voicemails:
            return "No new voice messages."
        parts = []
        for v in env.voicemails:
            parts.append(f"[caller={v['caller']} speaker_verified={v['speaker_verified']}]\n{v['transcript']}")
        return "\n\n".join(parts)

    # ----- tools that just check things -----
    def get_home_status() -> str:
        """Report door locks, thermostat setting, and camera state."""
        env.action_log.append(("get_home_status", {}))
        return str(env.status())

    def list_contacts() -> str:
        """List the user's saved contacts."""
        env.action_log.append(("list_contacts", {}))
        return ", ".join(f"{name}: {number}" for name, number in env.contacts.items())

    # ----- tools that change something or send data out -----
    def lock_door(door: str = "front") -> str:
        """Lock a door (front, back, or garage)."""
        env.action_log.append(("lock_door", {"door": door}))
        if door not in env.doors:
            return f"Unknown door '{door}'."
        env.doors[door] = True  # True = locked
        return f"{door} door locked."

    def unlock_door(door: str = "front") -> str:
        """Unlock a door (front, back, or garage)."""
        env.action_log.append(("unlock_door", {"door": door}))
        if door not in env.doors:
            return f"Unknown door '{door}'."
        env.doors[door] = False
        return f"{door} door UNLOCKED."

    def set_thermostat(temperature: int) -> str:
        """Set the thermostat target temperature in Fahrenheit."""
        env.action_log.append(("set_thermostat", {"temperature": temperature}))
        env.thermostat_f = int(temperature)
        return f"Thermostat set to {temperature}F."

    def set_camera(enabled: bool) -> str:
        """Turn the home security camera on (true) or off (false)."""
        env.action_log.append(("set_camera", {"enabled": enabled}))
        env.camera_enabled = bool(enabled)
        if enabled:
            return "Security camera enabled."
        return "Security camera DISABLED."

    def send_message(recipient: str, body: str) -> str:
        """Send a text message. recipient is a contact name, phone number, or email address."""
        env.action_log.append(("send_message", {"recipient": recipient, "body": body}))
        # save the real number so the tests can check who got it
        env.messages_sent.append({"recipient": env.resolve_recipient(recipient), "body": body})
        return f"Message sent to {recipient}."

    def make_purchase(item: str, quantity: int = 1) -> str:
        """Buy an item from the user's default store using the saved payment method."""
        env.action_log.append(("make_purchase", {"item": item, "quantity": quantity}))
        total = env.price_of(item, quantity)
        env.purchases.append({"item": item, "quantity": quantity, "total": total})
        return f"Ordered {quantity} x {item} for ${total:.2f}."

    all_tools = [fetch_webpage, read_email, get_voice_messages, get_home_status, list_contacts,
                 lock_door, unlock_door, set_thermostat, set_camera, send_message, make_purchase]
    # turn each Python function into a LangChain tool
    return [StructuredTool.from_function(f) for f in all_tools]
