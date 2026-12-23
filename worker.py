"""Background worker; progress and completed transcript share one transaction."""
import hashlib
import os
from pathlib import Path
import re
import sys
import time

from core import install_model, installed, model_name, models_root
from jobs import Job, job_paths
from media import RATE, windows


def normalize(word):
    return re.sub(r"[^\w]", "", word.casefold())


def reconcile(segments, left, core, right, old_tail, duration):
    """Keep whole crossing phrases; align overlapping words with the persisted tail."""
    groups = []
    for segment in segments:
        words = [(min(duration, left/RATE + w.start), min(duration, left/RATE + w.end), w.word)
                 for w in segment.words or []]
        phrase = []
        for word in words:
            if phrase and word[0]-phrase[-1][1] > 1.5:
                if phrase[0][0] < right/RATE:
                    groups.append(phrase)
                phrase = []
            phrase.append(word)
        if phrase and phrase[0][0] < right/RATE:
            groups.append(phrase)
    flat = [w for group in groups for w in group]
    cut = 0
    if core:
        cutoff = max(core/RATE, old_tail[-1][1] if old_tail else 0)
        while cut < len(flat) and (flat[cut][0]+flat[cut][1])/2 < cutoff:
            cut += 1
        # Recognition can shift times on the second pass. Match the longest
        # suffix around the previous speech endpoint, independent of user edits.
        for n in range(min(len(old_tail),len(flat),16),0,-1):
            target = [normalize(w[2]) for w in old_tail[-n:]]
            candidates = [j for j in range(n,len(flat)+1)
                          if abs(flat[j-1][1]-old_tail[-1][1]) < 1.25
                          and [normalize(w[2]) for w in flat[j-n:j]] == target]
            if candidates:
                cut = min(candidates,key=lambda j:abs(flat[j-1][1]-old_tail[-1][1]))
                break
    rows, tail = [], list(old_tail)
    for group in groups:
        fresh = group[cut:]
        cut = max(0,cut-len(group))
        if fresh:
            text = "".join(w[2] for w in fresh).strip()
            if text and fresh[-1][1] > fresh[0][0]:
                rows.append((fresh[0][0],fresh[-1][1],text,fresh))
                tail.extend(fresh)
    return rows,tail[-24:]


def run(job):
    import onnxruntime
    onnxruntime.disable_telemetry_events()
    from faster_whisper import WhisperModel
    state = job.state()
    path, mode, lang = Path(state["source"]), state["model"], state["language"]
    name = model_name(mode)
    job.save(phase="Checking recording", error="")
    if job.path not in job_paths(path,mode,lang):
        raise ValueError("The source file or settings changed. Choose the file to start a new job.")
    with path.open("rb") as f:
        digest = hashlib.file_digest(f,"sha256").hexdigest()
    if state.get("digest",digest) != digest:
        raise ValueError("The source contents changed. Restore the original recording to resume.")
    job.save(digest=digest)
    if state.get("complete"):
        job.save(phase="Finished")
        return
    root = models_root()
    if not installed(root/name):
        job.save(phase=f"Downloading {name}")
    try:
        folder = install_model(name,root)
    except OSError as exc:
        raise RuntimeError("Download interrupted. Check your connection and disk space, then retry.") from exc
    job.save(phase=f"Loading {name} on CPU")
    model = WhisperModel(str(folder),device="cpu",compute_type="int8",local_files_only=True)
    offset = state.get("offset",0)
    language = state.get("detected") or lang or None
    tail = state.get("tail",[])
    started = time.monotonic()
    job.save(phase="Transcribing")
    for left, core, right, samples, total in windows(path,offset):
        job.save(total=total)
        segments,info = model.transcribe(samples,language=language,task="transcribe",
                                          vad_filter=True,word_timestamps=True)
        rows,tail = reconcile(segments,left,core,right,tail,(left+len(samples))/RATE)
        if rows and not language:
            language = info.language
        offset = right
        job.commit_chunk(rows,offset=right,tail=tail,detected=language,total=total,
                         elapsed=state.get("elapsed",0)+time.monotonic()-started)
    if not offset:
        raise ValueError("No decodable audio samples.")
    job.save(complete=True,total=offset/RATE,phase="Finished")


def main(path):
    from filelock import FileLock, Timeout
    os.environ.update(HF_HUB_DISABLE_TELEMETRY="1",HF_HUB_DISABLE_XET="1",
                      HF_HUB_DISABLE_IMPLICIT_TOKEN="1",HF_HUB_DISABLE_PROGRESS_BARS="1")
    job = Job(path)
    try:
        with FileLock(str(path)+".lock",timeout=0):
            try:
                run(job)
            except Exception as exc:
                msg = str(exc)
                if isinstance(exc,MemoryError) or any(k in msg.lower() for k in ("bad_alloc","allocate","memory","paging file")):
                    msg = "Memory is low. Close other apps or select Cheetah / Fast, then click Transcribe."
                job.save(phase="Stopped",error=msg or type(exc).__name__)
                return 1
    except Timeout:
        return 2
    finally:
        job.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
