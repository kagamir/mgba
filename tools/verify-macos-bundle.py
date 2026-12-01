#!/usr/bin/env python3
"""Verify the arm64 images in a macOS bundle without using the host's libraries."""
import plistlib
import re
import subprocess
import sys
from pathlib import Path

# Both byte orders of thin 32/64-bit and universal Mach-O headers.
MACH_MAGICS = {
    bytes.fromhex(value) for value in (
        "feedface", "cefaedfe", "feedfacf", "cffaedfe",
        "cafebabe", "bebafeca", "cafebabf", "bfbafeca",
    )
}
DYLIB_COMMANDS = {
    "LC_LOAD_DYLIB", "LC_LOAD_WEAK_DYLIB", "LC_REEXPORT_DYLIB",
    "LC_LAZY_LOAD_DYLIB", "LC_LOAD_UPWARD_DYLIB",
}
SYSTEM_DIRS = ("/usr/lib/", "/System/Library/")


def version(text):
    parts = tuple(int(n) for n in text.split("."))
    return parts + (0,) * (3 - len(parts))


def inspect_image(path, minimum):
    subprocess.run(["lipo", str(path), "-verify_arch", "arm64"], check=True)
    output = subprocess.check_output(["otool", "-arch", "arm64", "-l", str(path)], text=True)
    imports, rpaths = [], []
    deployment = None
    for block in re.split(r"(?m)^Load command \d+\s*$", output)[1:]:
        command = re.search(r"(?m)^\s*cmd (\S+)$", block).group(1)
        if command == "LC_RPATH" or command in DYLIB_COMMANDS:
            value = re.search(r"(?m)^\s*(?:name|path) (.+) \(offset \d+\)$", block).group(1)
            (rpaths if command == "LC_RPATH" else imports).append(value)
        elif command == "LC_BUILD_VERSION":
            platform = re.search(r"(?m)^\s*platform (\S+)$", block).group(1)
            if platform.lower() not in ("macos", "macosx", "1"):
                raise ValueError(f"{path}: unsupported platform {platform}")
            deployment = re.search(r"(?m)^\s*minos (\S+)$", block).group(1)
        elif command == "LC_VERSION_MIN_MACOSX":
            deployment = re.search(r"(?m)^\s*version (\S+)$", block).group(1)
    if deployment is None or version(deployment) > version(minimum):
        raise ValueError(f"{path}: deployment target {deployment} exceeds or cannot verify bundle minimum {minimum}")
    return imports, rpaths


def verify(app):
    contents = app / "Contents"
    with (contents / "Info.plist").open("rb") as plist:
        info = plistlib.load(plist)
    minimum = info["LSMinimumSystemVersion"]
    executable = (contents / "MacOS" / info["CFBundleExecutable"]).resolve()
    images = {}
    for path in contents.rglob("*"):
        if path.is_symlink() or not path.is_file():
            continue
        with path.open("rb") as stream:
            if stream.read(4) in MACH_MAGICS:
                images[path] = inspect_image(path, minimum)

    def local(value, image):
        for prefix, directory in (("@loader_path", image.parent), ("@executable_path", executable.parent)):
            if value == prefix or value.startswith(prefix + "/"):
                target = (directory / value[len(prefix):].lstrip("/")).resolve()
                if target.is_relative_to(contents):
                    return target
        raise ValueError(f"{image.relative_to(app)}: search path outside bundle: {value}")

    missing = set()
    visited = set()

    def visit(image, inherited):
        if image in visited:
            return
        visited.add(image)
        imports, rpaths = images[image]
        # otool reports LC_RPATHs in dyld search order. Expand each at its declaring image.
        paths = [local(value, image) for value in rpaths] + inherited
        for value in imports:
            if value.startswith(SYSTEM_DIRS):
                continue
            if value.startswith("@rpath/"):
                candidates = [(base / value[len("@rpath/"):]).resolve() for base in paths]
            else:
                candidates = [local(value, image)]
            target = next((path for path in candidates if path in images), None)
            if target is None:
                missing.add(f"{image.relative_to(app)}: unresolved import {value}")
            else:
                visit(target, paths)

    if executable not in images:
        raise ValueError(f"Missing Mach-O executable at {executable}")
    visit(executable, [])
    main_paths = [local(value, executable) for value in images[executable][1]]
    # Qt loads plugins at runtime. Also cover dylibs the program may load with dlopen.
    for path in images:
        visit(path, main_paths)
    if missing:
        raise ValueError("\n".join(sorted(missing)))
    print(f"Verified {len(images)} arm64 images, bundle-local dependencies and minimum macOS {minimum}")


if __name__ == "__main__":
    try:
        verify(Path(sys.argv[1]).resolve())
    except (KeyError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
