# Reacto

A Discord bot that adds emoji reactions to messages by itself, in the channels you choose.

![Reacto's emojis](emojis/preview.png)

## What it does

- Adds 1 to 3 emojis to every message, or one random emoji from a list of up to 10.
- Adds extra emojis only for some messages: text only, a keyword, or a picture, video or file. A channel can use several of these.
- Works for a channel, a thread, a forum or a whole category. Threads follow their channel.
- Has a cooldown for busy channels, and can skip chosen members and roles.
- Pauses and resumes without losing settings, and saves them to a backup file.

## Commands

You need the Manage Channels permission.

| Command | What it does |
|---|---|
| `/reacto setup` | Set the emojis for every message |
| `/reacto mode` | Add emojis for some messages only |
| `/reacto cooldown` | Limit how often a channel gets reactions |
| `/reacto ignore` | Skip a member or role. Run it again to undo |
| `/reacto pause` and `/reacto resume` | For the whole server or one channel |
| `/reacto list` | Show all settings |
| `/reacto clear` | Remove a channel's settings |
| `/reacto export` and `/reacto import` | Save and restore the settings |

## Run it yourself

You need Python 3.10 or newer.

1. Make an app in the [Discord Developer Portal](https://discord.com/developers/applications). On its Bot page, turn on **Message Content Intent**.
2. Invite it with the scopes `bot` and `applications.commands`, and the permissions View Channels, Read Message History, Add Reactions and Use External Emojis.
3. Copy `.env.example` to `.env` and put your bot's token in it. Never share that file.
4. Run:

```
pip install -r requirements.txt
python reacto.py
```

The bot sends its owner a private message when it joins or leaves a server.

Optional settings, such as where data is saved, are listed at the top of `reacto.py`.

**The bot's own emojis are optional.** Without them it uses normal ones. To use them, upload the `rx_` pictures from `emojis` on your app's Emojis page, then make `emoji_ids.json` with their IDs: `{"rx_ok": "123", ...}`.

## Tests

```
pip install pytest
python -m pytest
```

## Privacy

Message text is only checked to decide on a reaction. It is never saved. The [privacy policy](https://reacto-bot.netlify.app/privacy/) says exactly what is stored.

Help and questions: [support server](https://discord.gg/rRzhp3r4vb)
