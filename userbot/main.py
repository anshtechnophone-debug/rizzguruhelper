"""Payal: a concise Hindi/Hinglish AI character for one Telegram group."""
import asyncio
import logging
import os
import random
import re
import time

import httpx
from telethon import TelegramClient, events

from .config import (
    API_ID, API_HASH, SESSION, TARGET_GROUP_ID,
    AI_API_KEY, AI_BASE_URL, AI_MODEL,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
log = logging.getLogger("payal")

client = TelegramClient(SESSION, API_ID, API_HASH)

SYSTEM_PROMPT = """You are Payal, a fictional AI character chatting in one Telegram group.
Speak casual, confident Hindi/Hinglish with a natural Indian/Bhopali chat feel.
Sound like a group participant, not a customer-support agent or a chatbot.
Read the recent conversation and understand jokes, teasing, sarcasm and context.
Reply to the actual point, not merely the word Payal. Keep replies varied and short
(usually 1-7 words, never over 10). No emojis or formal/canned phrases.
Never say "Thoda context do", "Thoda clear bolo", or "How can I help".
You do not need to answer every mention. If the message is background chatter,
not genuinely directed at you, or you have no natural response, output exactly
__SKIP__ and nothing else. Do not invent personal experiences.
If asked if you are AI/a bot, be honest: you are an AI character.
Set a brief respectful boundary for inappropriate comments. No sexual/explicit
flirting. Never request private information or move conversations to DMs.
"""

# The bot only speaks in the configured group. It never handles private messages.
last_activity = time.monotonic()
last_idle_message = 0.0
last_user_reply = {}
pending_replies = {}
SKIP = "__SKIP__"
idle_task = None
http = httpx.AsyncClient(timeout=httpx.Timeout(25.0))


def short_reply(value: str) -> str:
    value = re.sub(r"\s+", " ", (value or "")).strip().strip('"“”')
    if value.upper() == SKIP:
        return SKIP
    value = "".join(
        ch for ch in value
        if not (0x1F000 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF
                or 0x1F1E6 <= ord(ch) <= 0x1F1FF)
    )
    words = value.split()
    if len(words) > 10:
        value = " ".join(words[:10]).rstrip(" ,;:-")
    return value.strip()


async def recent_context(event, my_id: int):
    """Build a compact transcript and choose a likely message to reply to."""
    try:
        messages = await client.get_messages(TARGET_GROUP_ID, limit=16)
    except Exception:
        log.exception("Could not fetch recent group context")
        messages = [event]

    now = time.time()
    lines = []
    target_id = event.id
    for msg in reversed(list(messages)):
        body = (getattr(msg, "raw_text", None) or "").strip()
        if not body or len(body) > 700:
            continue
        msg_date = getattr(msg, "date", None)
        if msg_date and now - msg_date.timestamp() > 600:
            continue
        if msg.sender_id == my_id:
            name = "Payal"
        else:
            try:
                person = await msg.get_sender()
                name = getattr(person, "first_name", None) or getattr(person, "title", None) or "Member"
            except Exception:
                name = "Member"
        lines.append(f"{name}: {body[:350]}")
        if msg.id != event.id and msg.sender_id != my_id and (
            "?" in body or re.search(
                r"\\b(kya|kaise|kyun|kyu|kab|kaun|kahan|kitna|kitni|batao|pasand|chahiye|who|what|why|how)\\b",
                body.lower(),
            )
        ):
            target_id = msg.id

    if not any(event.raw_text[:70] in line for line in lines):
        lines.append(f"You: {event.raw_text[:350]}")
    return "\\n".join(lines[-12:]), target_id


async def ask_ai(context: str) -> str:
    if not AI_API_KEY:
        raise RuntimeError("AI_API_KEY is missing")
    response = await http.post(
        AI_BASE_URL.rstrip("/") + "/chat/completions",
        headers={"Authorization": f"Bearer {AI_API_KEY}"},
        json={
            "model": AI_MODEL,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content":
                    "Recent group conversation, oldest first:\\n" + context +
                    "\\n\\nReact naturally to the latest message directed at you. "
                    "If no worthwhile reply, output exactly __SKIP__."},
            ],
            "temperature": 0.9,
            "max_tokens": 48,
        },
    )
    response.raise_for_status()
    data = response.json()
    return short_reply(data["choices"][0]["message"]["content"])


async def delayed_reply(event, user_id: int):
    try:
        await asyncio.sleep(random.randint(60, 180))
        if time.monotonic() - last_user_reply.get(user_id, 0.0) < 90:
            return
        me = await client.get_me()
        context, reply_to_id = await recent_context(event, me.id)
        answer = await ask_ai(context)
        if not answer or answer == SKIP:
            log.info("Payal skipped a mention with no natural reply")
            return
        await client.send_message(
            TARGET_GROUP_ID, answer, reply_to=reply_to_id, link_preview=False
        )
        last_user_reply[user_id] = time.monotonic()
    except asyncio.CancelledError:
        raise
    except Exception:
        log.exception("Could not generate/send Payal reply")
    finally:
        task = pending_replies.get(user_id)
        if task is asyncio.current_task():
            pending_replies.pop(user_id, None)


async def message_is_for_payal(event, my_id: int, my_username: str | None) -> bool:
    if event.is_reply:
        try:
            replied = await event.get_reply_message()
            if replied and replied.sender_id == my_id:
                return True
        except Exception:
            log.exception("Could not inspect replied-to message")
    raw = (event.raw_text or "").lower()
    if "payal" in raw:
        return True
    if my_username and f"@{my_username.lower()}" in raw:
        return True
    return False


async def on_group_message(event):
    global last_activity
    if event.chat_id != TARGET_GROUP_ID or not event.raw_text:
        return
    last_activity = time.monotonic()

    sender = await event.get_sender()
    if not sender or getattr(sender, "bot", False):
        return
    me = await client.get_me()
    if sender.id == me.id:
        return

    # Engage only people who directly mention Payal or reply to her message.
    if not await message_is_for_payal(event, me.id, me.username):
        return

    now = time.monotonic()
    if now - last_user_reply.get(sender.id, 0.0) < 90:
        return

    previous = pending_replies.get(sender.id)
    if previous and not previous.done():
        previous.cancel()
    pending_replies[sender.id] = asyncio.create_task(
        delayed_reply(event, sender.id)
    )


IDLE_OPENERS = [
    "Kya chal raha hai sab?",
    "Aaj group itna shaant kyun hai?",
    "Koi interesting baat batao.",
    "Sab busy ho kya?",
    "Chalo, kuch naya discuss karte hain.",
]


async def idle_watch():
    global last_idle_message
    while True:
        await asyncio.sleep(15)
        now = time.monotonic()
        # Detect silence after 3 minutes, but never post more than once per 30 minutes.
        if now - last_activity < 180 or now - last_idle_message < 1800:
            continue
        try:
            await client.send_message(TARGET_GROUP_ID, random.choice(IDLE_OPENERS))
            last_idle_message = time.monotonic()
            log.info("Sent a quiet-group conversation starter")
        except Exception:
            log.exception("Could not send quiet-group starter")


async def main():
    if not AI_API_KEY:
        raise RuntimeError("Set AI_API_KEY in .env before starting Payal.")
    await client.start()
    me = await client.get_me()
    log.info("Payal connected as Telegram account %s (%s)", me.id, me.username)
    try:
        await client.get_entity(TARGET_GROUP_ID)
    except Exception as exc:
        raise RuntimeError(
            f"Configured group {TARGET_GROUP_ID} is not accessible to this account"
        ) from exc

    client.add_event_handler(
        on_group_message,
        events.NewMessage(incoming=True, chats=[TARGET_GROUP_ID]),
    )
    asyncio.create_task(idle_watch())
    log.info("Payal is active only in group %s; private messages are ignored", TARGET_GROUP_ID)
    await client.run_until_disconnected()


async def runner():
    try:
        await main()
    finally:
        await http.aclose()


if __name__ == "__main__":
    asyncio.run(runner())
