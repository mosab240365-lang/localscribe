"""Build the Windows x64 PyInstaller one-folder distribution on Windows."""
from importlib import metadata
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

ROOT=Path(__file__).resolve().parents[1]


def build():
    if sys.platform!="win32" or sys.maxsize<=2**32:
        raise SystemExit("Use 64-bit Windows Python.")
    cmd=[sys.executable,"-m","PyInstaller","--clean","--noconfirm","--onedir","--windowed",
         "--name","LocalScribe","--add-data","fonts;fonts",
         "--collect-all","ctranslate2","--collect-all","onnxruntime",
         "--collect-data","faster_whisper","--collect-data","docx",
         "--collect-binaries","av","--copy-metadata","faster-whisper",
         "--copy-metadata","huggingface-hub","--hidden-import","tokenizers","--exclude-module","pkg_resources",
         "--exclude-module","torch","--exclude-module","tensorflow","app.py"]
    subprocess.run(cmd,cwd=ROOT,check=True)
    folder=ROOT/"dist/LocalScribe"
    # Ship the redistributable runtime beside Python for clean Windows PCs.
    import PySide6
    qt=Path(PySide6.__file__).parent
    for pattern in ("msvcp140*.dll","vcruntime140*.dll","concrt140.dll"):
        for dll in qt.glob(pattern):
            shutil.copy2(dll,folder/"_internal"/dll.name)
    shutil.copy2(ROOT/"README.md",folder)
    notices=folder/"licenses"
    notices.mkdir(exist_ok=True)
    shutil.copy2(Path(sys.base_prefix)/"LICENSE.txt",notices/"Python-LICENSE.txt")
    shutil.copy2(ROOT/"fonts/NOTICES",notices/"Noto-OFL")
    for dist in metadata.distributions():
        for f in dist.files or ():
            if not any(x in f.name.lower() for x in ("license","copyright","copying","notice")):
                continue
            src=Path(dist.locate_file(f))
            if src.is_file() and src.suffix.lower() not in (".py",".pyc",".exe",".dll"):
                dest=notices/dist.metadata["Name"]/Path(*[s for s in f.parts if s not in ("..",".")])
                dest.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(src,dest)
    zip_path=ROOT/"dist/LocalScribe-Windows-x64.zip"
    with zipfile.ZipFile(zip_path,"w",zipfile.ZIP_DEFLATED) as archive:
        for f in sorted(folder.rglob("*")):
            if f.is_file():
                archive.write(f,f.relative_to(folder.parent))


if __name__=="__main__":
    build()
