# hub

Send a Slack message from your phone and have the right assistant answer it.
The hub runs on your own Linux machine and answers only you.

| Topic | Who answers |
|---|---|
| Studying, shopping, photo and video edits | Gemini |
| Clothes, outfits, Instagram reels | Muse |
| Research questions | ChatGPT Astra |
| Coding | Claude Opus |
| Everything else | Claude Sonnet |

You don't need all of them. The ones you skip just say they aren't connected.

## What you need

- Linux with systemd (tested on Fedora 44) and Python 3.12 or newer
- `bubblewrap` and `socat` for the coding sandbox, `ffmpeg` for photos and videos
- The command line tools of the services you want, installed on the same machine:
  `claude` (Claude Code), `codex` (ChatGPT), `agy` (Gemini, Google Antigravity)
- A Slack workspace where you may add apps. A free one of your own is best.

## Install

```
git clone <this repo> hub
cd hub
./install.sh
```

This creates a virtualenv, adds the `hub` command to `~/.local/bin` and starts a
service that also comes back after a reboot. You don't need root.

## Connect Slack

1. Open https://api.slack.com/apps, click **Create New App**, then **From a manifest**.
2. Pick your workspace and paste the contents of `slack-manifest.json`.
3. Under **OAuth & Permissions**, install the app and copy the bot token (`xoxb-...`).
4. Under **Basic Information**, find **App-Level Tokens**, generate one with the scope
   `connections:write` and copy it.
5. In Slack, open your profile, click the three dots and copy your member ID (`U...`).
6. Run `hub setup` and paste the values. Tokens stay invisible while you paste.

The app token comes in two kinds. One starts with `xapp-` and never expires. The other
starts with `xoxe.xapp-`, lasts 12 hours and comes with a refresh token. If you have the
second kind, setup also asks for the refresh token, the client ID and the client secret,
and the hub renews the token on its own.

When it works, the bot writes to you in Slack.

## Log in to the assistants

```
hub login claude
hub login chatgpt
hub login gemini
hub secret muse      # Muse needs an API key
hub secret gemini    # optional, for edits that need new pixels
hub status
```

All of these work over SSH. The hub messages you in Slack when a login runs out.

## Use it

Just write. The hub looks for keywords and asks Claude Sonnet when it isn't sure.
To choose yourself, start the message with a name:

```
gemini: explain Bayes' theorem with an example
astra: recent papers on 3D reconstruction
code in myproject: why does the login test fail?
```

Answer in a thread to continue the conversation. Send a photo or video with a request
like "trim to the first 5 seconds" to edit it. Send a photo with "add to wardrobe" to
save it for outfit questions.

Other messages it understands: `help`, `status`, `projects`, `stop`.

### Coding on your projects

Add each project once, on the machine:

```
hub project myproject ~/code/myproject
```

The assistant first reads the code and sends a plan. Nothing changes until you tap
**Approve and run**.

## Commands

| Command | What it does |
|---|---|
| `hub setup` | connect Slack |
| `hub login NAME` | log in to `claude`, `chatgpt` or `gemini` |
| `hub secret NAME` | save an API key for `gemini` or `muse` |
| `hub project NAME PATH` | allow coding in a folder |
| `hub status` | show what is connected |
| `hub unlock` | unlock the desktop keyring over SSH |
| `hub ask NAME TEXT` | ask from the terminal |
| `hub route TEXT` | show who would answer a message |
| `hub logs`, `hub restart` | look at or restart the service |

## Use it from other tools

`mcp_server.py` is an MCP server that offers the same assistants and a Slack notification:

```
claude mcp add --scope user hub -- "$PWD/venv/bin/python" "$PWD/mcp_server.py"
codex mcp add hub -- "$PWD/venv/bin/python" "$PWD/mcp_server.py"
```

Through MCP, Gemini works only with an API key. Google's forum guidance is that other
agents shouldn't pass work to a personal login.

## Security

- The hub connects out to Slack. It opens no port.
- Only the member ID you entered gets an answer.
- Tokens and keys are encrypted with `systemd-creds` in `~/.config/credstore.encrypted`.
  They are never written to this folder.
- Code runs in a sandbox that sees one project and reaches only PyPI and npm.
- Messages that look like a password or key are not passed on.
- Chats are kept in `~/.local/share/hub` and deleted after 30 days. The assistants keep
  their own history as well.

Anyone with root on the machine can still read your data, so think twice on a shared one.

## When something goes wrong

- **No answer in Slack:** check `hub status`, then `hub logs`.
- **Slack rejects a token:** run `hub setup` again. Press Enter to keep a saved token.
- **Gemini stops after a reboot:** its login is in the desktop keyring. Run `hub unlock`.
- **"I don't know the project":** add it with `hub project`.

## Files

| File | Purpose |
|---|---|
| `hub.py` | the service: routing, assistants, Slack |
| `cli.py`, `hub` | the `hub` command |
| `slack_token.py` | encrypted storage and token renewal |
| `mcp_server.py` | MCP server |
| `install.sh`, `hub.service` | installation |
| `tests/` | tests, run with `venv/bin/python -m unittest discover tests` |

## License

MIT, see [LICENSE](LICENSE).
