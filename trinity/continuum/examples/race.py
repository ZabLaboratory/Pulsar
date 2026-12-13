"""Pulsar Continuum example. Run with a private controller, never a live engine."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import time

FRAMES, FPS, BOOST, FINISH = 1080, 60, 480, 90900
ROOT = (0, 0, False, "")
BASIS = hashlib.sha256(b"two-lane/1 60Hz 99+18 101 90900").hexdigest()


def advance(state, before, order):
    """Game rules belong to the controller. Advance a tick even for a muted input."""
    a, b, turbo, winner = state
    for control in (before, order):
        if control and control != "tick":
            if control not in ("boost", "coast"):
                raise ValueError("unknown control")
            turbo = control == "boost"
    a += 99 + 18 * turbo
    b += 101
    if not winner and max(a, b) >= FINISH:
        winner = "SATO" if a > b else "VOSS"
    return a, b, turbo, winner


def raster(state):
    """Draw the same RGB bytes for both the interactive viewer and headless tests."""
    w, h = 620, 138
    pixels = bytearray(bytes.fromhex("111529") * (w * h))

    def rect(x, y, width, height, color):
        line = bytes.fromhex(color) * width
        for row in range(y, y + height):
            start = (w * row + x) * 3
            pixels[start:start + len(line)] = line

    for lane, color in enumerate(("c3ff40", "ff624d")):
        y = 35 + 68 * lane
        rect(0, y - 28, w, 56, "242940")
        for tick in range(10, w - 12, 27):
            rect(tick, y, 11, 2, "505777")
        for i in range(8):
            rect(574 + i % 2 * 6, y - 24 + i * 6, 6, 6, "f0f3ff")
        x = 7 + min(570, state[lane] * 536 // FINISH)
        for axle in (x + 4, x + 23):
            for side in (-14, 8):
                rect(axle, y + side, 9, 6, "090a12")
        rect(x, y - 11, 4, 22, color)
        rect(x + 4, y - 8, 24, 16, color)
        rect(x + 26, y - 4, 10, 8, color)
        rect(x + 34, y - 10, 4, 20, color)
        rect(x + 13, y - 5, 9, 10, "121421")
    return f"P6\n{w} {h}\n255\n".encode() + pixels


def record(tool, target):
    lines = [f"{i * 10**9 // FPS}\torder-{i+1}\t{'boost' if i == BOOST else 'tick'}"
             for i in range(FRAMES)]
    return subprocess.check_output(
        [tool, "inputs-v1", target, "generic/1", BASIS],
        input=("\n".join(lines) + f"\nend\t{FRAMES}\n").encode()
    ).decode().strip().split("\t")[2]


class Controller:
    """Example process boundary. Replace advance and raster with your own services."""
    def __init__(self, tool, source, head, *, save=None, load=None, plan_head="-"):
        args = [tool, "timeline-v1", source]
        if save is not None:
            args += ["--save", save]
        if load is not None:
            args += ["--load", load]
        self.proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     text=True, encoding="utf-8")
        try:
            hello = self.receive()
            if hello != ["ready", "generic/1", BASIS, head, str(FRAMES),
                         str(BOOST) if load else "-", plan_head]:
                raise RuntimeError("unexpected inputs")
            self.revision = 0
            self.states = {BASIS: ROOT}
            self.steps = 0
            self.pixels = None
            self.call("connected", "connect", "generic/1", BASIS, "render")
        except Exception:
            self.close()
            raise

    def close(self):
        self.proc.stdin.close()
        self.proc.stdout.close()
        if self.proc.wait(timeout=5):
            raise RuntimeError("timeline session failed")

    def send(self, *fields):
        self.proc.stdin.write("\t".join(map(str, fields)) + "\n")
        self.proc.stdin.flush()

    def receive(self):
        line = self.proc.stdout.readline()
        if not line.endswith("\n"):
            raise RuntimeError("incomplete reply")
        return line[:-1].split("\t")

    def call(self, expected, *args):
        self.send(*args)
        while True:
            row = self.receive()
            if row[0] == "step":
                _, token, view, previous, index, ns, identity, before, effective = row
                result = advance(self.states[previous], before, effective)
                address = hashlib.sha256(json.dumps(result).encode()).hexdigest()
                self.states[address] = result
                self.steps += 1
                self.send("state", token, address)
            elif row[0] == "draw":
                _, token, view, index, ns, address = row
                self.pixels = raster(self.states[address])
                self.send("frame", token, hashlib.sha256(self.pixels).hexdigest())
            elif row[0] == expected:
                return row
            else:
                raise RuntimeError(f"unexpected reply {row}")

    def fork(self):
        self.revision = int(self.call("forked", "fork", BOOST)[1])

    def edit(self, *action):
        row = self.call("edited", action[0], self.revision, *action[1:])
        self.revision = int(row[1])

    def show(self, view, i):
        result = self.call("result", "render", self.revision, view, i)
        return self.states[result[4]], self.pixels


def play(controller):
    import tkinter as tk
    root = tk.Tk()
    root.title("Continuum   /   Deux trajectoires")
    root.configure(bg="#101326", padx=24, pady=20)
    root.resizable(False, False)
    def label(s, size, color="#eaefff"):
        return tk.Label(root, text=s, fg=color, bg="#101326", font=("Segoe UI", size, "bold"))

    label("CONTINUUM     /     DERNIER TOUR", 17).pack(anchor="w")
    label("SATO  •  vert        VOSS  •  rouge        Décision à 8 s", 11, "#b2bdda").pack(anchor="w")
    panels = []
    for name in ("Original", "Variante"):
        info = label(name, 12)
        info.pack(anchor="w", pady=(14, 4))
        image = tk.Label(root, bd=0)
        image.pack()
        panels.append((name, info, image))

    clock = label("", 11)
    clock.pack(pady=(14, 0))
    arc = tk.Scale(root, from_=0, to=FRAMES-1, showvalue=False, orient="horizontal",
                   bg="#101326", troughcolor="#384363", activebackground="#ccff42",
                   highlightthickness=0, bd=0, length=620)
    arc.pack(fill="x")
    bar = tk.Frame(root, bg="#101326")
    bar.pack(fill="x", pady=(12, 0))
    start = None
    last = -1
    turbo = False

    def display(i):
        nonlocal last
        if i == last:
            return
        last = i
        clock.configure(text=f"{i/FPS:05.2f} s     /     Ordre {i+1:04d}     /     Révision {controller.revision}")
        for view, (name, info, image) in zip(("original", "variant"), panels):
            (a, b, boost, winner), frame = controller.show(view, i)
            title = "Victoire de " + winner if winner else ("SATO" if a > b else "VOSS") + " en tête"
            info.configure(text=f"{name}     /     {title}     /     Turbo {'actif' if boost else 'inactif'}")
            image.frame = tk.PhotoImage(data=frame, format="PPM")
            image.configure(image=image.frame)

    def toggle():
        nonlocal start
        if start is None:
            if arc.get() == FRAMES-1:
                arc.set(0)
            start = time.monotonic() - arc.get()/FPS
        else:
            start = None
        button.configure(text="Lire" if start is None else "Pause")

    def change():
        nonlocal turbo, last
        turbo = not turbo
        if turbo:
            controller.edit("reset", BOOST)
        else:
            controller.edit("override", BOOST, "coast")
        edit.configure(text="Couper le turbo à 8 s" if turbo else "Rétablir le turbo à 8 s")
        last = -1
        display(arc.get())

    def back():
        if start is not None:
            toggle()
        arc.set(BOOST-1)

    def tick():
        if start is not None:
            arc.set(min(FRAMES-1, int((time.monotonic()-start)*FPS)))
            if arc.get() == FRAMES-1:
                toggle()
        display(arc.get())
        root.after(12, tick)

    button = tk.Button(bar, text="Lire", width=11, command=toggle)
    button.pack(side="left")
    tk.Button(bar, text="Revoir le choix", command=back).pack(side="left", padx=8)
    edit = tk.Button(bar, text="Rétablir le turbo à 8 s", command=change, bg="#c3ff40", width=26)
    edit.pack(side="right")
    arc.bind("<ButtonPress-1>", lambda _: toggle() if start is not None else None)
    arc.set(BOOST - 1)
    tick()
    root.mainloop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool", type=Path, nargs="?", help="path to continuum_tool")
    parser.add_argument("--play", action="store_true")
    parser.add_argument("--output", type=Path, help="new directory for the two frames and journals")
    args = parser.parse_args()
    if args.tool is None:
        release = Path(__file__).resolve().parents[3] / "build/continuum/Release/continuum_tool.exe"
        if not release.is_file():
            parser.error("build Continuum first and pass the path to continuum_tool")
        args.tool = release
        args.play = True
    with tempfile.TemporaryDirectory() as temp:
        folder = args.output or Path(temp)
        if args.output:
            folder.mkdir()
        source, plan = folder / "run.journal", folder / "variant.journal"
        head = record(args.tool.resolve(), source)
        c = Controller(args.tool.resolve(), source, head, save=plan)
        try:
            c.fork()
            c.edit("override", BOOST, "coast")
            if args.play:
                play(c)
            c.call("saved", "save", c.revision)
            for view in ("original", "variant"):
                state, pixels = c.show(view, 940)
                if not args.play and state[3] != ("SATO" if view == "original" else "VOSS"):
                    raise RuntimeError("wrong winner")
                (folder / (view + ".ppm")).write_bytes(pixels)
                print(view, state[3], hashlib.sha256(pixels).hexdigest())
        finally:
            c.close()


if __name__ == "__main__":
    main()
