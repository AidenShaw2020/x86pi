"""Build the X86Pi SD card locally. Never writes to physical devices."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile
from rom_inputs import obtain

ROOT = Path(__file__).resolve().parent
REV = "6177984e30fac5e65582d171d43f1563368a94ac"


def run(report, *cmd):
    report("Running " + " ".join(cmd[:2]))
    print("+", *cmd, flush=True)
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, errors="replace") as child:
        for line in child.stdout:
            print(line, end="", flush=True)
            report(line.rstrip(), log=True)
        if child.wait():
            raise RuntimeError(f"{cmd[0]} failed with exit code {child.returncode}")
    report("Completed " + " ".join(cmd[:2]))


def build(stage, reproduce, report):
    src = stage / "src"
    src.mkdir()
    for folder in ("platform", "src"):
        shutil.copytree(ROOT / folder, src / folder,
                        ignore=shutil.ignore_patterns("*.o", "*.a", "*.elf", "*.img", "*.d", "*.map"))
    dep = src / "build-rpi3-deps/circle"
    run(report, "git", "init", "-q", str(dep))
    run(report, "git", "-C", str(dep), "fetch", "--depth=1", "https://github.com/rsta2/circle.git", REV)
    run(report, "git", "-C", str(dep), "-c", "core.autocrlf=false", "checkout", "--detach", REV)
    shutil.copyfile(src / "platform/circle/Config.mk.example", dep / "Config.mk")
    run(report, "docker", "build", "-t", "x86pi-local:bookworm", str(src / "platform/circle"))
    epoch = ["-e", "SOURCE_DATE_EPOCH=1790599260"] if reproduce else []
    run(report, "docker", "run", "--rm", "--network=none", *epoch, "-v", f"{src}:/input:ro",
        "-v", f"{stage}:/result", "x86pi-local:bookworm", "sh", "-ec",
        "cp -R /input /tmp/project && cd /tmp/project && "
        "git config --global --add safe.directory /tmp/project/build-rpi3-deps/circle && "
        "sh platform/circle/build.sh PC=1 NOUART=1 && "
        "cp platform/circle/kernel8-pc.img /result/kernel8.img")
    return stage / "kernel8.img"


def main(argv=None, report=lambda *args, **kwargs: None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new .zip file")
    parser.add_argument("--reproduce", action="store_true", help="use the original v1.0.2 initial RTC time")
    parser.add_argument("--kernel", type=Path, help="reuse a trusted local X86Pi kernel instead of compiling")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--rom-dir", type=Path, help="386 folder of an existing card")
    source.add_argument("--download-roms", action="store_true", help="obtain ROMs directly from upstream")
    args = parser.parse_args(argv)
    out = args.output.resolve()
    if out.suffix.lower() != ".zip" or out.exists():
        parser.error("Choose an unused .zip filename")
    report("Checking BIOS and VGA ROMs")
    roms = obtain(args.rom_dir)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        stage = Path(temp)
        kernel = args.kernel or build(stage, args.reproduce, report)
        if not kernel.is_file() or kernel.stat().st_size == 0:
            raise ValueError("Missing or empty kernel")
        report("Checking the kernel and preparing card files")
        members = {"kernel8.img": kernel.read_bytes()}
        if args.reproduce and hashlib.sha256(members["kernel8.img"]).hexdigest() != "85cfe2c2f50d0d6e67151cca8041dda90cdc70b044d127e99fb857c4805f047a":
            raise ValueError("Kernel differs from the v1.0.2 reference")
        for name in ("config.txt", "bootcode.bin", "fixup.dat", "start.elf", "LICENCE.broadcom",
                     "386/config.ini", "386/gm.sf2", "386/gm.sf2.LICENSE.txt"):
            members[name] = (ROOT / "sdcard" / name).read_bytes()
        # Match the original release's line endings on every host.
        members["LICENCE.broadcom"] = members["LICENCE.broadcom"].replace(b"\r\n", b"\n")
        soundfont = "386/gm.sf2.LICENSE.txt"
        members[soundfont] = members[soundfont].replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        for f in (ROOT / "sdcard/LICENSES").glob("*.txt"):
            members["LICENSES/" + f.name] = f.read_bytes()
        members["LICENSES/frank-386.txt"] = (ROOT / "LICENSES/frank-386.txt").read_bytes()
        for name, data in roms.items():
            members["386/" + name] = data
        archive = stage / "card.zip"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in members.items():
                report("Packing " + name)
                z.writestr(name, data)
        report("Verifying all ZIP entries")
        with zipfile.ZipFile(archive) as z:
            if z.testzip() or any(z.read(n) != b for n, b in members.items()):
                raise ValueError("Output verification failed")
        report("Saving the verified SD ZIP")
        with archive.open("rb") as inp, out.open("xb") as target:
            shutil.copyfileobj(inp, target)
    print("Local SD ZIP:", out, hashlib.sha256(out.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()

