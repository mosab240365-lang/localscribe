"""Generate two hours of silence and four spoken markers; kill and resume the real worker."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from jobs import Job, job_path

MARKERS = [(2,"The red apple is on the table","red apple"),
           (118.8,"Please carry the yellow basket across the river","yellow basket"),
           (3604,"The green garden is very quiet","green garden"),
           (7195,"The blue ocean is calm today","blue ocean")]


def generate(path):
    rate = 16000
    with subprocess.Popen(["ffmpeg","-loglevel","error","-y","-f","s16le","-ar",str(rate),
                           "-ac","1","-i","pipe:0",str(path)],stdin=subprocess.PIPE) as encoder:
        cursor = 0
        def silence(samples):
            while samples:
                count = min(samples,rate*5)
                encoder.stdin.write(bytes(2*count))
                samples -= count
        for at,text,_ in MARKERS:
            speech = subprocess.check_output(["ffmpeg","-loglevel","error","-f","lavfi","-i",
                f"flite=text={text}:voice=slt","-ar",str(rate),"-f","s16le","pipe:1"])
            silence(round(at*rate)-cursor)
            encoder.stdin.write(speech)
            cursor = round(at*rate)+len(speech)//2
        silence(7200*rate-cursor)
        encoder.stdin.close()
        assert encoder.wait()==0


def main():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"two-hours.flac"
        generate(path)
        job = Job(job_path(path,"base","en"))
        job.save(source=str(path),model="base",language="en")
        cmd = [sys.executable,str(ROOT/"worker.py"),str(job.path)]
        proc = subprocess.Popen(cmd)
        try:
            deadline = time.monotonic()+600
            while job.state().get("offset",0)<120*16000:
                assert proc.poll() is None and time.monotonic()<deadline,job.state()
                time.sleep(.05)
        finally:
            proc.kill()
            proc.wait()
        rows = job.rows()
        assert rows and "red apple" in rows[0]["text"].lower(), rows
        job.edit(rows[0]["id"],rows[0]["text"]+" [edited]")
        print("Cancelled at",job.state()["offset"]/16000,"seconds;",len(rows),"saved segments",flush=True)
        job.close()
        job = Job(job_path(path,"base","en"))
        subprocess.run(cmd,check=True)
        result=job.rows()
        print(result,flush=True)
        assert "[edited]" in result[0]["text"]
        for sec,_,marker in MARKERS:
            hits=[r for r in result if marker in r["text"].lower()]
            assert len(hits)==1 and abs(hits[0]["start"]-sec)<2, (marker,hits)
        assert job.state()["complete"] and job.state()["offset"]==7200*16000
        job.close()


if __name__=="__main__":
    main()
