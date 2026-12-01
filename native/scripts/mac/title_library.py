"""Install the macOS title selector inside an unsigned, staged Longshot bundle."""
from contextlib import contextmanager
import fcntl
import subprocess
import tempfile
from pathlib import Path


@contextmanager
def installation_lock():
    support = Path.home() / "Library/Application Support/Longshot"
    support.mkdir(parents=True, exist_ok=True)
    with (support/".title-install.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def add_title_picker(app, info):
    binary = app / "Contents/MacOS/LongshotLibrary"
    binary.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["xcrun", "clang", "-O2", "-Wall", "-Wextra", "-Werror", "-fobjc-arc",
                    Path(__file__).with_name("title_picker.m"), "-framework", "AppKit", "-o", binary], check=True)
    binary.parent.chmod(0o755)
    binary.chmod(0o755)
    engine = binary.with_name("longshot")
    if engine.is_file():
        # A previous release signed this file as the bundle's main executable, including its old Info.plist.
        # Sign the existing machine code as a nested executable before the selector becomes the new entry point.
        with tempfile.TemporaryDirectory(dir=app.parent) as tmp:
            standalone = Path(tmp)/"longshot"
            engine.rename(standalone)
            subprocess.run(["codesign", "--force", "--sign", "-", "--identifier", "dev.longshot.game.ocarina-engine",
                            "--preserve-metadata=entitlements,flags,runtime", standalone], check=True)
            standalone.rename(engine)
    info["CFBundleExecutable"] = binary.name
