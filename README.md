# voice-to-text

Personal voice dictation tool. Speak naturally, pause to think, copy clean
paragraphs when ready.

## Setup

```bash
cd ~/voice-to-text
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python3 app.py
```

First run downloads the Whisper model (~150MB, once only).

## Usage

- **Space** — start / stop recording
- **Enter** — commit current transcript as a paragraph
- **Cmd+A** — select all paragraphs
- **Cmd+C** — copy selected text
- **Clear** button — wipe everything and start over
- Silence for 2+ seconds auto-punctuates a sentence

## Notes

- Uses `faster-whisper` (tiny.en model) — runs fully locally, no API key needed
- Model downloads to ~/.cache/huggingface/ on first run
- Audio captured at 16kHz mono (optimal for Whisper)
