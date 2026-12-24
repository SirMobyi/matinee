---
description: Set up Matinee (opens a page for your free Gemini key, checks local tools)
allowed-tools: Bash(python3:*)
---

1. Run this and read the result:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/watch-video/scripts/watch.py" check
```

2. If the Gemini key is missing or rejected, or the user wants to replace it, tell them a setup page is about to open in their browser. It has a button to Google AI Studio, where they create a free key, and a box to paste it into. Then run this with a Bash timeout of 600000. It opens the page and finishes when a key is saved:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/watch-video/scripts/watch.py" setup
```

If it prints an address instead of opening a page, give the user that address. If no browser is available, for example over SSH, give them the same command with `--terminal` added and the full path filled in, to run in their own terminal.

3. Tell the user in plain words what works and what is missing. If a local tool is missing, say what it is for and offer the install command for their system (on macOS: `brew install ffmpeg yt-dlp whisper-cpp`). Whisper also needs a model file: `ggml-small.en.bin` for English or `ggml-small.bin` for other languages, from https://huggingface.co/ggerganov/whisper.cpp, saved in `~/.cache/matinee/`. Ask before installing or downloading anything.

Never ask for the key in the chat. If the user pastes one anyway, don't use it: suggest they delete it and create a new one, because it is now in the chat history.
