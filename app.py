"""LocalScribe desktop and packaged entry point."""
from pathlib import Path
import sys
import time

from PySide6.QtCore import QProcess,QSettings,Qt,QTimer
from PySide6.QtWidgets import (QApplication,QCheckBox,QComboBox,QFileDialog,QFormLayout,
    QHBoxLayout,QHeaderView,QInputDialog,QLabel,QMessageBox,QProgressBar,QPushButton,
    QTableWidget,QTableWidgetItem,QVBoxLayout,QWidget)

from inline_transcript import reading_paragraphs
from PySide6.QtWidgets import QTabWidget, QPlainTextEdit
from core import FORMATS,LANGUAGES,MODES,SHORT_TIMES,installed,model_name,models_root,timestamp
from exports import export
from jobs import Job,job_path,job_paths


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("LocalScribe")
        self.resize(850,610)
        self.settings=QSettings("LocalScribe","LocalScribe")
        self.path=self.job=self.process=None
        self.last_id=0
        self.cancelled=False
        layout=QVBoxLayout(self)
        file_row=QHBoxLayout()
        self.choose=QPushButton("Choose file…")
        self.choose.clicked.connect(self.choose_file)
        self.reopen=QPushButton("Reopen job…")
        self.reopen.clicked.connect(self.open_job)
        self.filename=QLabel("Choose a recording")
        self.filename.setTextFormat(Qt.PlainText)
        for widget in (self.choose,self.reopen,self.filename):
            file_row.addWidget(widget)
        file_row.addStretch()
        layout.addLayout(file_row)
        form=QFormLayout()
        self.language=QComboBox()
        for label,code in LANGUAGES:
            self.language.addItem(label,code)
        self.mode=QComboBox()
        for label,model in MODES:
            self.mode.addItem(f"{label} · {model_name(model)}",model)
        self.mode.setCurrentIndex(int(self.settings.value("mode",1)))
        self.language.setCurrentIndex(int(self.settings.value("language",0)))
        self.mode.currentIndexChanged.connect(self.mode_changed)
        form.addRow("&Language",self.language)
        form.addRow("&Mode",self.mode)
        layout.addLayout(form)
        buttons=QHBoxLayout()
        self.start=QPushButton("Transcribe")
        self.start.clicked.connect(self.transcribe)
        self.cancel=QPushButton("Cancel")
        self.cancel.clicked.connect(self.stop)
        buttons.addWidget(self.start)
        buttons.addWidget(self.cancel)
        buttons.addStretch()
        layout.addLayout(buttons)
        self.status=QLabel("Ready")
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        self.progress=QProgressBar()
        self.metrics=QLabel()
        for widget in (self.status,self.progress,self.metrics):
            layout.addWidget(widget)
        self.table=QTableWidget(0,3)
        self.table.setHorizontalHeaderLabels(["Start","End","Transcript"])
        self.table.horizontalHeader().setSectionResizeMode(2,QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.cellDoubleClicked.connect(lambda row,col:self.edit_text(row))
        self.tabs = QTabWidget()
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.tabs.addTab(self.preview, "Transcript")
        self.tabs.addTab(self.table, "Edit segments")
        layout.addWidget(self.tabs)
        footer=QHBoxLayout()
        self.edit=QPushButton("Edit segment…")
        self.edit.clicked.connect(self.edit_selected)
        self.format=QComboBox()
        for label,ext in [("SubRip subtitles","srt"),("WebVTT subtitles","vtt"),
                          ("Plain text","txt"),("PDF","pdf"),("Word document","docx"),
                          ("CSV","csv"),("JSON","json")]:
            self.format.addItem(label,ext)
        self.times=QCheckBox("Include timestamps")
        self.times.setChecked(True)
        self.format.currentIndexChanged.connect(self.format_changed)
        self.save=QPushButton("Export…")
        self.save.clicked.connect(self.save_as)
        for widget in (self.edit,self.format,self.times,self.save):
            footer.addWidget(widget)
        layout.addLayout(footer)
        self.timer=QTimer(self)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self.refresh)
        self.format_changed()
        self.set_busy(False)
        self.save.setEnabled(False)
        self.edit.setEnabled(False)
        last=self.settings.value("job","")
        if last and Path(last).is_file():
            self.attach(Path(last))

    def format_changed(self):
        self.times.setEnabled(self.format.currentData() in ("txt","pdf","docx"))

    def mode_changed(self):
        """Apply the timestamps at once when the transcript is from the same model."""
        if not self.job:
            return
        mode,current=self.mode.currentData(),self.job.state()["model"]
        if mode!=current and model_name(mode)==model_name(current):
            self.job.save(model=mode)
            self.update_preview()
        elif mode==SHORT_TIMES and mode!=current:
            self.status.setText("Click Transcribe to get 2–4 sec timestamps for this recording.")

    def open_job(self):
        jobs=[]
        for file in sorted((models_root().parent/"jobs").glob("*.sqlite"),key=lambda p:p.stat().st_mtime,reverse=True):
            job=Job(file)
            state=job.state()
            job.close()
            if state.get("source"):
                jobs.append((f"{state['source']} · {state['model']} · {state['language'] or 'auto'} · {timestamp(state.get('offset',0)/16000)} · {file.stem[:6]}",file))
        if not jobs:
            QMessageBox.information(self,"Saved jobs","No saved jobs yet.")
            return
        selected,ok=QInputDialog.getItem(self,"Reopen job","Recording and saved position",
                                          [j[0] for j in jobs],0,False)
        if ok:
            self.attach(dict(jobs)[selected])

    def attach(self,file):
        if self.job:
            self.job.close()
        self.job=Job(file)
        state=self.job.state()
        self.path=Path(state["source"])
        self.mode.setCurrentIndex(self.mode.findData(state["model"]))
        self.language.setCurrentIndex(self.language.findData(state["language"]))
        self.filename.setText(self.path.name)
        self.table.setRowCount(0)
        self.last_id=0
        self.preview.clear()
        self.settings.setValue("job",str(file))
        self.set_busy(False)
        self.refresh()

    def choose_file(self):
        name,_=QFileDialog.getOpenFileName(self,"Choose recording","",FORMATS)
        if name:
            self.path=Path(name).resolve()
            self.filename.setText(self.path.name)
            if self.job:
                self.job.close()
                self.job=None
            self.preview.clear()
            self.table.setRowCount(0)
            self.last_id=0
            self.save.setEnabled(False)
            self.edit.setEnabled(False)
            self.start.setEnabled(True)
            self.progress.setValue(0)
            self.metrics.clear()
            self.status.setText("Ready")

    def transcribe(self):
        model,lang=self.mode.currentData(),self.language.currentData()
        try:
            files=job_paths(self.path,model,lang)
            file=next((f for f in (job_path(self.path,model,lang),*files) if f.is_file()),files[0])
            if self.job and self.job.state()["model"]==model and self.job.state()["language"]==lang:
                if self.job.path not in files:
                    raise ValueError("The source file changed. Choose the recording again to start a new job.")
                file=self.job.path
            name=model_name(model)
            if not installed(models_root()/name):
                answer=QMessageBox.question(self,"Download model?",f"Download {name} to {models_root()/name}? "
                         "Your recording stays local. This model will work offline after download.")
                if answer!=QMessageBox.Yes:
                    return
            job=Job(file)
            if not job.state():
                job.save(source=str(self.path),model=model,language=lang,offset=0)
            elif job.state()["model"]!=model:
                job.save(model=model)
            job.close()
            self.attach(file)
            self.settings.setValue("mode",self.mode.currentIndex())
            self.settings.setValue("language",self.language.currentIndex())
            self.settings.sync()
            self.process=QProcess(self)
            self.cancelled=False
            self.started=time.monotonic()
            self.initial_elapsed=self.job.state().get("elapsed",0)
            self.process.finished.connect(self.finished)
            self.process.errorOccurred.connect(self.process_error)
            self.set_busy(True)
            args=["--worker",str(file)]
            if not getattr(sys,"frozen",False):
                args.insert(0,str(Path(__file__).resolve()))
            self.process.start(sys.executable,args)
            self.timer.start()
        except (OSError,ValueError) as exc:
            self.status.setText(str(exc))

    def set_busy(self,busy):
        for control in (self.choose,self.reopen,self.mode,self.language):
            control.setEnabled(not busy)
        self.start.setEnabled(bool(self.path) and not busy)
        self.cancel.setEnabled(busy)

    def refresh(self):
        if not self.job:
            return
        state=self.job.state()
        rows=self.job.rows(self.last_id)
        for row in rows:
            idx=self.table.rowCount()
            self.table.insertRow(idx)
            for col,value in enumerate((timestamp(row["start"]),timestamp(row["end"]),row["text"])):
                item=QTableWidgetItem(value)
                item.setData(Qt.UserRole,row["id"])
                self.table.setItem(idx,col,item)
            self.last_id=row["id"]
        if rows:
            self.update_preview()
        self.edit.setEnabled(bool(self.last_id))
        self.save.setEnabled(bool(self.last_id))
        phase=state.get("phase","Ready")
        if not self.process and not state.get("complete") and not state.get("error"):
            phase="Saved job · click Transcribe to resume"
        self.status.setText(state.get("error") or phase)
        processed=state.get("offset",0)/16000
        total=state.get("total")
        elapsed=state.get("elapsed",0)
        display=self.initial_elapsed+time.monotonic()-self.started if self.process else elapsed
        self.progress.setRange(0,1000 if total or not self.process else 0)
        self.progress.setValue(min(1000,round(1000*processed/total)) if total else 0)
        eta=timestamp(max(0,total-processed)*elapsed/processed)[:-4] if total and processed>=30 else "—"
        self.metrics.setText(f"{timestamp(processed)[:-4]} / {timestamp(total)[:-4] if total else '—'} audio"
                             f"     Elapsed {timestamp(display)[:-4]}     Remaining {eta}")

    def stop(self):
        self.cancelled=True
        self.cancel.setEnabled(False)
        self.process.kill()

    def process_error(self,error):
        if error==QProcess.FailedToStart:
            self.finished(-1)

    def finished(self,code,*_):
        self.timer.stop()
        self.process.deleteLater()
        self.process=None
        self.set_busy(False)
        self.refresh()
        if self.cancelled:
            self.status.setText("Cancelled · saved chunks and edits are available.")
        elif code==2:
            self.status.setText("This job is already running in another window.")
        elif code and not self.job.state().get("error"):
            self.status.setText("Worker stopped. Try resuming or choose Cheetah if memory is low.")

    def update_preview(self):
        scroll = self.preview.verticalScrollBar()
        position = scroll.value()
        short = self.job.state()["model"] == SHORT_TIMES
        self.preview.setPlainText("\n\n".join(reading_paragraphs(self.job.rows(), short)))
        scroll.setValue(position)

    def edit_selected(self):
        if self.tabs.currentWidget() is self.preview:
            self.tabs.setCurrentWidget(self.table)
            if self.table.currentRow() < 0:
                self.table.selectRow(0)
        else:
            self.edit_text(self.table.currentRow())

    def edit_text(self,row):
        if row<0:
            return
        item=self.table.item(row,2)
        text,ok=QInputDialog.getMultiLineText(self,"Edit segment","Transcript text",item.text())
        if ok:
            self.job.edit(item.data(Qt.UserRole),text)
            item.setText(text)
            self.update_preview()
            self.table.resizeRowToContents(row)

    def save_as(self):
        ext=self.format.currentData()
        name,_=QFileDialog.getSaveFileName(self,"Export transcript",str(self.path.with_suffix("."+ext)),
                                            f"{self.format.currentText()} (*.{ext})")
        if name:
            target=Path(name)
            if target.suffix.lower()!="."+ext:
                target=Path(name+"."+ext)
            try:
                export(target,self.job.rows(),self.job.state(),self.times.isChecked())
            except Exception as exc:
                QMessageBox.warning(self,"Export failed",str(exc))
                return
            self.status.setText(f"Exported {target.name}")

    def closeEvent(self,event):
        if self.process:
            if QMessageBox.question(self,"Close LocalScribe?","Stop this job and keep completed chunks?")!=QMessageBox.Yes:
                event.ignore()
                return
            self.stop()
            self.process.waitForFinished(5000)
        if self.job:
            self.job.close()
        event.accept()


if __name__=="__main__":
    from multiprocessing import freeze_support
    freeze_support()
    if sys.argv[1:2]==["--worker"]:
        import os
        trace = os.environ.get("LOCALSCRIBE_SMOKE_TRACE")
        if trace:
            import faulthandler
            log = open(trace, "w", encoding="utf-8")
            faulthandler.enable(log)
            faulthandler.dump_traceback_later(45, file=log)
        from worker import main
        sys.exit(main(sys.argv[2]))
    if sys.argv[1:2]==["--smoke"]:
        import faulthandler
        gui_log = (Path(sys.argv[3])/"gui.log").open("w", encoding="utf-8")
        print("Starting Qt", file=gui_log, flush=True)
        faulthandler.enable(gui_log)
        faulthandler.dump_traceback_later(45, file=gui_log)
    app=QApplication(sys.argv)
    if sys.argv[1:2]==["--smoke"]:
        from packaged_check import smoke
        try:
            smoke(app,Path(sys.argv[2]),Path(sys.argv[3]))
        except BaseException:
            import traceback
            (Path(sys.argv[3])/"failure.log").write_text(traceback.format_exc(),encoding="utf-8")
            sys.exit(1)
        sys.exit(0)
    window=Window()
    window.show()
    sys.exit(app.exec())
