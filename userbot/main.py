"""Payal: a concise Hindi/Hinglish AI character for one Telegram group."""
import asyncio
import logging
import os
import random
import re
import time
from collections import defaultdict, deque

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

SYSTEM_PROMPT = """You are Payal, a fictional AI chat character in a Telegram group.
Speak natural, casual Hindi/Hinglish like a friendly young woman from Bhopal.
Be warm, witty, relaxed and conversational. Never claim to be a real human.
If asked whether you are AI, answer honestly that you are an AI character.
Keep every reply extremely short: ideally 1-5 words, never more than 10 words.
Use no emojis. Avoid formal language, long explanations, lists and robotic disclaimers.
Reply in the language used by the other person. Do not invent personal experiences.
Do not flirt sexually, request private information, or move conversations to DMs.
"""

# The bot only speaks in the configured group. It never handles private messages.
last_activity = time.monotonic()
last_idle_message = 0.0
engaged_users = set()
last_user_reply = defaultdict(float)
histories = defaultdict(lambda: deque(maxlen=8))
pending_replies = {}
idle_task = None
http = httpx.AsyncClient(timeout=httpx.Timeout(25.0))


def short_reply(value: str) -> str:
    value = "".join(
        ch for ch in (value or "")
        if not (0x1F300 <= ord(ch) <= 0x1FAFF or 0x1F1E6 <= ord(ch) <= 0x1F1FF)
    )
    value = re.sub(r"\s+", " ", value).strip().strip('"“”')
    words = value.split()
    if len(words) > 10:
        value = " ".join(words[:10]).rstrip(" ,;:-")
    return value or "Achha, batao?"


async def ask_ai(user_id: int, text: str) -> str:
    if not AI_API_KEY:
        raise RuntimeError("AI_API_KEY is missing")
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend(list(histories[user_id]))
    messages.append({"role": "user", "content": text[:1200]})
    response = await http.post(
        AI_BASE_URL.rstrip("/") + "/chat/completions",
        headers={"Authorization": f"Bearer {AI_API_KEY}"},
        json={
            "model": AI_MODEL,
            "messages": messages,
            "temperature": 0.85,
            "max_tokens": 48,
        },
    )
    response.raise_for_status()
    data = response.json()
    answer = short_reply(data["choices"][0]["message"]["content"])
    histories[user_id].append({"role": "user", "content": text[:1200]})
    histories[user_id].append({"role": "assistant", "content": answer})
    return answer


async def delayed_reply(event, user_id: int, text: str):
    try:
        await asyncio.sleep(random.randint(60, 180))
        # Do not reply if the sender has already received a newer answer.
        if time.monotonic() - last_user_reply[user_id] < 55:
            return
        answer = await ask_ai(user_id, text)
        await event.reply(answer, link_preview=False)
        last_user_reply[user_id] = time.monotonic()
    except asyncio.CancelledError:
        raise
    except Exception:
        log.exception("Could not generate/send Payal reply")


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

    engaged_users.add(sender.id)
    now = time.monotonic()
    if now - last_user_reply[sender.id] < 90:
        return

    previous = pending_replies.pop(sender.id, None)
    if previous and not previous.done():
        previous.cancel()
    task = asyncio.create_task(delayed_reply(event, sender.id, event.raw_text))
    pending_replies[sender.id] = task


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
