"""Build Tears of the Kingdom 1.4.3 from local files and add it to Longshot on Apple silicon."""
import argparse
import fcntl
import hashlib
import os
import platform
import plistlib
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

from compile_cheats import PACK_SHA

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts/mac"))
from package_app import STABLE_TAG, install_app
from title_library import add_title_picker, installation_lock

SUPPORT = Path.home() / "Library/Application Support/Longshot/TotK"
RECOMP = "889da4e742729f9d810d0e6cafd20884b11e566b"
BACKEND = "e64e6b38ff6c41121b9cc9f614194666b8b3bf84"
DEFINITIONS = ("https://raw.githubusercontent.com/Arch9SK7/MyNXCheats/"
               "04090eb3f6d9d7297672d53628766fd60c591d48/The%20Legend%20Of%20Zelda%20"
               "Tears%20Of%20The%20Kingdom/0100F2C0115B6000/cheats/277178B7DBA1B6D4.txt")


def run(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def checkout(url, revision, path, folders):
    if not path.exists():
        with tempfile.TemporaryDirectory(dir=path.parent) as temp:
            clone = Path(temp) / "source"
            run("git", "init", "-q", clone)
            run("git", "-C", clone, "remote", "add", "origin", url)
            run("git", "-C", clone, "config", "remote.origin.promisor", "true")
            run("git", "-C", clone, "config", "remote.origin.partialclonefilter", "blob:none")
            run("git", "-C", clone, "fetch", "-q", "--depth=1", "--filter=blob:none", "origin", revision)
            run("git", "-C", clone, "sparse-checkout", "set", *folders)
            run("git", "-C", clone, "checkout", "-q", "--detach", revision)
            clone.rename(path)
    head = run("git", "-C", path, "rev-parse", "HEAD", capture_output=True, text=True).stdout.strip()
    if head != revision:
        raise ValueError(f"Unexpected source revision in {path}")
    return path


def install_picker(release):
    with installation_lock():
        # This bundle goes in a shared Applications directory. Private imports keep their caller's umask.
        private_mask = os.umask(0o022)
        try:
            install_public_bundle(release)
        finally:
            os.umask(private_mask)


def install_public_bundle(release):
    locations = [Path("/Applications/Longshot.app"), Path.home()/"Applications/Longshot.app"]
    target = next((p for p in locations if p.exists()), None)
    if target is None:
        target = locations[0] if os.access(locations[0].parent, os.W_OK) else locations[1]
    target.parent.mkdir(exist_ok=True)
    identifier = "dev.longshot.game"
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        app = Path(tmp) / target.name
        contents = app/"Contents"
        if target.exists():
            info = plistlib.loads((target/"Contents/Info.plist").read_bytes())
            if info.get("CFBundleIdentifier") != identifier or info.get("CFBundleExecutable") not in ("longshot", "LongshotLibrary"):
                raise ValueError(f"Another application owns {target}")
            run("codesign", "--verify", "--strict", target)
            run("/usr/bin/ditto", target, app)
        else:
            (contents/"Resources").mkdir(parents=True)
            info = dict(CFBundleIdentifier=identifier, CFBundleName="Longshot", CFBundlePackageType="APPL",
                        CFBundleVersion="1", CFBundleShortVersionString="1.0", NSHighResolutionCapable=True)
            icon = SUPPORT/"Tears of the Kingdom.app/Contents/Resources/AppIcon.icns"
            shutil.copyfile(icon, contents/"Resources/Longshot.icns")
            (contents/"Resources/Longshot.icns").chmod(0o644)
            info["CFBundleIconFile"] = "Longshot.icns"
        for folder in (app, contents, contents/"Resources"):
            folder.chmod(0o755)
        shutil.copyfile(HERE/"Credits.rtf", contents/"Resources/Credits.rtf")
        (contents/"Resources/Credits.rtf").chmod(0o644)
        if release:
            info.update(CFBundleShortVersionString=release[1], CFBundleVersion=release[2], LongshotReleaseTag=release[0])
        add_title_picker(app, info)
        (contents/"Info.plist").write_bytes(plistlib.dumps(info))
        (contents/"Info.plist").chmod(0o644)
        run("codesign", "--force", "--sign", "-", app)
        run("codesign", "--verify", "--strict", app)
        observed = run(contents/"MacOS/LongshotLibrary", "--list-games", capture_output=True, text=True)
        if "totk" not in observed.stdout.splitlines():
            raise ValueError("The installed Tears of the Kingdom data could not be found.")
        install_app(app, target)
    print(f"Installed the game selector in {target}", flush=True)


def build(base, update, keys, release=None):
    cache = SUPPORT / "Sources"
    cache.mkdir(parents=True, exist_ok=True)
    recomp = checkout("https://github.com/valentderah/totk-pc-recomp.git", RECOMP, cache/RECOMP, ["tools", "recomp"])
    patch = HERE / "mac-backend.patch"
    variant = hashlib.sha256(patch.read_bytes()).hexdigest()[:12]
    backend = checkout("https://github.com/ly05010419/MacNativeGames.git", BACKEND, cache/f"{BACKEND}-{variant}",
                       ["games/totk", "games/botw/assets", "games/pokopia/assets", "games/dkb/assets",
                        "shared", "tools", "zeldaVR"])
    applied = subprocess.run(["git", "-C", backend, "apply", "--reverse", "--check", patch], capture_output=True)
    if applied.returncode:
        run("git", "-C", backend, "apply", "--check", patch)
        run("git", "-C", backend, "apply", patch)
    for name in ("longshot_cheats.h", "longshot_cheat_menu.h", "longshot_jump.h", "longshot_armory.h",
                 "longshot_map_position.h", "longshot_maps.h"):
        shutil.copyfile(HERE/name, backend/"games/totk/runtime"/name)
    pack = cache / "277178B7DBA1B6D4.txt"
    if not pack.exists():
        with urllib.request.urlopen(DEFINITIONS, timeout=30) as reply:
            data = reply.read(1024*1024)
        if hashlib.sha256(data).hexdigest() != PACK_SHA:
            raise ValueError("Unexpected cheat definitions")
        pack.write_bytes(data)
    if hashlib.sha256(pack.read_bytes()).hexdigest() != PACK_SHA:
        raise ValueError(f"Unexpected cheat definitions in {pack}")
    env = dict(os.environ, LONGSHOT_TOTK_COMPILER=str(HERE/"compile_cheats.py"),
               LONGSHOT_TOTK_RECOMP=str(recomp), LONGSHOT_TOTK_DEFINITIONS=str(pack),
               LONGSHOT_TOTK_CREDITS=str(HERE/"Credits.rtf"), LONGSHOT_TOTK_MAP_BUILDER=str(HERE/"maps.py"))
    data = SUPPORT / "GameData"
    data.mkdir(exist_ok=True)
    title = SUPPORT / "Tears of the Kingdom.app"
    run(sys.executable, "-u", backend/"build_app.py", base, "--update", update, "--keys", keys,
        "--work", SUPPORT/"Build", "--out", title, "--mac-game-data", "library", "--mac-game-data-folder", data,
        "--no-native-4k", "--no-native-5k", "--no-shader-reminder", env=env)
    run("codesign", "--verify", "--strict", title)
    run(title/"Contents/MacOS/TOTK", "--check")
    if plistlib.loads((title/"Contents/Info.plist").read_bytes())['CFBundleIdentifier'] != 'dev.longshot.game.totk':
        raise ValueError("Incorrect game bundle identity")
    install_picker(release)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("base", "update", "keys"):
        p.add_argument(name, type=Path)
    p.add_argument("--stable-release", metavar="TAG", help="set the version of the shared Longshot app")
    a = p.parse_args()
    release = None
    if a.stable_release:
        release = STABLE_TAG.fullmatch(a.stable_release)
        if not release:
            p.error("Invalid stable Mac release tag.")
    if platform.system() != "Darwin" or platform.machine() != "arm64" or sys.version_info[:2] < (3, 14):
        p.error("Use Python 3.14 or later on an Apple silicon Mac.")
    files = [x.expanduser().resolve(strict=True) for x in (a.base, a.update, a.keys)]
    os.umask(0o077)
    SUPPORT.mkdir(parents=True, exist_ok=True)
    with (SUPPORT/"install.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        build(*files, release=release)
