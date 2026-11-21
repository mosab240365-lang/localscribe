"""CI exercise for the extracted app, its worker, editor and export dialogs."""
import time
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QFileDialog,QInputDialog,QMessageBox


def smoke(app,recording,output):
    import os
    os.environ["LOCALSCRIBE_SMOKE_TRACE"] = str(output / "engine.log")
    from app import Window
    window=Window()
    window.show()
    with patch.object(QFileDialog,"getOpenFileName",return_value=(str(recording.resolve()),"")):
        window.choose.click()
    window.mode.setCurrentIndex(0)
    window.language.setCurrentIndex(0)
    with patch.object(QMessageBox,"question",return_value=QMessageBox.Yes):
        window.start.click()
    deadline=time.monotonic()+600
    last_phase = None
    while window.process and time.monotonic()<deadline:
        phase = window.job.state().get("phase", "Starting worker")
        if phase != last_phase:
            with (output / "phase.log").open("a", encoding="utf-8") as log:
                print(phase, file=log)
            last_phase = phase
        app.processEvents()
        time.sleep(.05)
    assert window.process is None,"Engine timed out"
    assert window.job.state().get("complete"),window.status.text()
    assert "short speech test" in " ".join(r["text"] for r in window.job.rows()).lower(),window.job.rows()
    with patch.object(QInputDialog,"getMultiLineText",return_value=("Edited speech test",True)):
        window.edit_text(0)
    for ext in ("srt","pdf"):
        dest=output/("test."+ext)
        window.format.setCurrentIndex(window.format.findData(ext))
        with patch.object(QFileDialog,"getSaveFileName",return_value=(str(dest),"")), \
             patch.object(QMessageBox,"warning",side_effect=AssertionError("Export failed")):
            window.save.click()
        assert dest.stat().st_size>0
    assert "Edited speech test" in (output/"test.srt").read_text(encoding="utf-8")
    assert (output/"test.pdf").read_bytes().startswith(b"%PDF")
    window.close()
