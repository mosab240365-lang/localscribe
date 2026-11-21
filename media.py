"""Stream overlapping windows on the media presentation timeline."""
import av
import numpy as np

RATE = 16000
CHUNK = 120 * RATE
CONTEXT = 8 * RATE


def windows(path, resume=0):
    with av.open(str(path)) as container:
        if not container.streams.audio:
            raise ValueError("This file has no audio track.")
        stream = container.streams.audio[0]
        origin = (container.start_time or 0) / av.time_base
        total = None
        if stream.duration is not None:
            total = max(0, float(((stream.start_time or 0) + stream.duration) * stream.time_base) - origin)
        elif container.duration is not None:
            total = container.duration / av.time_base
        left = max(0, resume - CONTEXT)
        if left > RATE * 4:
            try:
                container.seek(int((origin + left / RATE - 4) / stream.time_base), stream=stream)
            except av.error.FFmpegError:
                container.seek(0)
        converter = av.AudioResampler(format="s16", layout="mono", rate=RATE)
        def frames():
            for frame in container.decode(stream):
                yield from converter.resample(frame)
            yield from converter.resample(None)
        cursor = left
        def pieces():
            nonlocal cursor
            for pcm in frames():
                start = cursor if pcm.pts is None else round((float(pcm.pts * pcm.time_base) - origin) * RATE)
                while cursor < start:
                    count = min(start - cursor, RATE * 4)
                    cursor += count
                    yield bytes(2 * count)
                skip = max(0, cursor - start)
                if skip < pcm.samples:
                    cursor += pcm.samples - skip
                    yield pcm.to_ndarray().tobytes()[2*skip:]
        pending = bytearray()
        core = resume
        for piece in pieces():
            pending.extend(piece)
            while left + len(pending)//2 >= core + CHUNK + CONTEXT:
                right = core + CHUNK
                size = right + CONTEXT - left
                yield left, core, right, np.frombuffer(pending[:2*size], np.int16).astype(np.float32)/32768, total
                next_left = right - CONTEXT
                del pending[:2*(next_left-left)]
                left, core = next_left, right
        end = left + len(pending)//2
        if end > core:
            yield left, core, end, np.frombuffer(pending, np.int16).astype(np.float32)/32768, end/RATE
