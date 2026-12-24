# Matinee

[![tests](https://github.com/SirMobyi/matinee/actions/workflows/tests.yml/badge.svg)](https://github.com/SirMobyi/matinee/actions/workflows/tests.yml)

Matinee is a Claude Code plugin that answers questions about videos. Paste a link or file path into Claude Code and ask, for example:

> What happens in this video? https://www.youtube.com/watch?v=...

> At what point does the logo appear in ~/Desktop/edit.mp4?

Google's Gemini watches public videos, including the sound, and Claude answers from its report. It runs on a free Gemini key. Videos on your computer are not sent to Google. For those, Claude looks at still frames and reads a transcript made on your machine.

## Install

You need [Claude Code](https://code.claude.com/docs) and Python 3.9 or later. Run both commands:

```bash
claude plugin marketplace add SirMobyi/matinee
```

```bash
claude plugin install matinee@matinee
```

Then start a new Claude Code session. A setup page opens in your browser:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/setup-dark.jpg">
  <img src="docs/setup-light.jpg" width="560" alt="The setup page, with a button that opens Google AI Studio and a box to paste the key into">
</picture>

Use the button to open Google AI Studio and create a free key. Paste the key into the setup page. Matinee checks the key with Google and saves it in your Mac's Keychain, or in a file only you can read on other systems. The key never appears in the chat.

To reopen the setup page or replace the key, type `/matinee:setup`.

### Tools for videos on your computer

YouTube links work without these tools. Install them for private files, links to other sites, and cases when Gemini is unavailable. Matinee also uses `yt-dlp` to check the length of YouTube videos so it can handle long videos differently.

```bash
brew install ffmpeg yt-dlp whisper-cpp
```

To transcribe speech, you also need a [Whisper model file](https://huggingface.co/ggerganov/whisper.cpp) in `~/.cache/matinee/`. Use `ggml-small.en.bin` for English or `ggml-small.bin` for other languages. Run `/matinee:setup` to see what is missing.

## Where your video goes

| Video | What happens |
|---|---|
| YouTube link | Gemini opens the link |
| Public post on Instagram, TikTok, X, Reddit, Facebook or Bilibili | Downloaded without a login, then sent to Gemini |
| Link to any other site | Downloaded without a login and handled on your computer; not sent to Google |
| File on your computer | Handled on your computer; not sent to Google |
| YouTube link or public post, when Gemini is busy or over its limit | A second Gemini model tries, then your computer |

With a free key, Google can use what you send to improve its products, and [people may review it](https://ai.google.dev/gemini-api/terms). Your question is sent along with the video. To send a private file to Gemini, tell Claude that the video may go to Google.

When your computer handles a video, the still frames and transcript are sent to Claude, like anything else you show it.

## Options

Ask in plain words and Claude picks the option.

| You say | Option |
|---|---|
| "Check for flashes or quick cuts" | `--fast` |
| "Only look at 1:15 to 2:00" | `--start 1:15 --end 2:00` |
| "Give me the full transcript" | `--transcript` |
| "Don't send this anywhere" | `--local` |

## How long it takes

These are single runs on one connection. Gemini is slower when it is busy.

| Video | Time |
|---|---|
| 45-second file, handled on a Mac | 9 seconds |
| 30 seconds of a YouTube video | 21 seconds |
| 19-minute YouTube video | 57 seconds |
| 1-hour YouTube talk | 29 seconds, using a faster model and fewer frames |

## Limits

- Gemini normally checks one frame per second, so it can miss shorter events. `--fast` checks up to five frames per second.
- Videos over 5 minutes are summarized by section. For videos over 20 minutes, fewer frames are checked and exact times can be wrong. Ask about a shorter part to confirm a time.
- If Gemini is unavailable, links over 20 minutes stop with a message because processing them on your computer is slow.
- The local method can detect when music or a sound effect plays, but not identify it.
- Google limits free use to 8 hours of YouTube video a day, and public videos only.
- Instagram and TikTok often block downloads without a login. Download the video yourself and give Claude the file.
- Matinee has only been used on macOS so far. Automated tests also run on Linux and Windows.

## How it works

| Path | What it does |
|---|---|
| [`skills/watch-video/SKILL.md`](skills/watch-video/SKILL.md) | Tells Claude when to use Matinee and how to read the result |
| [`skills/watch-video/scripts/watch.py`](skills/watch-video/scripts/watch.py) | Picks the route, calls Gemini, and handles videos locally |
| [`skills/watch-video/scripts/setup_page.py`](skills/watch-video/scripts/setup_page.py) | Serves the setup page, only to your own computer |
| [`hooks/hooks.json`](hooks/hooks.json) | Opens the setup page once, in the first session after installing |

The scripts use only Python's standard library. To choose other Gemini models, set `MATINEE_MODELS` to a comma-separated list.

Run the tests with:

```bash
python3 -m unittest discover tests
```

## Remove

```bash
claude plugin uninstall matinee@matinee
```

This leaves your key in place. On a Mac, delete it with:

```bash
security delete-generic-password -s gemini-api-key
```

On other systems, delete `~/.config/matinee/key`. You can also revoke the key in Google AI Studio.

## License

[MIT](LICENSE)
