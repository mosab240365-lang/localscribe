"""Shared paths, model installation and transcript formatting."""
import os
from pathlib import Path

MODES = (("Cheetah / Fast", "base"), ("Dolphin / Balanced", "small"),
         ("Whale / Accurate", "large-v3"),
         # Last, because the window remembers the selected mode by position.
         ("Cheetah / Fast, 2–4 sec timestamps", "base-2-4"))
SHORT_TIMES = "base-2-4"
FORMATS = "Media (*.mp3 *.wav *.m4a *.flac *.mp4)"
LANGUAGES = (("Automatic detection", ""), ("English", "en"), ("Urdu / اردو", "ur"),
             ("Arabic", "ar"), ("Chinese", "zh"), ("French", "fr"), ("German", "de"),
             ("Hindi", "hi"), ("Japanese", "ja"), ("Portuguese", "pt"), ("Spanish", "es"))
FILES = ("model.bin", "tokenizer.json", "config.json")


def model_name(mode):
    """The Whisper model behind a mode; one mode only changes the timestamps."""
    return "base" if mode == SHORT_TIMES else mode


def models_root():
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME")
    return (Path(base) if base else Path.home() / ".local/share") / "LocalScribe/models"


def installed(directory):
    return (directory / ".ready").is_file() and all(
        (directory / name).is_file() for name in FILES
    ) and any(directory.glob("vocabulary.*"))


def install_model(name, root):
    from filelock import FileLock
    from huggingface_hub import snapshot_download

    directory = root / name
    directory.mkdir(parents=True, exist_ok=True)
    with FileLock(str(directory / ".install.lock")):
        if not installed(directory):
            snapshot_download("Systran/faster-whisper-" + name, local_dir=directory,
                              allow_patterns=[*FILES, "vocabulary.*", "preprocessor_config.json"],
                              token=False)
            if not all((directory / f).is_file() for f in FILES) or not any(directory.glob("vocabulary.*")):
                raise OSError("Model files are incomplete.")
            (directory / ".ready").touch()
    return directory


def timestamp(seconds):
    total = round(seconds * 1000)
    minutes, ms = divmod(total, 60000)
    hours, minute = divmod(minutes, 60)
    sec, milli = divmod(ms, 1000)
    return f"{hours:02}:{minute:02}:{sec:02}.{milli:03}"


def segment_line(start, end, text):
    return f"[{timestamp(start)} – {timestamp(end)}]  {text.strip()}"
