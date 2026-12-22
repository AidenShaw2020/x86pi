"""SD tools. No access to raw devices. Image creation runs inside Docker."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parent


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for part in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(part)
    return h.hexdigest()


def required_members(archive):
    result = {}
    if sum(f.file_size for f in archive.infolist()) > 128 * 1024 * 1024:
        raise ValueError("Unexpected card size")
    for f in archive.infolist():
        name = f.filename
        path = PurePosixPath(name)
        if (path.is_absolute() or path.as_posix() != name or ".." in path.parts
                or ":" in name or "\\" in name or f.is_dir() or name.casefold() in result
                or any(not part.strip(" .") for part in path.parts)
                or stat.S_ISLNK(f.external_attr >> 16)):
            raise ValueError("Invalid card member")
        result[name.casefold()] = name
    for name in ("kernel8.img", "start.elf", "config.txt", "bootcode.bin", "fixup.dat",
                 "386/bios.bin", "386/vgabios.bin", "386/config.ini", "386/gm.sf2"):
        if archive.getinfo(name).file_size == 0:
            raise ValueError(name)
    return sorted(result.values(), key=lambda n: n == "kernel8.img")


def volumes():
    if os.name == "nt":
        command = r"""
        $ErrorActionPreference='Stop'
        $list=foreach($v in Get-Volume) {
          if(!$v.DriveLetter -or $v.FileSystem -notin 'FAT32','exFAT'){continue}
          $p=Get-Partition -DriveLetter $v.DriveLetter
          $d=Get-Disk -Number $p.DiskNumber
          if($d.IsBoot -or $d.IsSystem -or $d.IsReadOnly -or $p.IsReadOnly -or $d.BusType -notin 'USB','SD','MMC'){continue}
          [pscustomobject]@{root=[string]$v.DriveLetter+':\';name=[string]$d.FriendlyName;size=$v.Size;fs=$v.FileSystem;id=$v.UniqueId}
        }
        ConvertTo-Json -Compress -InputObject @($list)
        """
        raw = subprocess.check_output(["powershell.exe", "-NoProfile", "-NonInteractive",
                                       "-Command", "[Console]::OutputEncoding=[Text.UTF8Encoding]::new();"+command])
        return json.loads(raw.decode("utf-8-sig"))
    found = []
    data = json.loads(subprocess.check_output(
        ["lsblk", "--json", "--bytes", "-o", "NAME,TYPE,MODEL,TRAN,RM,RO,SIZE,FSTYPE,UUID,MOUNTPOINT"]))
    for disk in data["blockdevices"]:
        if disk["type"] != "disk" or disk["ro"] or not (disk["rm"] or disk["tran"] in ("usb", "mmc")):
            continue
        parts = disk.get("children", [])
        if any(p.get("mountpoint") in ("/", "/boot", "/boot/efi", "/home", "[SWAP]") or p.get("children")
               for p in parts):
            continue
        for p in parts or [disk]:
            root = p.get("mountpoint")
            if (not root or not root.startswith(("/media/", "/run/media/", "/mnt/")) or p["ro"]
                    or p["fstype"] not in ("vfat", "exfat") or not p["uuid"]):
                continue
            if os.path.ismount(root) and os.access(root, os.W_OK):
                found.append(dict(root=root, name=disk["model"] or disk["name"],
                                  fs=p["fstype"], id=p["uuid"], size=p["size"]))
    return found


def copy_files(source, dest, report=print):
    with zipfile.ZipFile(source) as archive:
        names = required_members(archive)
        if archive.testzip() or shutil.disk_usage(dest).free < sum(f.file_size for f in archive.infolist()) + 4194304:
            raise ValueError("Bad archive or insufficient free space")
        ignored = {"System Volume Information", ".Spotlight-V100", ".Trashes", "$RECYCLE.BIN"}
        if any(f.name not in ignored for f in dest.iterdir()):
            raise ValueError("Use an empty, formatted card. No files have been replaced.")
        for i, name in enumerate(names, 1):
            report(f"Writing {i}/{len(names)}   {name}")
            path = dest / name
            if path.parent != dest:
                path.parent.mkdir(exist_ok=True)
            if path.resolve().parent != path.parent or not path.resolve().is_relative_to(dest.resolve()):
                raise ValueError("Unexpected link on destination")
            data = archive.read(name)
            with path.open("xb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            report(f"Verifying {i}/{len(names)}   {name}")
            if digest(path) != hashlib.sha256(data).hexdigest():
                raise IOError("Read-back mismatch: " + name)
            print("Verified", name, flush=True)


def install(source, volume, report=print):
    if volume not in volumes():
        raise ValueError("Card changed. Refresh the selection.")
    copy_files(source, Path(volume["root"]), report)


def make_image(source, target, report=print):
    if target.exists():
        raise FileExistsError(target)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp).resolve()
        shutil.copyfile(source, stage / "payload.zip")
        report("Preparing FAT32 tools in Docker")
        subprocess.run(["docker", "build", "-t", "x86pi-card:bookworm", "-"],
                       input=(ROOT / "Card.Dockerfile").read_bytes(), check=True)
        report("Creating and checking the 3 GiB FAT32 image")
        subprocess.run(["docker", "run", "--rm", "--network=none", "-v", f"{stage}:/out",
                        "-v", f"{Path(__file__).resolve()}:/make.py:ro", "x86pi-card:bookworm",
                        "python3", "/make.py", "--inside"], check=True)
        report("Saving the verified image ZIP")
        with (stage / "image.zip").open("rb") as inp, target.open("xb") as out:
            shutil.copyfileobj(inp, out)
    print("Image verified:", target, digest(target), flush=True)


def inside():
    if not Path("/.dockerenv").is_file() or ROOT != Path("/"):
        raise ValueError("Run via make_image")
    part = Path("/tmp/volume.fat")
    start = 2048
    sectors = 6 * 1024 * 1024 - start
    with part.open("xb") as f:
        f.truncate(sectors * 512)
    subprocess.run(["mkfs.fat", "-F", "32", "-s", "64", "-h", str(start), "-n", "X86PI", str(part)], check=True)
    src, check = Path("/tmp/files"), Path("/tmp/verify")
    src.mkdir()
    check.mkdir()
    with zipfile.ZipFile("/out/payload.zip") as z:
        names = required_members(z)
        z.extractall(src, members=names)
    subprocess.run(["mcopy", "-s", "-i", str(part), *map(str, src.iterdir()), "::/"], check=True)
    subprocess.run(["fsck.fat", "-n", str(part)], check=True)
    subprocess.run(["mcopy", "-s", "-i", str(part), "::*", str(check)], check=True)
    for name in names:
        if digest(src / name) != digest(check / name):
            raise IOError("FAT32 read-back failed: " + name)
    mbr = bytearray(start * 512)
    struct.pack_into("<B3sB3sII", mbr, 446, 0x80, b"\x20\x21\x00", 0x0C, b"\xfe\xff\xff", start, sectors)
    mbr[510:512] = b"\x55\xaa"
    with zipfile.ZipFile("/out/image.zip", "x", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        with z.open("X86Pi.img", "w", force_zip64=True) as out, part.open("rb") as srcfile:
            out.write(mbr)
            shutil.copyfileobj(srcfile, out, 1024 * 1024)
    with zipfile.ZipFile("/out/image.zip") as z:
        if z.testzip() or z.getinfo("X86Pi.img").file_size != 3 * 1024 ** 3:
            raise IOError("Image verification failed")


if __name__ == "__main__":
    if sys.argv[1:] == ["--inside"]:
        inside()
    else:
        parser = argparse.ArgumentParser(description="Generate an image in a new ZIP using Docker.")
        parser.add_argument("source", type=Path)
        parser.add_argument("target", type=Path)
        opts = parser.parse_args()
        make_image(opts.source, opts.target)

