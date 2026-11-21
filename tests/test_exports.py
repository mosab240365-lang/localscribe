import csv
import json
import os
from pathlib import Path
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
                        self.assertIn(EDIT,text)
                        with zipfile.ZipFile(target) as archive:
                            self.assertIn("word/fonts/font2.odttf",archive.namelist())
                            self.assertIn(b"embedRegular",archive.read("word/fontTable.xml"))
                    else:
                        text=target.read_text(encoding="utf-8")
                        self.assertIn(EDIT,text)
                    self.assertIn("Corrected",text)
                    self.assertNotIn("OLD TEXT",text)
                    if ext in ("txt","pdf","docx"):
                        self.assertEqual("01:00:01.234" in text,timed)
            job.close()
            # Check automatic document pagination and subtitle wrapping.
            export(folder/"long.pdf",rows*150,state,True)
            self.assertGreater(len(PdfReader(folder/"long.pdf").pages),2)
            export(folder/"long.docx",rows*150,state,True)
            self.assertEqual(len(Document(folder/"long.docx").paragraphs),450)
            sample=[dict(start=3601,end=3631,text="many long spoken words "*35)]
            export(folder/"long.srt",sample,state)
            cues=pysubs2.load(str(folder/"long.srt"))
            self.assertGreater(len(cues),2)
            self.assertTrue(all(len(c.plaintext.splitlines())<=2 for c in cues))
            self.assertTrue(all(a.end==b.start for a,b in zip(cues,cues[1:])))


if __name__=="__main__":
    unittest.main()
