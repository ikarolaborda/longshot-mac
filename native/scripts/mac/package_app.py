#!/usr/bin/env python3
"""Make a signed native macOS game app from the player's own compiled Longshot folder."""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import uuid
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor

APP_ID = "dev.longshot.game"
STABLE_TAG = re.compile(r"v(\d+\.\d+\.\d+)-mac\.([1-9]\d*)")
BACKENDS = ("longshot_mtl.dylib", "renhdrum.dylib", "libSDL3.0.dylib", "libSDL2-2.0.0.dylib")
GAME_FILES = ("romfs", "image.bin", "texts",
              "longshot_version.txt", "longshot_options.ini", "language.txt")
METAL_FILES = ("c1_bounded.tsv", "compute-manifest.json", "pipelines", "pool_sources.tsv", "pso_manifest.tsv",
               "pso_title.tsv", "shader-libs", "shader-map.tsv", "shader-seed", "shader-service")


def run(*args):
    return subprocess.run(args, check=True, text=True, stdout=subprocess.PIPE).stdout


def clone(source, dest):
    # APFS clones local game assets without another download or duplicate disk space.
    run("/bin/cp", "-cRLp", source, dest)


def make_app_icon(resources):
    source = Path(__file__).resolve().parents[2] / "assets/longshot.png"
    icon = resources / "Longshot.icns"
    with tempfile.TemporaryDirectory() as folder:
        iconset = Path(folder) / "Longshot.iconset"
        iconset.mkdir()
        for points in (16, 32, 128, 256, 512):
            for scale, suffix in ((1, ""), (2, "@2x")):
                pixels = str(points * scale)
                png = iconset / f"icon_{points}x{points}{suffix}.png"
                run("/usr/bin/sips", "-z", pixels, pixels, source, "--out", png)
        run("/usr/bin/iconutil", "-c", "icns", "-o", icon, iconset)
    return icon.name


def dependencies(path):
    lines = run("otool", "-arch", "arm64", "-L", path).splitlines()[1:]
    return [line.strip().split(" (", 1)[0] for line in lines]


def libraries(exe, game, contents):
    frameworks = contents / "Frameworks"
    frameworks.mkdir()
    names = {}
    pending = []
    def add(source):
        real = source.resolve(strict=True)
        if real.name.lower().startswith(("libvulkan", "libmoltenvk", "longshot_vk")):
            raise ValueError(f"Vulkan dependency in Metal app: {real.name}")
        if real not in names:
            name = source.name
            if name in names.values():
                raise ValueError(f"Two different libraries are named {name}")
            names[real] = name
            pending.append(real)
        return names[real]
    for name in BACKENDS:
        add(game / name)
        (exe.parent / name).symlink_to(Path("../Frameworks") / name)
    pending.append((game / "longshot").resolve())
    while pending:
        original = pending.pop()
        is_exe = original == (game / "longshot").resolve()
        dest = exe if is_exe else frameworks / names[original]
        clone(original, dest)
        dest.chmod(0o755)
        edits = [] if is_exe else ["-id", "@loader_path/" + dest.name]
        # otool lists a dylib's own install ID first.
        for dependency in dependencies(original)[0 if is_exe else 1:]:
            if dependency.startswith(("/System/", "/usr/lib/")):
                continue
            path = Path(dependency)
            if dependency.startswith(("@rpath/", "@loader_path/")):
                path = original.parent / path.name
            if not path.is_absolute() or not path.is_file():
                raise ValueError(f"Unresolved {dependency} in {original.name}")
            prefix = "@executable_path/../Frameworks/" if is_exe else "@loader_path/"
            edits.extend(["-change", dependency, prefix + add(path)])
        if edits:
            run("install_name_tool", *edits, dest)
        run("codesign", "--force", "--sign", "-", dest)


def merge_pipeline_archives(cache, target, receipt):
    arch = receipt["arch"]
    if not re.fullmatch(r"[A-Za-z0-9_-]+", arch):
        raise ValueError(f"Invalid Metal GPU architecture {arch!r}")
    target.mkdir(exist_ok=True)
    prefix = "pipelines-" + arch
    stamp = target / (prefix + ".json")
    index = target / (prefix + ".tsv")
    metadata = {key: receipt[key] for key in ("arch", "schema", "chain")}
    existing = json.loads(stamp.read_text()) if stamp.is_file() else {}
    compatible = all(existing.get(key) == value for key, value in metadata.items())
    rows = {}
    if compatible and index.is_file():
        for line in index.read_text().splitlines():
            if line:
                key, name = line.split("\t")
                rows[key] = name
    # Prefer newly prepared functions, then Metal 4 and the newest batch within each format.
    for folder, ext, kind in (("pipelines", ".metalarchive", "host-"), ("pipelines-mtl4", ".mtl4a", "m4-host-")):
        for keys in sorted((cache / folder).glob("*.keys"), key=lambda p: (p.stat().st_mtime_ns, p.name)):
            archive = keys.with_suffix(ext)
            # Batches on two installs can start with the same key and contain different functions.
            digest = hashlib.sha256()
            with archive.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            name = kind + digest.hexdigest()
            dest = target / (prefix + "-" + name + ext)
            if not dest.exists():
                clone(archive, dest)
            for key in keys.read_text().splitlines():
                if key:
                    rows[key] = name

    lowered = cache / "pipelines/float-rmw-lowered.txt"
    if lowered.is_file():
        dest = target / (prefix + "-lowered.txt")
        known = set(dest.read_text().splitlines()) if compatible and dest.exists() else set()
        for line in lowered.read_text().splitlines():
            gpu, key = line.split("\t")
            if gpu == arch:
                known.add(key)
        dest.write_text("".join(k + "\n" for k in sorted(known)))
    index.write_text("".join(f"{key}\t{name}\n" for key, name in sorted(rows.items())))
    stamp.write_text(json.dumps(dict(metadata, pipelines=len(rows))) + "\n")


def shorten_title_load_fade(assets):
    # Only this title-to-save sequence uses these two animation defaults. Keep the
    # original selection, confirmation, resource waits and world transition.
    path = assets / "romfs/Sequence/TitleToMainWithLoadSave.module.ainb"
    if path.is_file():
        data = bytearray(path.read_bytes())
        if hashlib.sha256(data).hexdigest() == "c3ff36cb18735787171d6dafc76387fa4d0882b727c3aeb4dccb2f71b0b887ed":
            data[5480] = 0  # IsLongFade
            data[5512] = 0  # IsPlayLoadingFade
            replacement = path.with_suffix(".tmp")
            replacement.write_bytes(data)
            os.replace(replacement, path)


def prepare_launch_pipelines(exe, assets, pack, work):
    sealed = pack / "Contents/Resources"
    if not (sealed / "shader-seed/seed-manifest.json").is_file():
        return
    work.mkdir()
    metal = assets / "metal/build"
    env = dict(os.environ, LONGSHOT_PACKAGE_SHADERS="1", TOTK_NATIVE_DIR=str(metal),
               TOTK_SHADER_SEED_DIR=str(sealed / "shader-seed"), TOTK_SHADER_LIBS_DIR=str(sealed / "shader-libs"),
               XDG_DATA_HOME=str(work / "profile"), LONGSHOT_BUNDLE_RUNTIME=str(work),
               HOS_OPTIONS_FILE=str(work / "longshot_options.ini"), TOTK_WARM_BEFORE_TITLE="1", HOS_HEADLESS="1")

    def prepare(cache):
        result = subprocess.run([exe, "--prepare-shaders"], cwd=work, env=dict(env, TOTK_SHADER_CACHE=str(cache)),
                                check=True, stdout=subprocess.PIPE, text=True)
        receipt = next((json.loads(line[7:]) for line in result.stdout.splitlines() if line.startswith("@@metal ")), None)
        if not receipt or not receipt["pipelines"]:
            raise RuntimeError("The shader preparation did not produce Metal pipelines.")
        return receipt

    print("Preparing Metal pipelines for the installation Mac…", flush=True)
    cache = work / "discovery"
    receipt = prepare(cache)
    variants = sorted((cache / "variants").glob("*.metal"))
    if variants and (sealed / "shader-libs").is_dir():
        compiler = subprocess.run(["xcrun", "--sdk", "macosx", "--find", "metal"], capture_output=True, text=True)
        tool = compiler.stdout.strip()
        if compiler.returncode == 0 and subprocess.run([tool, "--version"], capture_output=True).returncode == 0:
            outputs = work / "libraries"
            outputs.mkdir()
            def compile_variant(source):
                output = outputs / source.with_suffix(".metallib").name
                run(tool, "-std=metal4.0", "-fmetal-math-mode=safe", "-fpreserve-invariance",
                    "-fwrapv", source, "-o", output)
            try:
                with ThreadPoolExecutor(max_workers=min(os.cpu_count() or 1, 8)) as pool:
                    list(pool.map(compile_variant, variants))
            except subprocess.CalledProcessError:
                print("The offline compiler could not build these variants. Keeping the driver-built pipelines.", flush=True)
            else:
                for library in outputs.iterdir():
                    library.replace(sealed / "shader-libs" / library.name)
                run("codesign", "--force", "--sign", "-", pack)
                # A pipeline must reference the exact offline functions the game will load.
                cache = work / "final"
                receipt = prepare(cache)
        else:
            print("Metal command-line compiler unavailable. Keeping pipelines built by the driver.", flush=True)
    archive_dir = metal / "pipelines"
    merge_pipeline_archives(cache, archive_dir, receipt)
    (archive_dir / f"installed-{receipt['arch']}-{receipt['chain']}.ready").touch()


def install_app(staged, output):
    # Finder uses the bundle's modification time to refresh its cached icon.
    os.utime(staged, None)
    if not output.exists():
        staged.rename(output)
        return
    # Swap names in one operation on the destination filesystem. Launch Services
    # always sees a complete, signed bundle, including if installation is interrupted.
    swap = ctypes.CDLL(None, use_errno=True).renamex_np
    swap.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint)
    if swap(os.fsencode(staged), os.fsencode(output), 2):  # RENAME_SWAP, sys/stdio.h
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), str(output))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path, help="updated macOS game build")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--data-home", type=Path, help="existing XDG data folder containing longshot/save")
    channel = parser.add_mutually_exclusive_group()
    channel.add_argument("--stable-release", metavar="TAG", help="set the stable Mac release version")
    channel.add_argument("--experimental-release", metavar="TAG", help="install the side-by-side experimental release")
    channel.add_argument("--preview", action="store_true", help="use a separate application identity and player profile")
    args = parser.parse_args()
    app_id = APP_ID + ".preview" if args.preview else APP_ID
    support_name = "Longshot Metal Preview" if args.preview else "Longshot"
    experimental = None
    if args.experimental_release:
        experimental = re.fullmatch(r"v(\d+\.\d+\.\d+)-metal-experimental\.([1-9]\d*)", args.experimental_release)
        if not experimental or args.data_home:
            parser.error("Experimental installs require a release tag and a separate default player profile.")
        app_id = APP_ID + ".experimental"
        support_name = "Longshot Experimental"
    release = experimental
    if args.stable_release:
        release = STABLE_TAG.fullmatch(args.stable_release)
        if not release:
            parser.error("Invalid stable Mac release tag.")
    support = Path.home() / "Library/Application Support" / support_name
    if args.output is None:
        app_dir = Path("/Applications")
        if args.preview or not os.access(app_dir, os.W_OK):
            app_dir = Path.home() / "Applications"
            app_dir.mkdir(exist_ok=True)
        args.output = app_dir / (support_name + ".app")
    game, output = args.game.resolve(), args.output.absolute()
    if output.exists():
        if output.is_symlink() or not (output / "Contents/Info.plist").is_file():
            parser.error(f"{output} is not an installed Longshot game")
        info = plistlib.loads((output / "Contents/Info.plist").read_bytes())
        if info.get("CFBundleIdentifier") != app_id:
            parser.error(f"{output} belongs to another application")
    if args.data_home and not (args.data_home / "longshot/save").is_dir():
        parser.error("--data-home must contain the existing longshot/save folder")
    host_exports = {line.split()[-1] for line in run("nm", "-gU", game / "longshot").splitlines() if line.split()}
    renderer = game / "longshot_mtl.dylib"
    if "_mtl_prepare_game_shaders" not in host_exports or "_longshot_mac_menu_start" not in run("nm", "-gU", renderer):
        parser.error("Rebuild the game and Metal settings menu using this branch before packaging.")
    for line in run("nm", "-mu", renderer).splitlines():
        if "(dynamically looked up)" in line:
            symbol = line.split(" (dynamically looked up)")[0].split()[-1]
            if symbol not in host_exports:
                parser.error(f"Metal library requires a missing host symbol: {symbol}")
    versionfile = game / "longshot_version.txt"
    version = next((line.split("=", 1)[1] for line in versionfile.read_text().splitlines()
                    if line.startswith("version=")), "3.0.0").lstrip("v").split("-")[0]
    # The sealed application contains executable code. Locally built game assets live
    # in Application Support, away from Gatekeeper's per-file application inspection.
    data_root = support / "GameData"
    data_root.mkdir(parents=True, exist_ok=True)
    data_name = str(uuid.uuid4())
    with tempfile.TemporaryDirectory(dir=data_root, prefix=".install-") as data_stage, \
         tempfile.TemporaryDirectory(dir=output.parent, prefix=".longshot-package-") as folder:
        app = Path(folder) / output.name
        contents = app / "Contents"
        exe = contents / "MacOS/longshot"
        exe.parent.mkdir(parents=True)
        (contents / "Resources").mkdir()
        icon_name = make_app_icon(contents / "Resources")
        clone(Path(__file__).with_name("resources") / "Credits.rtf", contents / "Resources/Credits.rtf")
        assets = Path(data_stage) / "Game"
        assets.mkdir()
        for name in GAME_FILES:
            clone(game / name, assets / name)
        for name in ("longshot_title.txt", "longshot_icon.png", "prompts"):
            if (game / name).exists():
                clone(game / name, assets / name)
        metal = assets / "metal/build"
        metal.mkdir(parents=True)
        for name in ("kakariko-mesh.tsv", "gerudo-mesh.tsv", "field-entry-shaders.tsv"):
            clone(Path(__file__).with_name("resources") / name, metal / name)
        sealed = contents / "Resources/Metal"
        if not args.preview:
            shorten_title_load_fade(assets)
            pack = assets / "Longshot Shaders.bundle"
            sealed = pack / "Contents/Resources"
            sealed.mkdir(parents=True)
            (pack / "Contents/Info.plist").write_bytes(plistlib.dumps(dict(
                CFBundleIdentifier=APP_ID + ".shader-assets", CFBundlePackageType="BNDL", CFBundleVersion="1")))
        for name in METAL_FILES:
            source = game / "metal/build" / name
            if source.exists():
                target = metal
                if name in ("shader-seed", "shader-libs"):
                    target = sealed
                    target.mkdir(exist_ok=True)
                clone(source, target / name)
                # Packed shader images are siblings of the resolved seed directory.
                real = source.resolve()
                for part in sorted(real.parent.glob(real.name + ".img.[0-9][0-9][0-9]")):
                    clone(part, target / part.name)
        if not args.preview:
            for item in sealed.iterdir():
                (metal / item.name).symlink_to(os.path.relpath(item, metal))
            run("codesign", "--force", "--sign", "-", pack)
        libraries(exe, game, contents)
        info = dict(CFBundleIdentifier=app_id, CFBundleExecutable=exe.name, CFBundleName="Longshot",
                    CFBundleIconFile=icon_name,
                    CFBundleDisplayName=support_name, CFBundlePackageType="APPL", CFBundleVersion=version,
                    CFBundleShortVersionString=version, NSHighResolutionCapable=True, LongshotDataDirectory=data_name,
                    LSApplicationCategoryType="public.app-category.adventure-games",
                    NSMicrophoneUsageDescription="Use the microphone during game actions that require it.")
        if release:
            info.update(CFBundleName=support_name, CFBundleShortVersionString=release[1],
                        CFBundleVersion=release[2], LongshotReleaseTag=release[0])
        if app_id == APP_ID:
            from title_library import add_title_picker, installation_lock
            add_title_picker(app, info)
        (contents / "Info.plist").write_bytes(plistlib.dumps(info))
        run("codesign", "--force", "--sign", "-", app)
        run("codesign", "--verify", "--strict", app)
        if not args.preview:
            prepare_launch_pipelines(exe, assets, pack, Path(data_stage) / "prepare")
            run("codesign", "--verify", "--strict", pack)
        installed_assets = data_root / data_name
        assets.rename(installed_assets)
        try:
            if app_id == APP_ID:
                with installation_lock():
                    install_app(app, output)
            else:
                install_app(app, output)
        except OSError:
            installed_assets.rename(assets)
            raise
    if args.data_home:
        prefs = support / "installation.plist"
        prefs.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=prefs.parent, delete=False) as f:
            plistlib.dump(dict(DataHome=str(args.data_home.resolve())), f)
        os.replace(f.name, prefs)
    print(output)


if __name__ == "__main__":
    main()
