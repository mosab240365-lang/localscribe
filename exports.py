"""Write the current edited transcript, replacing the destination only on success."""
import csv
import html
import json
import os
from pathlib import Path
import tempfile
import textwrap
import unicodedata
import uuid

from inline_transcript import reading_paragraphs, short_rows
from core import SHORT_TIMES, model_name, timestamp

FONTS = Path(__file__).resolve().parent/"fonts"
FONT_NAMES = ("Noto Sans","Noto Naskh Arabic")
FONT_FILES = ("NotoSans-Regular.ttf","NotoNaskhArabic-Regular.ttf")


def rtl(line):
    for char in line:
        direction = unicodedata.bidirectional(char)
        if direction in ("L","R","AL"):
            return direction != "L"
    return False


def cue_parts(row):
    lines = [line for paragraph in row["text"].splitlines()
             for line in textwrap.wrap(paragraph,width=42,break_long_words=True)]
    start = round(row["start"]*1000)
    end = max(start+1,round(row["end"]*1000))
    groups = ["\n".join(lines[i:i+2]) for i in range(0,len(lines),2)]
    # Extremely short cues may have fewer milliseconds than candidate groups.
    if len(groups)>end-start:
        groups=["\n".join(lines)]
    weight=sum(map(len,groups))
    used=0
    prev=start
    for i,part in enumerate(groups):
        used+=len(part)
        stop=min(end-(len(groups)-i-1),max(prev+1,start+round((end-start)*used/weight)))
        yield prev/1000,stop/1000,part
        prev=stop


def short_cue(row):
    return row["start"],row["end"],"\n".join(textwrap.wrap(row["text"],width=42))


def paragraphs(rows, times, short=False):
    if times:
        for paragraph in reading_paragraphs(rows, short):
            yield paragraph,False
    else:
        for row in rows:
            for line in row["text"].split("\n"):
                yield line,False


def write_pdf(path, rows, times, short=False):
    from PySide6.QtCore import QMarginsF
    from PySide6.QtGui import QFontDatabase,QPageLayout,QPageSize,QPdfWriter,QTextDocument
    for name in FONT_FILES:
        if QFontDatabase.addApplicationFont(str(FONTS/name))<0:
            raise ValueError("Could not load the bundled transcript font.")
    writer=QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.A4))
    writer.setPageMargins(QMarginsF(18,16,18,16),QPageLayout.Millimeter)
    writer.setResolution(96)
    doc=QTextDocument()
    parts=[]
    for line,stamp in paragraphs(rows,times,short):
        direction="rtl" if rtl(line) else "ltr"
        size="9" if stamp else "12"
        parts.append(f'<p dir="{direction}" style="font-size:{size}pt; margin:3pt 0">'
                     + html.escape(line or "\u00a0")+"</p>")
    doc.setDefaultStyleSheet("p {font-family: 'Noto Sans','Noto Naskh Arabic';}")
    doc.setHtml("".join(parts))
    doc.print_(writer)
    del writer
    if path.stat().st_size<500:
        raise OSError("PDF generation failed.")


def write_docx(path,rows,times,short=False):
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.opc.packuri import PackURI
    from docx.opc.part import Part
    from docx.shared import Pt
    doc=Document()
    style=doc.styles["Normal"]
    style.font.name=FONT_NAMES[0]
    style.font.size=Pt(12)
    fonts=style.element.get_or_add_rPr().rFonts
    fonts.set(qn("w:cs"),FONT_NAMES[1])
    # Word can use the included OpenType fonts even on a clean Windows system.
    base="http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
    table=doc.part.part_related_by(base+"fontTable")
    from lxml import etree
    xml=etree.fromstring(table.blob)
    for idx,(name,file) in enumerate(zip(FONT_NAMES,FONT_FILES)):
        key=uuid.uuid4()
        mask=key.bytes[::-1]
        data=bytearray((FONTS/file).read_bytes())
        for i in range(32):
            data[i]^=mask[i%16]
        part=Part(PackURI(f"/word/fonts/font{idx+1}.odttf"),
                  "application/vnd.openxmlformats-officedocument.obfuscatedFont",bytes(data),doc.part.package)
        el=OxmlElement("w:font")
        el.set(qn("w:name"),name)
        embed=OxmlElement("w:embedRegular")
        embed.set(qn("r:id"),table.relate_to(part,base+"font"))
        embed.set(qn("w:fontKey"),"{"+str(key).upper()+"}")
        el.append(embed)
        xml.append(el)
    table._blob=etree.tostring(xml,xml_declaration=True,encoding="UTF-8",standalone=True)
    for line,stamp in paragraphs(rows,times,short):
        para=doc.add_paragraph()
        if rtl(line):
            para._p.get_or_add_pPr().append(OxmlElement("w:bidi"))
            from docx.enum.text import WD_ALIGN_PARAGRAPH
            para.alignment=WD_ALIGN_PARAGRAPH.RIGHT
        run=para.add_run(line)
        if stamp:
            run.font.size=Pt(9)
            para.paragraph_format.keep_with_next=True
        else:
            para.paragraph_format.widow_control=True
    doc.save(path)


def export(path,rows,state,times=True):
    path=Path(path)
    ext=path.suffix.lower()
    short=state["model"]==SHORT_TIMES
    if short and ext in (".srt",".vtt",".csv",".json"):
        rows=short_rows(rows)
    fd,name=tempfile.mkstemp(dir=path.parent,suffix=ext)
    os.close(fd)
    temp=Path(name)
    try:
        if ext==".pdf":
            write_pdf(temp,rows,times,short)
        elif ext==".docx":
            write_docx(temp,rows,times,short)
        else:
            with temp.open("w",encoding="utf-8",newline="") as out:
                if ext in (".srt",".vtt"):
                    vtt=ext==".vtt"
                    if vtt:
                        out.write("WEBVTT\n\n")
                    idx=0
                    for row in rows:
                        for start,end,text in [short_cue(row)] if short else cue_parts(row):
                            idx+=1
                            interval=timestamp(start)+" --> "+timestamp(end)
                            if not vtt:
                                out.write(str(idx)+"\n")
                                interval=interval.replace(".",",")
                            out.write(interval+"\n"+html.escape(text,quote=False)+"\n\n")
                elif ext==".txt":
                    if times:
                        out.write("\n\n".join(reading_paragraphs(rows,short))+"\n")
                    else:
                        for row in rows:
                            out.write(row["text"]+"\n")
                elif ext==".csv":
                    writer=csv.writer(out)
                    writer.writerow(["start","end","text"])
                    for row in rows:
                        writer.writerow([timestamp(row["start"]),timestamp(row["end"]),row["text"]])
                elif ext==".json":
                    json.dump({"language":state.get("detected") or state["language"] or "und",
                               "model":model_name(state["model"]),"segments":[{k:r[k] for k in ("start","end","text")} for r in rows]},
                              out,ensure_ascii=False,indent=2)
                else:
                    raise ValueError("Unsupported export format.")
        os.replace(temp,path)
    finally:
        temp.unlink(missing_ok=True)
