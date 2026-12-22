"""X86Pi desktop builder for Windows and Linux."""
import os
from pathlib import Path
import queue
import shutil
import subprocess
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText
import webbrowser

import card_tools as cards
import build_card
import builder_style as ui
import tempfile


class Stopped(Exception):
    pass


ROOT = Path(__file__).resolve().parent
BG, PANEL, CARD = "#091326", "#142846", "#203e63"
ACCENT, TEXT, MUTED = "#62d9cd", "#f0f7ff", "#b9cde3"
FONT = "Segoe UI" if os.name == "nt" else "DejaVu Sans"
STEPS = ("Disclaimer", "Build type", "Inputs", "Tools", "Review", "Build", "SD card")
NOTICE = (ROOT / "BUILD-NOTICE.md").read_text("utf-8")


class Wizard:
    def __init__(self, app):
        self.app = app
        app.title("X86Pi  |  Local build")
        app.geometry("920x680")
        app.minsize(850, 620)
        app.configure(bg=BG)
        app.protocol("WM_DELETE_WINDOW", self.close)
        app.builder_theme = ("X86Pi", PANEL, CARD, TEXT, ACCENT, FONT)
        ui.style_caption(app, PANEL, TEXT)
        ui.style_fields(app, BG, CARD, TEXT, ACCENT, MUTED)
        self.busy = False
        self.events = queue.Queue()
        self.mode = tk.StringVar(value="original")
        self.fetch = tk.BooleanVar(value=True)
        self.accept = tk.BooleanVar()
        self.rom = tk.StringVar()
        self.kernel = tk.StringVar()
        self.output = tk.StringVar(value=str(Path.home() / "X86Pi" / "X86Pi-SD.zip"))
        self.info = tk.StringVar()
        self.card = None
        self.image = None
        self.volumes = []
        side = tk.Frame(app, bg=BG, width=208)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        logo = tk.PhotoImage(file=str(ROOT / "docs/img/logo.png"))
        self.logo = logo.subsample(max(1, (logo.width() + 153) // 154))
        app.iconphoto(True, self.logo)
        tk.Label(side, image=self.logo, bg=BG).pack(pady=(20, 6))
        self.label(side, "X86Pi", 17, ACCENT, True).pack()
        self.label(side, "PI 3  /  BUILDER 1.1.0", 9, MUTED, True).pack(pady=(2, 20))
        self.nav = []
        for i, title in enumerate(STEPS):
            item = self.label(side, f"  {i+1:02}    {title}", 11, TEXT, True)
            item.pack(fill="x", padx=12, pady=3, ipady=8)
            self.nav.append(item)
        self.license_button = self.button(side, "Licenses & notice", self.licenses)
        panel = tk.Frame(app, bg=PANEL)
        panel.pack(fill="both", expand=True)
        footer = tk.Frame(panel, bg=PANEL)
        footer.pack(side="bottom", fill="x", padx=26, pady=(6, 20))
        self.back = self.button(footer, "Back", lambda: self.show(self.step-1))
        self.back.pack(side="left")
        self.next = self.button(footer, "Continue  ›", self.advance, True)
        self.next.pack(side="right")
        self.label(panel, "", 10, ACCENT, wraplength=565, textvariable=self.info).pack(
            side="bottom", anchor="w", padx=26, pady=4)
        self.body = tk.Frame(panel, bg=PANEL)
        self.body.pack(fill="both", expand=True, padx=26, pady=(22, 4))
        self.folder = self.button(footer, "Open build folder", self.open_folder)
        self.show(-1)
        app.after(100, self.poll)

    def label(self, parent, text, size=10, color=TEXT, bold=False, **kw):
        return tk.Label(parent, text=text, anchor="w", justify="left", fg=color, bg=parent["bg"],
                        font=(FONT, size, "bold" if bold else "normal"), **kw)

    def button(self, parent, title, action, primary=False):
        return tk.Button(parent, text=title, command=action, relief="flat", borderwidth=0,
                         font=(FONT, 10, "bold"), padx=15, pady=8, cursor="hand2",
                         bg=ACCENT if primary else CARD, fg=BG if primary else TEXT,
                         activebackground=MUTED, activeforeground=BG, disabledforeground="#8499ae")

    def text(self, value, color=MUTED):
        self.label(self.body, value, 10, color, wraplength=565).pack(anchor="w", pady=5)

    def choice(self, label, var, value=None, command=None):
        cls = tk.Checkbutton if value is None else tk.Radiobutton
        opts = {} if value is None else dict(value=value)
        cls(self.body, text=label, variable=var, bg=PANEL, fg=TEXT, selectcolor=BG,
            activebackground=PANEL, activeforeground=ACCENT, font=(FONT, 10, "bold"),
            command=command, anchor="w", wraplength=535, justify="left", **opts).pack(fill="x", pady=6)

    def field(self, title, var, chooser):
        self.label(self.body, title, 10, TEXT, True).pack(anchor="w", pady=(10, 4))
        panel = tk.Frame(self.body, bg=PANEL)
        panel.pack(fill="x")
        def select():
            value = chooser()
            if value:
                var.set(value)
        self.button(panel, "Browse", select).pack(side="right", padx=(8, 0))
        tk.Entry(panel, textvariable=var, font=(FONT, 10), bg=BG, fg=TEXT,
                 insertbackground=TEXT, relief="flat").pack(fill="x", expand=True, ipady=8)

    def reader(self, parent, height=10):
        box = ScrolledText(parent, wrap="word", bg=BG, fg=TEXT, relief="flat",
                           font=(FONT, 10), padx=12, pady=10, height=height)
        ui.style_log(box, CARD, ACCENT, TEXT)
        box.pack(fill="both", expand=True, pady=8)
        return box

    def licenses(self):
        win = tk.Toplevel(self.app)
        win.title("X86Pi  |  Licenses & notice")
        ui.style_caption(win, PANEL, TEXT)
        win.geometry("740x540")
        win.configure(bg=PANEL, padx=18, pady=14)
        paths = [ROOT / "BUILD-NOTICE.md", ROOT / "LICENSE", ROOT / "sdcard/LICENCE.broadcom",
                 ROOT / "sdcard/386/gm.sf2.LICENSE.txt", ROOT / "LICENSES/frank-386.txt",
                 *sorted((ROOT / "sdcard/LICENSES").glob("*.txt"))]
        pick = ttk.Combobox(win, state="readonly", values=[str(p.relative_to(ROOT)) for p in paths])
        pick.pack(fill="x")
        box = self.reader(win)
        def load(event=None):
            box.config(state="normal")
            box.delete("1.0", "end")
            box.insert("end", paths[pick.current()].read_text("utf-8", errors="replace"))
            box.config(state="disabled")
        pick.bind("<<ComboboxSelected>>", load)
        pick.current(0)
        load()

    def show(self, step):
        if self.busy:
            return
        self.step = step
        self.license_button.pack_forget()
        self.folder.pack_forget()
        self.back.config(text="Back", command=lambda: self.show(self.step-1))
        if step == -1:
            self.license_button.pack(side="bottom", pady=20)
        elif step == 5:
            self.folder.pack(side="left", padx=8)
        for child in self.body.winfo_children():
            child.destroy()
        for i, label in enumerate(self.nav):
            label.config(bg=CARD if i == step+1 else BG, fg=ACCENT if i == step+1 else MUTED)
        self.info.set("")
        self.next.config(command=self.advance, text=("Build ZIP" if step == 3 else "Finish" if step == 5 else "Continue  ›"),
                         state="normal", bg=ACCENT)
        self.back.config(state="normal" if -1 < step < 4 else "disabled")
        self.label(self.body, STEPS[step+1], 21, TEXT, True).pack(anchor="w", pady=(0, 10))
        if step == -1:
            self.choice("I have read the notice and accept the risks of this local build.", self.accept,
                        command=lambda: self.next.config(state="normal" if self.accept.get() else "disabled",
                                                         bg=ACCENT if self.accept.get() else CARD))
            if not self.accept.get():
                self.next.config(state="disabled", bg=CARD)
            box = self.reader(self.body)
            box.insert("end", NOTICE)
            box.config(state="disabled")
        elif step == 0:
            self.text("Prepare a Raspberry Pi 3 or 3B+ card locally. You can stop after creating the ZIP.")
            for key, title, desc in [
                ("original", "Reproduce v1.0.2", "Build with the original clock and verify the resulting kernel against the release SHA-256."),
                ("current", "Build from this checkout", "Compile the sources with the current clock. Use this for your own modifications."),
                ("local", "Use an existing kernel", "Supply a trusted local kernel8.img. The Builder will not check its version.")]:
                self.choice(title, self.mode, key)
                self.text(desc)
            self.text("No operating system or personal disk image is included.", ACCENT)
        elif step == 1:
            self.field("New SD ZIP", self.output, lambda: filedialog.asksaveasfilename(
                confirmoverwrite=False, defaultextension=".zip", initialfile="X86Pi-SD.zip", filetypes=[("ZIP", "*.zip")]))
            self.choice("Download both ROMs from the pinned FRANK revision", self.fetch,
                        command=lambda: self.show(1))
            if not self.fetch.get():
                self.field("Folder containing bios.bin and vgabios.bin", self.rom, filedialog.askdirectory)
            self.text("Both ROMs must match their original SHA-256 values. Only use files you have permission to use.")
            if self.mode.get() == "local":
                self.field("Existing kernel8.img", self.kernel, filedialog.askopenfilename)
        elif step == 2:
            self.text("Local build requirements")
            missing = []
            for name in ("git", "docker"):
                path = shutil.which(name)
                self.text(name.upper()+"    "+(path or "Not found"), TEXT if path else ACCENT)
                if not path and self.mode.get() != "local":
                    missing.append(name)
            self.text("The compiler runs in Docker using Linux containers. Start Docker before building. Git downloads Circle at a fixed revision. Both tools are optional when reusing your kernel.")
            self.text("A prepared, empty FAT32 or exFAT card can be filled directly. For a full rewrite, Docker creates a separate 3 GiB image for Raspberry Pi Imager.")
            self.text("Raspberry Pi Imager is optional. Only connect a card reader when you are ready to write.")
            if missing:
                self.info.set("Install "+", ".join(missing)+" and reopen this step.")
                self.next.config(state="disabled", bg=CARD)
        elif step == 3:
            self.text("Output   "+self.output.get(), TEXT)
            self.text("ROMs   "+("rh1tech/frank-386 • 0a662fe6" if self.fetch.get() else self.rom.get()))
            self.text("Kernel   "+dict(original="Reproduce v1.0.2", current="This checkout", local=self.kernel.get())[self.mode.get()])
            self.text("The next step creates a new ZIP on this computer. Your card is untouched.", ACCENT)
        elif step == 4:
            self.meter = ui.Meter(self.body, CARD, ACCENT)
            self.meter.pack(side="bottom", fill="x", pady=4)
            self.log = self.reader(self.body)
            self.next.config(state="disabled", bg=CARD)
        else:
            self.meter = ui.Meter(self.body, CARD, ACCENT)
            self.meter.pack(side="bottom", fill="x", pady=4)
            self.text("Verified SD ZIP   "+self.card.name, TEXT)
            self.text("Copy to an empty formatted card", ACCENT)
            self.text("Select a writable removable volume. The Builder refuses existing files, copies the card contents and checks every file.")
            row = tk.Frame(self.body, bg=PANEL)
            row.pack(fill="x", pady=4)
            self.button(row, "Scan", self.scan).pack(side="right", padx=(8, 0))
            self.pick = ttk.Combobox(row, state="readonly")
            self.pick.pack(fill="x", expand=True, pady=6)
            self.button(self.body, "Write files & verify", self.copy).pack(anchor="w", pady=4)
            self.text("Flash a full image", ACCENT)
            self.text("Create a 3 GiB FAT32 image for a card of at least 4 GB. Flashing erases the entire selected card. Extra capacity remains unallocated.")
            row = tk.Frame(self.body, bg=PANEL)
            row.pack(fill="x", pady=6)
            self.button(row, "Create image ZIP", self.make).pack(side="left")
            self.button(row, "Open Raspberry Pi Imager", self.imager).pack(side="left", padx=8)
            if self.image:
                self.text("Use custom → "+str(self.image))
            self.info.set("Back up the card first. Never select your system drive.")

    def advance(self):
        if self.busy:
            return
        if not self.accept.get():
            return
        if self.step == 1:
            p = Path(self.output.get()).expanduser()
            if p.suffix.lower() != ".zip" or p.exists():
                self.info.set("Select a new .zip file. Existing files are preserved.")
                return
            self.output.set(str(p.resolve()))
            if not self.fetch.get() and not all((Path(self.rom.get()) / n).is_file() for n in ("bios.bin", "vgabios.bin")):
                self.info.set("Choose a folder with both ROMs.")
                return
            if self.mode.get() == "local" and not Path(self.kernel.get()).is_file():
                self.info.set("Select a trusted kernel file.")
                return
        if self.step == 3:
            if not self.accept.get():
                return
            out = Path(self.output.get())
            cmd = [str(out)]
            cmd += ["--download-roms"] if self.fetch.get() else ["--rom-dir", self.rom.get()]
            if self.mode.get() == "original":
                cmd.append("--reproduce")
            elif self.mode.get() == "local":
                cmd.extend(["--kernel", self.kernel.get()])
            if out.exists():
                self.show(1)
                self.info.set("Choose a new ZIP filename. The existing ZIP was preserved.")
                return
            self.card, self.image = out, None
            self.show(4)
            self.start("build", lambda: self.run(cmd))
        elif self.step == 5:
            self.close()
        else:
            self.show(self.step+1)

    def open_folder(self):
        folder = (self.image or self.card).parent
        if os.name == "nt":
            os.startfile(str(folder))
        else:
            subprocess.Popen(["xdg-open", str(folder)])

    def report(self, text, log=False):
        if not log and self.cancel.is_set():
            raise Stopped()
        self.events.put(("log" if log else "phase", text))

    def stop(self):
        token = self.cancel
        action = self.action
        def active():
            return self.busy and self.cancel is token and not token.is_set()
        title = {"build":"Stop build", "copy":"Stop writing", "image":"Stop image creation"}[action]
        if ui.confirm(self.app, title+"?", "The current step will finish before stopping.",
                      title, "Continue", active=active,
                      warning="The card may be incomplete. Keep it connected until released." if action == "copy" else ""):
            token.set()
            self.back.config(state="disabled")
            self.info.set("Stopping after the current step…")

    def run(self, cmd):
        out = Path(cmd[0])
        out.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
            archive = Path(tmp) / "card.zip"
            build_card.main([str(archive), *cmd[1:]], self.report)
            checksum = cards.digest(archive)
            self.report("Saving the card ZIP")
            with archive.open("rb") as src, out.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            if cards.digest(out) != checksum:
                raise IOError("Saved ZIP verification failed")
            return checksum

    def start(self, action, fn):
        if self.busy:
            return
        self.busy = True
        self.action = action
        self.cancel = threading.Event()
        self.meter.start()
        if action != "scan":
            self.back.config(text="Stop", command=self.stop, state="normal")
        self.next.config(state="disabled")
        self.info.set({"build":"Building the card…", "image":"Creating and verifying FAT32…",
                       "copy":"Writing and checking files. Keep the card connected.", "scan":"Checking volumes…"}[action])
        def worker():
            try:
                self.events.put((action, fn()))
            except Stopped:
                self.events.put(("stopped", action))
            except (Exception, SystemExit) as err:
                self.events.put(("error", str(err)))
        threading.Thread(target=worker, daemon=True).start()

    def poll(self):
        for _ in range(120):
            try:
                event, value = self.events.get_nowait()
            except queue.Empty:
                break
            if event in ("phase", "log"):
                if event == "phase" and not self.cancel.is_set():
                    self.info.set(value[:110])
                if self.step == 4:
                    self.log.insert("end", value+"\n")
                    self.log.see("end")
                continue
            self.busy = False
            self.back.config(text="Back", command=lambda: self.show(self.step-1), state="disabled")
            self.meter.set(0 if event in ("error","stopped","scan") else 100)
            self.next.config(state="normal", bg=ACCENT)
            if event == "stopped":
                self.info.set("Stopped. The card may be incomplete. Check it before retrying." if value=="copy" else "Stopped. Temporary files removed.")
                if self.step == 4:
                    self.next.config(text="Retry", command=self.retry)
                    self.back.config(state="normal")
            elif event == "error":
                self.info.set(value[:200])
                if self.step == 4:
                    self.next.config(text="Retry", command=self.retry)
                    self.back.config(state="normal")
                messagebox.showerror("Could not complete the operation", value)
            elif event == "build":
                self.folder.pack(side="left", padx=8)
                self.verified = value
                self.info.set("ZIP verified. Continue to write a card or close to keep only the ZIP.")
                self.next.config(text="SD card  ›")
            elif event == "scan":
                self.volumes = value
                self.pick.set("")
                self.pick.config(values=[f"{v['root']}   {v['name']}   {v['size']/1e9:.1f} GB   {v['fs']}" for v in value])
                self.info.set("Select the correct card from the list." if value else "No supported writable volume detected.")
            elif event == "image":
                self.image = value
                self.show(5)
                self.info.set("Image verified. In Imager choose Use custom and select the image ZIP.")
            elif event == "copy":
                self.info.set("Read-back verified. Safely eject your card before removing it.")
        self.app.after(100, self.poll)

    def retry(self):
        self.show(3)
        self.advance()

    def checked(self):
        if cards.digest(self.card) != self.verified:
            raise ValueError("The SD ZIP has changed. Rebuild before writing.")
        return self.card

    def scan(self):
        if not self.busy:
            self.pick.set("")
            self.volumes = []
            self.pick.configure(values=[])
            self.start("scan", cards.volumes)

    def copy(self):
        if self.busy or self.pick.current() < 0:
            return
        volume = self.volumes[self.pick.current()]
        if ui.confirm(self.app, "Write to SD card?", "Copy verified files to this empty card?",
                      "Write files", detail=self.pick.get(), warning="Check the model and capacity first."):
            self.start("copy", lambda: cards.install(self.checked(), volume, self.report))

    def make(self):
        if self.busy:
            return
        name = filedialog.asksaveasfilename(initialfile="X86Pi-Flash.zip", confirmoverwrite=False, defaultextension=".zip",
                                            filetypes=[("Image ZIP", "*.zip")])
        if name:
            path = Path(name).resolve()
            if path == self.card or path.exists():
                self.info.set("Choose a new ZIP filename. Existing files are preserved.")
                return
            def create():
                cards.make_image(self.checked(), path, self.report)
                return path
            self.start("image", create)

    def imager(self):
        if self.busy:
            return
        if not self.image or not self.image.is_file():
            self.info.set("Create the image ZIP first.")
            return
        exe = shutil.which("rpi-imager")
        if os.name == "nt":
            for key in ("ProgramFiles", "ProgramFiles(x86)"):
                candidate = Path(os.environ.get(key, "C:/Program Files")) / "Raspberry Pi Imager/rpi-imager.exe"
                if candidate.is_file():
                    exe = str(candidate)
        if not exe:
            webbrowser.open("https://www.raspberrypi.com/software/")
            self.info.set("Install Raspberry Pi Imager, then open it and choose Use custom.")
            return
        if ui.confirm(self.app, "Open Raspberry Pi Imager?", "Choose Use custom and select the image ZIP.",
                      "Open Imager", detail=str(self.image),
                      warning="Flashing erases the entire selected card. Keep verification enabled."):
            subprocess.Popen([exe])

    def close(self):
        if self.busy:
            if self.action != "scan" and not self.cancel.is_set():
                self.stop()
        else:
            self.app.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    Wizard(root)
    root.mainloop()

