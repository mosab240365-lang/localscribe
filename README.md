# LocalScribe

**[Download for Windows 10/11 x64](https://github.com/mosab240365-lang/localscribe/releases/download/v0.1.3/LocalScribe-Windows-x64.zip)**

1. Download **LocalScribe-Windows-x64.zip**.
2. Right-click the ZIP and choose **Extract All**.
3. Open **LocalScribe.exe** in the extracted LocalScribe folder. Keep the files together.

The download becomes available when the Windows release checks pass. Python, Qt, PyAV, CPU inference libraries and document fonts are bundled. No administrator access, separate FFmpeg installation, account or API key is required.

## Transcribe, edit and export

Choose an MP3, WAV, M4A, FLAC or MP4, select automatic detection or a spoken language, then click **Transcribe**. Choose Cheetah / Fast (base), Dolphin / Balanced (small, default) or Whale / Accurate (large-v3). **Cheetah / Fast, 2–4 sec timestamps** uses the same base model with timestamps strictly 2 to 4 seconds apart, about half 2 and half 4, in the transcript and every timed export. A longer silence gets timestamps of its own. Switching between the two Cheetah modes changes the timestamps of an existing transcript at once. The selected multilingual model downloads from Hugging Face once and works offline thereafter. Speech stays on this computer.

The progress display shows committed audio, total duration when available, elapsed time and an estimate after the first completed chunk. Decode uses roughly two-minute windows with eight seconds of context. Audio presentation times preserve silent stretches. Word alignment reconciles the shared context; recognition quality varies with the recording.

**Cancel** keeps completed chunks. After a restart, the last job reopens. Use **Reopen job** for an older recording, then **Transcribe** to continue. Keep the original file in place. Resume checks its path, size, modification time, content hash, language and model. A changed recording or model starts a separate job when chosen afresh. Work in the interrupted chunk is repeated.

The Transcript tab shows flowing paragraphs with inline markers such as **(0:05)** and **(1:02:03)**. Timestamped TXT, Word and PDF use the same layout. New jobs save Whisper word timings. Existing segments from v0.1.0 use their saved start times.

Open **Edit segments** and double-click a transcript row, correct its text and press **OK** to save. Choose a format and click **Export**. Completed portions can be exported during transcription or after cancellation. SRT and WebVTT split long cues; split times within an edited cue are proportional estimates. TXT, PDF and DOCX support optional timestamps. CSV and JSON retain complete segment text. JSON times are seconds.

Models and SQLite jobs (including edits) live under `%LOCALAPPDATA%\LocalScribe`. Window preferences use Windows user settings. Extract an upgrade to a new folder; keep the app-data folder. Treat saved jobs and exports as personal recordings data.

## Development

Use Python 3.12 x64. Install `requirements.txt` and run `python app.py`. On Windows install PyInstaller 6.16.0 and run `python packaging/build.py` for the portable ZIP. The Windows release workflow tests exports, extracts the ZIP to a clean directory, runs the packaged application and worker on synthesized speech, verifies edited SRT/PDF, then publishes v0.1.3.

For export checks install pypdf 6.1.3 and pysubs2 1.8.0 and run `python tests/test_exports.py`. To reproduce the two-hour CPU test on a development machine with FFmpeg's flite filter, run `python tests/long_run.py`. It creates temporary FLAC audio with four spoken markers, kills the worker after its first checkpoint, edits a line, resumes and checks the original media timestamps. Development-only FFmpeg is unnecessary for the application. Bundled font license and attribution are in `fonts/NOTICES`.
