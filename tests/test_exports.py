import csv
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PySide6.QtWidgets import QApplication
from docx import Document
from pypdf import PdfReader
import pysubs2
from jobs import Job
from exports import export

APP=QApplication.instance() or QApplication([])
EDIT="Corrected speech, after one hour.\nیہ اردو کا جملہ ہے۔ LocalScribe 123"


class Formats(unittest.TestCase):
    def test_inline_word_times(self):
        from app import Window
        from inline_transcript import reading_paragraphs, marker
        self.assertEqual(marker(754.99), "(12:34)")
        edited = dict(start=0, end=3, text="Edited speech test",
                      words=[(0, 1, " Original"), (1, 2, " long"),
                             (2, 2.5, " speech"), (2.5, 3, " test")])
        self.assertEqual(reading_paragraphs([edited]), ["(0:00) Edited speech test"])
        words = [(0.3, 2.0, " At"), (2.0, 4.9, " Ravenite"),
                 (5.08, 7.0, " Social"), (7.0, 8.4, " Club.")]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            job = Job(folder / "sample.sqlite")
            job.save(model="base", language="en", source=str(folder/"sample.wav"))
            job.commit_chunk([(0.3, 8.4, "At Ravenite Social Club.", words),
                              (3723.98, 3725.1, "It continued.", [(3723.98,3725.1," It continued.")])])
            job.edit(1, "At Ravenite Social Club!")
            expected = ["(0:00) At Ravenite (0:05) Social Club!", "(1:02:03) It continued."]
            self.assertEqual(reading_paragraphs(job.rows()), expected)
            window = Window()
            window.attach(job.path)
            self.assertEqual(window.preview.toPlainText(), "\n\n".join(expected))
            window.close()
            for ext in ("txt","docx","pdf"):
                target = folder / ("sample."+ext)
                export(target, job.rows(), job.state(), True)
                if ext == "txt":
                    self.assertEqual(target.read_text(encoding="utf-8").split("\n\n"),
                                     [expected[0],expected[1]+"\n"])
                elif ext == "docx":
                    self.assertEqual([p.text for p in Document(target).paragraphs], expected)
                else:
                    content = " ".join(PdfReader(target).pages[0].extract_text().split())
                    for paragraph in expected:
                        self.assertIn(paragraph, content)
            job.close()

    def test_short_timestamps(self):
        from inline_transcript import reading_paragraphs
        from core import SHORT_TIMES
        rows, at = [], 0.0
        for n in range(60):
            words = []
            for i in range(12):
                words.append((at, at+.35, f" word{i}" + ("." if i == 11 else "")))
                at += .4
            rows.append(dict(start=words[0][0], end=words[-1][1], words=words,
                             text="".join(w[2] for w in words).strip()))
        paragraphs = reading_paragraphs(rows, True)
        shown = [int(m)*60+int(s) for m, s in re.findall(r"\((\d+):(\d\d)\)", " ".join(paragraphs))]
        gaps = [b-a for a, b in zip(shown, shown[1:])]
        self.assertTrue(all(2 <= g <= 4 for g in gaps), gaps)
        for size in (2, 4):
            self.assertAlmostEqual(gaps.count(size)/len(gaps), .5, delta=.05)
        self.assertTrue(all(p.startswith("(") for p in paragraphs))
        self.assertGreater(len(paragraphs), 5)
        # Only the markers differ from the text of the first mode.
        plain = lambda ps: re.sub(r"\(\d+:\d\d\)", "", " ".join(ps)).split()
        self.assertEqual(plain(paragraphs), plain(reading_paragraphs(rows)))
        # Silence, edits, line breaks and missing word times keep the limit.
        rows[5]["text"] = "Completely new sentence\nwith a line break."
        rows[9]["words"] = []
        for row in rows[20:]:
            row["start"] += 23.3
            row["end"] += 23.3
            row["words"] = [(a+23.3, b+23.3, w) for a, b, w in row["words"]]
        paragraphs = reading_paragraphs(rows, True)
        shown = [int(m)*60+int(s) for m, s in re.findall(r"\((\d+):(\d\d)\)", " ".join(paragraphs))]
        self.assertEqual({b-a for a, b in zip(shown, shown[1:])} - {2, 3, 4}, set())
        with tempfile.TemporaryDirectory() as tmp:
            for ext in ("txt", "docx", "pdf", "json", "csv", "srt", "vtt"):
                target = Path(tmp)/("short."+ext)
                export(target, rows, dict(model=SHORT_TIMES, language="en"), True)
                if ext == "txt":
                    self.assertEqual(target.read_text(encoding="utf-8"), "\n\n".join(paragraphs)+"\n")
                elif ext == "docx":
                    self.assertEqual([p.text for p in Document(target).paragraphs], paragraphs)
                elif ext == "pdf":
                    content = " ".join(" ".join(p.extract_text() for p in PdfReader(target).pages).split())
                    self.assertIn(paragraphs[0], content)
                elif ext == "csv":
                    with target.open(encoding="utf-8", newline="") as f:
                        self.assertEqual(" ".join(r["text"] for r in csv.DictReader(f)).split(), plain(paragraphs))
                else:
                    if ext == "json":
                        data = json.loads(target.read_text(encoding="utf-8"))
                        self.assertEqual(data["model"], "base")
                        cues = [(r["start"], r["end"], r["text"]) for r in data["segments"]]
                    else:
                        cues = [(c.start/1000, c.end/1000, c.plaintext) for c in pysubs2.load(str(target))]
                    self.assertTrue(all(2 <= b-a <= 4 for a, b, _ in cues), cues)
                    self.assertTrue(all(a[1] <= b[0] for a, b in zip(cues, cues[1:])))
                    self.assertEqual(" ".join(c[2] for c in cues).split(), plain(paragraphs))

    def test_switching_modes_reuses_transcript(self):
        from app import Window
        from core import SHORT_TIMES
        words = [(i*.5, i*.5+.4, f" word{i}") for i in range(60)]
        with tempfile.TemporaryDirectory() as tmp:
            job = Job(Path(tmp)/"job.sqlite")
            job.save(model="base", language="", source=str(Path(tmp)/"a.wav"), complete=True)
            job.commit_chunk([(0, 29.9, "".join(w[2] for w in words).strip(), words)])
            window = Window()
            window.attach(job.path)
            first = window.preview.toPlainText()
            self.assertIn("(0:05)", first)
            window.mode.setCurrentIndex(window.mode.findData(SHORT_TIMES))
            self.assertTrue(window.preview.toPlainText().startswith("(0:00) word0 word1 word2 word3 (0:02)"))
            self.assertEqual(job.state()["model"], SHORT_TIMES)
            window.mode.setCurrentIndex(window.mode.findData("small"))
            self.assertEqual(job.state()["model"], SHORT_TIMES)
            window.mode.setCurrentIndex(window.mode.findData("base"))
            self.assertEqual(window.preview.toPlainText(), first)
            window.close()
            job.close()

    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            job=Job(folder/"job.sqlite")
            job.save(model="base",language="ur")
            job.commit_chunk([(3601.234,3609.567,"OLD TEXT")],offset=1)
            job.edit(1,EDIT)
            job.close()
            job=Job(folder/"job.sqlite")
            rows,state=job.rows(),job.state()
            for ext in ("srt","vtt","csv","json","txt","pdf","docx"):
                for timed in ((False,True) if ext in ("txt","pdf","docx") else (True,)):
                    target=folder/("export."+ext)
                    export(target,rows,state,timed)
                    if ext in ("srt","vtt"):
                        cues=pysubs2.load(str(target),encoding="utf-8")
                        self.assertEqual((cues[0].start,cues[-1].end),(3601234,3609567))
                        text=" ".join(c.plaintext for c in cues)
                        self.assertIn("یہ اردو",text)
                    elif ext=="csv":
                        with target.open(encoding="utf-8",newline="") as f:
                            record=next(csv.DictReader(f))
                        self.assertEqual(record,dict(start="01:00:01.234",end="01:00:09.567",text=EDIT))
                        text=record["text"]
                    elif ext=="json":
                        data=json.loads(target.read_text(encoding="utf-8"))
                        self.assertEqual((data["language"],data["model"]),("ur","base"))
                        self.assertEqual(data["segments"],[dict(start=3601.234,end=3609.567,text=EDIT)])
                        text=data["segments"][0]["text"]
                    elif ext=="pdf":
                        text=PdfReader(target).pages[0].extract_text().replace("\t"," ")
                    elif ext=="docx":
                        text="\n".join(p.text for p in Document(target).paragraphs)
                        self.assertIn(EDIT,text.replace("\n\n","\n"))
                        with zipfile.ZipFile(target) as archive:
                            self.assertIn("word/fonts/font2.odttf",archive.namelist())
                            self.assertIn(b"embedRegular",archive.read("word/fontTable.xml"))
                    else:
                        text=target.read_text(encoding="utf-8")
                        self.assertIn(EDIT,text.replace("\n\n","\n"))
                    self.assertIn("Corrected",text)
                    self.assertNotIn("OLD TEXT",text)
                    if ext in ("txt","pdf","docx"):
                        self.assertEqual("(1:00:01)" in text,timed)
            job.close()
            # Check automatic document pagination and subtitle wrapping.
            export(folder/"long.pdf",rows*150,state,True)
            self.assertGreater(len(PdfReader(folder/"long.pdf").pages),2)
            export(folder/"long.docx",rows*150,state,True)
            self.assertGreaterEqual(len(Document(folder/"long.docx").paragraphs),150)
            sample=[dict(start=3601,end=3631,text="many long spoken words "*35)]
            export(folder/"long.srt",sample,state)
            cues=pysubs2.load(str(folder/"long.srt"))
            self.assertGreater(len(cues),2)
            self.assertTrue(all(len(c.plaintext.splitlines())<=2 for c in cues))
            self.assertTrue(all(a.end==b.start for a,b in zip(cues,cues[1:])))


if __name__=="__main__":
    unittest.main()
