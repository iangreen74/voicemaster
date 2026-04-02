#!/usr/bin/env python3
"""
voice-to-text — personal dictation tool
Space = start/stop  |  Enter = commit paragraph  |  Cmd+C = copy
"""

import tkinter as tk
from tkinter import font as tkfont
import threading
import queue
import time
import numpy as np
import sounddevice as sd
import pyperclip
import sys
import os

# ── lazy-load whisper so the UI opens instantly ───────────────────────────────
_model = None
_model_lock = threading.Lock()

def get_model():
    global _model
    with _model_lock:
        if _model is None:
            from faster_whisper import WhisperModel
            _model = WhisperModel("tiny.en", device="cpu", compute_type="int8")
    return _model


# ── audio constants ───────────────────────────────────────────────────────────
SAMPLE_RATE   = 16000
CHANNELS      = 1
CHUNK_SECONDS = 0.1          # process audio in 100ms chunks
SILENCE_DB    = -40          # dB threshold below which we consider silence
SILENCE_GAP   = 1.8          # seconds of silence → auto-commit sentence


def rms_db(data: np.ndarray) -> float:
    rms = np.sqrt(np.mean(data ** 2)) if len(data) else 0.0
    return 20 * np.log10(max(rms, 1e-9))


# ── main app ──────────────────────────────────────────────────────────────────
class VoiceApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Voice → Text")
        self.root.geometry("720x680")
        self.root.resizable(True, True)
        self.root.configure(bg="#1a1a1a")

        # state
        self.recording   = False
        self.audio_buf   = []
        self.audio_q     = queue.Queue()
        self.paragraphs  = []         # committed paragraphs
        self.live_text   = ""         # in-progress transcription
        self.last_sound  = 0.0        # timestamp of last non-silent audio
        self.model_ready = False

        self._build_ui()
        self._bind_keys()
        self._load_model_bg()

    # ── UI ────────────────────────────────────────────────────────────────────
    def _build_ui(self):
        BG      = "#1a1a1a"
        PANEL   = "#242424"
        ACCENT  = "#00C48C"
        TEXT    = "#e8e8e8"
        MUTED   = "#666666"
        LIVE_FG = "#00C48C"

        root = self.root

        # ── top status bar ─────────────────────────────────────────────────
        top = tk.Frame(root, bg=BG, pady=12)
        top.pack(fill="x", padx=20)

        self.status_dot = tk.Label(top, text="●", fg=MUTED, bg=BG,
                                   font=("Helvetica", 18))
        self.status_dot.pack(side="left")

        self.status_lbl = tk.Label(top, text="  Loading model…", fg=MUTED,
                                   bg=BG, font=("Helvetica", 13))
        self.status_lbl.pack(side="left")

        # ── main text area ─────────────────────────────────────────────────
        frame = tk.Frame(root, bg=PANEL, bd=0)
        frame.pack(fill="both", expand=True, padx=20, pady=(0, 6))

        scroll = tk.Scrollbar(frame, bg=PANEL, troughcolor=PANEL,
                               relief="flat", bd=0)
        scroll.pack(side="right", fill="y")

        self.text = tk.Text(
            frame,
            bg=PANEL, fg=TEXT,
            insertbackground=ACCENT,
            selectbackground="#00C48C44",
            font=("Georgia", 15),
            wrap="word",
            relief="flat",
            bd=0,
            padx=20, pady=16,
            spacing2=4, spacing3=8,
            yscrollcommand=scroll.set,
            cursor="arrow",
        )
        self.text.pack(fill="both", expand=True)
        scroll.config(command=self.text.yview)

        # tags
        self.text.tag_config("committed", foreground=TEXT)
        self.text.tag_config("live",      foreground=LIVE_FG)
        self.text.tag_config("sep",       foreground="#333333")

        # read-only except for our own inserts
        self.text.bind("<Key>", lambda e: "break")
        self.text.bind("<BackSpace>", lambda e: "break")

        # ── bottom controls ────────────────────────────────────────────────
        bottom = tk.Frame(root, bg=BG, pady=10)
        bottom.pack(fill="x", padx=20)

        btn_cfg = dict(relief="flat", bd=0, padx=18, pady=8,
                       font=("Helvetica", 12, "bold"), cursor="hand2")

        self.rec_btn = tk.Button(
            bottom, text="▶  Start  [Space]",
            bg=ACCENT, fg="#0a0a0a",
            activebackground="#00a879", activeforeground="#0a0a0a",
            command=self.toggle_recording,
            **btn_cfg
        )
        self.rec_btn.pack(side="left")

        tk.Button(
            bottom, text="↵  New paragraph  [Enter]",
            bg="#2e2e2e", fg=TEXT,
            activebackground="#3a3a3a", activeforeground=TEXT,
            command=self.commit_paragraph,
            **btn_cfg
        ).pack(side="left", padx=(10, 0))

        tk.Button(
            bottom, text="⎘  Copy all",
            bg="#2e2e2e", fg=TEXT,
            activebackground="#3a3a3a", activeforeground=TEXT,
            command=self.copy_all,
            **btn_cfg
        ).pack(side="left", padx=(10, 0))

        tk.Button(
            bottom, text="✕  Clear",
            bg="#2e2e2e", fg=MUTED,
            activebackground="#3a3a3a", activeforeground=TEXT,
            command=self.clear_all,
            **btn_cfg
        ).pack(side="right")

        # ── word count ─────────────────────────────────────────────────────
        self.word_lbl = tk.Label(root, text="0 words", fg=MUTED, bg=BG,
                                 font=("Helvetica", 11))
        self.word_lbl.pack(pady=(0, 8))

    def _bind_keys(self):
        self.root.bind("<space>",   lambda e: self.toggle_recording())
        self.root.bind("<Return>",  lambda e: self.commit_paragraph())
        self.root.bind("<Escape>",  lambda e: self.root.quit())
        self.root.bind("<Command-c>", lambda e: self.copy_all())
        self.root.bind("<Command-a>", lambda e: self.select_all())

    # ── model load ────────────────────────────────────────────────────────────
    def _load_model_bg(self):
        def _load():
            get_model()
            self.model_ready = True
            self.root.after(0, self._on_model_ready)
        threading.Thread(target=_load, daemon=True).start()

    def _on_model_ready(self):
        self.status_dot.config(fg="#555555")
        self.status_lbl.config(text="  Ready — press Space to start")

    # ── recording ─────────────────────────────────────────────────────────────
    def toggle_recording(self):
        if not self.model_ready:
            return
        if self.recording:
            self._stop_recording()
        else:
            self._start_recording()

    def _start_recording(self):
        self.recording = True
        self.audio_buf = []
        self.last_sound = time.time()
        self.rec_btn.config(text="■  Stop  [Space]", bg="#FF4444",
                             activebackground="#cc3333")
        self.status_dot.config(fg="#FF4444")
        self.status_lbl.config(text="  Recording…")

        self._stream = sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=CHANNELS,
            dtype="float32",
            blocksize=int(SAMPLE_RATE * CHUNK_SECONDS),
            callback=self._audio_callback,
        )
        self._stream.start()
        self._process_thread = threading.Thread(
            target=self._process_audio_loop, daemon=True)
        self._process_thread.start()

    def _stop_recording(self):
        self.recording = False
        if hasattr(self, "_stream"):
            self._stream.stop()
            self._stream.close()
        self.rec_btn.config(text="▶  Start  [Space]", bg="#00C48C",
                             activebackground="#00a879")
        self.status_dot.config(fg="#555555")
        self.status_lbl.config(text="  Stopped")
        # flush remaining audio
        if self.audio_buf:
            self._transcribe_buf(list(self.audio_buf))
            self.audio_buf = []

    def _audio_callback(self, indata, frames, time_info, status):
        chunk = indata[:, 0].copy()
        db    = rms_db(chunk)
        if db > SILENCE_DB:
            self.last_sound = time.time()
        self.audio_buf.extend(chunk.tolist())
        self.audio_q.put(("chunk", db))

    def _process_audio_loop(self):
        """Background: periodically transcribe buffered audio."""
        last_transcribe = time.time()
        while self.recording:
            time.sleep(0.4)
            now     = time.time()
            silence = now - self.last_sound

            # Transcribe every 3s of audio or on long silence
            if now - last_transcribe >= 3.0 or silence >= SILENCE_GAP:
                if len(self.audio_buf) > SAMPLE_RATE * 0.5:   # >0.5s audio
                    buf = list(self.audio_buf)
                    self.audio_buf = []
                    last_transcribe = now
                    text = self._transcribe(buf)
                    if text:
                        if silence >= SILENCE_GAP:
                            # long pause → add sentence to live text
                            self.live_text = (self.live_text + " " + text).strip()
                            self.root.after(0, self._refresh_display)
                        else:
                            self.root.after(0, self._update_live, text)

    def _transcribe(self, buf: list) -> str:
        try:
            audio = np.array(buf, dtype=np.float32)
            model = get_model()
            segs, _ = model.transcribe(audio, language="en",
                                        beam_size=1, best_of=1,
                                        vad_filter=True)
            return " ".join(s.text.strip() for s in segs).strip()
        except Exception as e:
            return ""

    def _transcribe_buf(self, buf):
        text = self._transcribe(buf)
        if text:
            self.live_text = (self.live_text + " " + text).strip()
            self.root.after(0, self._refresh_display)

    # ── text management ───────────────────────────────────────────────────────
    def _update_live(self, fragment: str):
        self.live_text = (self.live_text + " " + fragment).strip()
        self._refresh_display()

    def _refresh_display(self):
        self.text.config(state="normal")
        self.text.delete("1.0", "end")

        for i, para in enumerate(self.paragraphs):
            if i:
                self.text.insert("end", "\n", "sep")
            self.text.insert("end", para + "\n", "committed")

        if self.live_text:
            if self.paragraphs:
                self.text.insert("end", "\n", "sep")
            self.text.insert("end", self.live_text, "live")

        self.text.see("end")
        self._update_wordcount()

    def commit_paragraph(self):
        """Move live text into committed paragraphs."""
        if not self.live_text.strip():
            return
        text = self.live_text.strip()
        # capitalise first letter
        if text and text[0].islower():
            text = text[0].upper() + text[1:]
        # ensure ends with punctuation
        if text and text[-1] not in ".!?":
            text += "."
        self.paragraphs.append(text)
        self.live_text = ""
        self._refresh_display()

    def copy_all(self):
        committed = "\n\n".join(self.paragraphs)
        live      = self.live_text.strip()
        all_text  = (committed + "\n\n" + live).strip() if live else committed
        if all_text:
            pyperclip.copy(all_text)
            self.status_lbl.config(text="  Copied to clipboard ✓")
            self.root.after(2000, lambda: self.status_lbl.config(
                text="  Ready — press Space to start" if not self.recording else "  Recording…"))

    def select_all(self):
        self.text.tag_add("sel", "1.0", "end")

    def clear_all(self):
        self.paragraphs  = []
        self.live_text   = ""
        self.audio_buf   = []
        self._refresh_display()

    def _update_wordcount(self):
        all_text = " ".join(self.paragraphs) + " " + self.live_text
        words    = len(all_text.split())
        self.word_lbl.config(text=f"{words} word{'s' if words != 1 else ''}")


# ── entry point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    root = tk.Tk()
    app  = VoiceApp(root)
    root.mainloop()
