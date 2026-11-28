# Payal — Telegram AI chat character

Payal is a concise Hindi/Hinglish AI character powered by an OpenAI-compatible chat API.

## Behaviour
- Operates only in group `-1003801913218` (configurable).
- Ignores all private messages and every other group.
- Replies only when someone mentions Payal or replies to one of Payal's messages.
- Waits a random 60–180 seconds before replying.
- Replies are kept to at most 10 words.
- After 3 minutes of group silence, may post a conversation starter; capped at one every 30 minutes.
- Identifies honestly as an AI character if asked.

## Setup
1. Keep your existing authorised Telethon session file on the server. Do not upload it to GitHub.
2. Copy `.env.example` to `.env`.
3. Fill in your existing Telegram API ID/hash and your DeepInfra API key.
4. Install dependencies: `pip install -r requirements.txt`.
5. Start from the repository root: `python -m userbot.main`.

The default session name is `userbot_session`. If your existing session uses a different name, set `TELETHON_SESSION` to its existing path/name. The session is not recreated or replaced by this application.

## AI cost
The default model is Meta Llama 3.1 8B on DeepInfra. Actual cost depends on prompt/history length and reply size. Keep conversation history short and set a provider spending limit. Prices and availability can change.

Never commit `.env`, API keys, or Telegram session files.
