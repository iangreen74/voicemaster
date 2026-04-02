# VoiceMaster — Personal Voice-to-Text

A local voice dictation app built on OpenAI Whisper. Speak, pause, think,
then copy clean paragraphs. Designed for hands-free use.

## Requirements

- Python 3.10+
- Linux with a display (X11 or Wayland)
- Microphone

## Setup (first time)

```bash
# System dependencies (Ubuntu/Debian)
sudo apt-get install -y python3-tk portaudio19-dev

# Then run setup
chmod +x setup.sh && ./setup.sh
```

## Launch

```bash
./run.sh
```

First launch downloads the Whisper tiny.en model (~150MB).

## Controls

| Key | Action |
|-----|--------|
| Space | Start / stop recording |
| Enter | Commit paragraph |
| Ctrl+C | Copy all text |
| Clear button | Wipe and start over |
| Escape | Quit |

## How to use

1. Press Space to start recording
2. Speak naturally — pause when you need to think
3. Press Space to stop
4. Review the transcribed text
5. Press Enter to commit as a paragraph
6. Repeat until you have what you need
7. Ctrl+C to copy everything
8. Paste wherever you need it

## Notes

- Uses `faster-whisper` (tiny.en model) — runs fully locally, no API key needed
- Model downloads to ~/.cache/huggingface/ on first run
- Audio captured at 16kHz mono (optimal for Whisper)
