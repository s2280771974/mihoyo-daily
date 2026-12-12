"""Run in a project-specific virtual environment after installing requirements.txt."""
from pathlib import Path
from importlib import metadata
import os
import shutil
import subprocess
import sys

os.chdir(Path(__file__).resolve().parent)
NAME = "米游社签到助手"
out = Path("dist") / NAME


def build():
    from PySide6.QtWidgets import QApplication
    from art import pix
    app = QApplication([])
    Path("build").mkdir(exist_ok=True)
    if not pix("app", 128).save("build/app.ico", "ICO"):
        raise RuntimeError("Could not generate the application icon.")
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                    "--name", NAME, "--onedir", "--windowed", "--noupx",
                    "--add-data", "assets/portraits.png:assets",
                    "--icon", "build/app.ico", "--log-level", "WARN", "main.py"], check=True)
    notice = out / "licenses"
    shutil.copytree("licenses", notice, dirs_exist_ok=True)
    shutil.copyfile("miyouqian/LICENSE", notice / "MiyoQian.txt")
    shutil.copyfile(Path(sys.base_prefix) / "LICENSE.txt", notice / "Python.txt")
    for name in ("anyio", "certifi", "colorama", "h11", "httpcore", "httpx", "idna",
                 "qrcode", "typing_extensions", "pyinstaller"):
        dist = metadata.distribution(name)
        for path in dist.files or ():
            if path.name.lower().startswith(("license", "copying")) and "dist-info" in str(path):
                shutil.copyfile(dist.locate_file(path), notice / f"{name}-{Path(path.name).stem}.txt")
    shutil.copyfile("README.md", out / "使用说明.txt")
    print(out / f"{NAME}.exe")


if __name__ == "__main__":
    build()
