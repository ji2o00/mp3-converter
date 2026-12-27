#!/usr/bin/python3
"""MP3 Converter: makes MP3 copies of M4A and Opus songs, keeping title,
artist, album, cover and timed lyrics. The original songs are only read."""
import base64, json, os, re, subprocess, threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from pathlib import Path

from mutagen.flac import Picture
from mutagen.id3 import ID3, TIT2, TPE1, TPE2, TALB, TDRC, TCON, TRCK, TPOS, USLT, APIC, TXXX
from mutagen.mp4 import MP4
from mutagen.oggopus import OggOpus

CONFIG = Path.home() / ".config" / "mp3-converter.json"
MARK = "converted-by"
KINDS = {".m4a": "M4A", ".opus": "Opus"}
DATES = (("Any date", None), ("Today", 0), ("Last 7 days", 6), ("Last 30 days", 29))   # days before today


# ---------- songs ----------
def join(name, values):
    """Songs can have several artists. MP3 tags list them with a slash between."""
    values = [str(v) for v in values if str(v).strip()]
    return "/".join(values) if name in ("artist", "albumartist", "genre") else values[0] if values else ""


def read_song(path):
    """Return the song's details in one common form."""
    s = dict(path=path, kind=KINDS[path.suffix.lower()], title="", artist="", album="",
             albumartist="", date="", genre="", track="", disc="", lyrics="", cover=None, artists=[])
    if s["kind"] == "M4A":
        t = MP4(path).tags or {}
        for name, key in (("title", "\xa9nam"), ("artist", "\xa9ART"), ("album", "\xa9alb"), ("albumartist", "aART"),
                          ("date", "\xa9day"), ("genre", "\xa9gen"), ("lyrics", "\xa9lyr")):
            if t.get(key):
                s[name] = join(name, t[key])
                if name == "artist":
                    s["artists"] = [str(a) for a in t[key]]
        for name, key in (("track", "trkn"), ("disc", "disk")):
            if t.get(key) and t[key][0][0]:
                a, b = t[key][0]
                s[name] = f"{a}/{b}" if b else str(a)
        if t.get("covr"):
            s["cover"] = bytes(t["covr"][0])
    else:
        t = OggOpus(path).tags or {}
        for name, keys in (("title", ["title"]), ("artist", ["artist"]), ("album", ["album"]),
                           ("albumartist", ["albumartist", "album artist"]), ("date", ["date", "year"]),
                           ("genre", ["genre"]), ("track", ["tracknumber"]), ("disc", ["discnumber"]),
                           ("lyrics", ["syncedlyrics", "lyrics", "unsyncedlyrics"])):
            for k in keys:
                if k in t and t[k][0]:
                    s[name] = join(name, t[k])
                    if name == "artist":
                        s["artists"] = list(t[k])
                    break
        if "metadata_block_picture" in t:
            s["cover"] = Picture(base64.b64decode(t["metadata_block_picture"][0])).data
    s["title"] = s["title"] or path.stem
    s["time"] = int(path.stat().st_mtime)
    return s


def key_of(title, artist, album):
    artist = "/".join(a.strip() for a in artist.split("/"))
    return tuple(x.strip().casefold() for x in (title, artist, album))


def scan_output(folder):
    """Songs already in the MP3 folder: {song: path if this app made it, else None}."""
    found = {}
    if folder and folder.is_dir():
        for p in folder.rglob("*"):
            if p.suffix.lower() == ".mp3" and p.is_file():
                try:
                    t = ID3(p)
                    k = key_of(*("/".join(map(str, t[f].text)) if f in t else "" for f in ("TIT2", "TPE1", "TALB")))
                    ours = p if t.getall("TXXX:" + MARK) else None
                    found[k] = ours or found.get(k)
                except Exception:
                    pass
    return found


def clean(text):
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", text).strip(" .") or "Unknown"


def short(text, limit=225):
    return text.encode()[:limit].decode("utf-8", "ignore").rstrip()


def pick_names(songs, folder):
    """Give every song its own file name, never clashing with another song."""
    done = scan_output(folder)
    used = {p.name.casefold() for p in folder.iterdir()}
    plan = []
    for s in songs:
        first = s["artists"][0] if s["artists"] else ""
        keys = [key_of(s["title"], a, s["album"]) for a in (s["artist"], first)]
        k = next((k for k in keys if done.get(k)), None)
        if k:                                # made by this app before: refresh it
            plan.append((s, done.pop(k)))    # (older versions saved only the first artist)
            continue
        base = clean(f'{first} - {s["title"]}' if first else s["title"])
        name = short(base) + ".mp3"
        if name.casefold() in used and s["album"]:
            name = short(f'{base} ({clean(s["album"])})') + ".mp3"
        n = 2
        while name.casefold() in used:
            name, n = f"{short(base)} ({n}).mp3", n + 1
        used.add(name.casefold())
        plan.append((s, folder / name))
    return plan


def convert(s, out):
    tmp = out.with_name(f".{out.stem[:60]}.{threading.get_ident()}.part")
    try:
        r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(s["path"]), "-map", "0:a:0",
                            "-map_metadata", "-1", "-c:a", "libmp3lame", "-b:a", "256k", "-id3v2_version", "3",
                            "-f", "mp3", str(tmp)], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(r.stderr.strip().splitlines()[-1] if r.stderr.strip() else "could not be converted")
        t = ID3()
        for name, frame in (("title", TIT2), ("artist", TPE1), ("albumartist", TPE2), ("album", TALB),
                            ("date", TDRC), ("genre", TCON), ("track", TRCK), ("disc", TPOS)):
            if s[name]:
                t.add(frame(encoding=1, text=s[name]))
        if s["lyrics"]:
            t.add(USLT(encoding=1, lang="eng", desc="", text=s["lyrics"]))
        if s["cover"]:
            mime = "image/png" if s["cover"][:4] == b"\x89PNG" else "image/jpeg"
            t.add(APIC(encoding=0, mime=mime, type=3, desc="Cover", data=s["cover"]))
        t.add(TXXX(encoding=1, desc=MARK, text="MP3 Converter"))
        t.save(tmp, v2_version=3)
        os.replace(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)


# ---------- window ----------
def main():
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk, GLib, GObject, Pango

    TICK, TITLE, ARTIST, ALBUM, KIND, DATE, STATUS, INDEX, TIME = range(9)

    class Window(Gtk.Window):
        def __init__(self):
            super().__init__(title="MP3 Converter")
            self.set_default_size(980, 660)
            self.set_icon_name("audio-x-generic")
            self.songs, self.busy, self.stop, self.scan_id, self.closing = [], False, False, 0, False
            try:
                self.cfg = json.loads(CONFIG.read_text())
            except Exception:
                self.cfg = {}
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=18)
            self.add(box)

            grid = Gtk.Grid(column_spacing=12, row_spacing=10)
            box.pack_start(grid, False, False, 0)
            self.src = self.folder_row(grid, 0, "1. Folder with your songs", "Choose the folder with your M4A or Opus songs", "source")
            self.dst = self.folder_row(grid, 1, "2. Save the MP3s in", "Choose where the MP3s should go", "output")

            row = Gtk.Box(spacing=8)
            box.pack_start(row, False, False, 0)
            row.pack_start(self.heading("3. Tick the songs to convert"), False, False, 0)
            self.search = Gtk.SearchEntry(placeholder_text="Search")
            self.search.connect("search-changed", self.searched)
            row.pack_end(self.search, False, False, 0)
            self.dates = Gtk.ComboBoxText(tooltip_text="Show songs by the date their file was last modified")
            for label, _days in DATES:
                self.dates.append_text(label)
            self.dates.set_active(0)
            self.dates.connect("changed", self.searched)
            row.pack_end(self.dates, False, False, 0)
            self.pickers = []
            for label, rule in (("None", lambda r: False), ("New only", lambda r: r[STATUS] == "New"), ("All", lambda r: True)):
                b = Gtk.Button(label=label)
                b.connect("clicked", lambda _b, rule=rule: self.tick(rule))
                row.pack_end(b, False, False, 0)
                self.pickers.append(b)

            self.store = Gtk.ListStore(bool, str, str, str, str, str, str, int, GObject.TYPE_INT64)
            for col in (TITLE, ARTIST, ALBUM, KIND, STATUS):
                self.store.set_sort_func(col, self.compare, col)
            self.filter = self.store.filter_new()
            self.filter.set_visible_func(self.matches)
            self.view = Gtk.TreeView(model=self.filter, enable_search=False)
            cell = Gtk.CellRendererToggle()
            cell.connect("toggled", self.toggled)
            self.view.append_column(Gtk.TreeViewColumn("", cell, active=TICK))
            for name, col, wide in (("Title", TITLE, True), ("Artist", ARTIST, True), ("Album", ALBUM, True),
                                    ("Type", KIND, False), ("Modified", DATE, False), ("Status", STATUS, False)):
                text = Gtk.CellRendererText(ellipsize=Pango.EllipsizeMode.END if wide else Pango.EllipsizeMode.NONE)
                c = Gtk.TreeViewColumn(name, text, text=col)
                c.set_resizable(True)
                c.set_expand(wide)
                c.set_clickable(True)
                c.connect("clicked", self.sort, TIME if col == DATE else col)
                self.view.append_column(c)
            scroll = Gtk.ScrolledWindow(shadow_type=Gtk.ShadowType.IN)
            scroll.add(self.view)
            box.pack_start(scroll, True, True, 0)

            self.bar = Gtk.ProgressBar(show_text=True, no_show_all=True)
            box.pack_start(self.bar, False, False, 0)
            row = Gtk.Box(spacing=8)
            box.pack_start(row, False, False, 0)
            self.info = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
            row.pack_start(self.info, True, True, 0)
            self.go = Gtk.Button(label="Convert")
            self.go.get_style_context().add_class("suggested-action")
            self.go.connect("clicked", self.go_clicked)
            row.pack_end(self.go, False, False, 0)
            self.open = Gtk.Button(label="Open MP3 folder")
            self.open.connect("clicked", lambda *_: subprocess.Popen(["xdg-open", self.dst.get_filename()]))
            row.pack_end(self.open, False, False, 0)
            self.connect("delete-event", self.on_close)
            self.show_all()
            self.scan()

        def compare(self, model, a, b, col):
            x, y = model[a][col].casefold(), model[b][col].casefold()
            return (x > y) - (x < y)

        def sort(self, column, col):
            """Click a heading to sort by it, and again to reverse. Dates start with the newest."""
            up, down = Gtk.SortType.ASCENDING, Gtk.SortType.DESCENDING
            if column.get_sort_indicator():
                order = down if column.get_sort_order() == up else up
            else:
                order = down if col == TIME else up
            for c in self.view.get_columns():
                c.set_sort_indicator(c is column)
            column.set_sort_order(order)
            self.store.set_sort_column_id(col, order)
            self.view.scroll_to_point(-1, 0)

        def heading(self, text):
            label = Gtk.Label(xalign=0)
            label.set_markup(f"<b>{text}</b>")
            return label

        def folder_row(self, grid, y, label, title, key):
            grid.attach(self.heading(label), 0, y, 1, 1)
            b = Gtk.FileChooserButton(title=title, action=Gtk.FileChooserAction.SELECT_FOLDER, hexpand=True)
            music = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_MUSIC) or str(Path.home())
            b.set_current_folder(music) if not self.cfg.get(key) else None
            b.unselect_all()
            if self.cfg.get(key) and Path(self.cfg[key]).is_dir():
                b.set_filename(self.cfg[key])
                b.chosen = self.cfg[key]
            else:
                b.chosen = None
            b.get_filename = lambda b=b: b.chosen
            b.connect("file-set", self.folder_set, key)
            grid.attach(b, 1, y, 1, 1)
            return b

        def folder_set(self, b, key):
            b.chosen = Gtk.FileChooser.get_filename(b)
            self.cfg[key] = b.chosen
            CONFIG.parent.mkdir(parents=True, exist_ok=True)
            CONFIG.write_text(json.dumps(self.cfg))
            self.scan()

        def scan(self, message=None, keep=None):
            """List the songs. New ones start ticked, unless keep says which to tick."""
            self.scan_id += 1
            me, src, dst = self.scan_id, self.src.chosen, self.dst.chosen
            self.store.clear()
            self.songs = []
            self.message = message
            self.refresh()
            if not src:
                return
            self.info.set_text("Looking for songs...")

            def work():
                songs, bad = [], 0
                for p in sorted(Path(src).rglob("*")):
                    if me != self.scan_id:
                        return
                    if p.suffix.lower() in KINDS and p.is_file() and not p.name.startswith("."):
                        try:
                            songs.append(read_song(p))
                        except Exception:
                            bad += 1
                have = scan_output(Path(dst)) if dst else {}
                GLib.idle_add(show, songs, bad, have)

            def show(songs, bad, have):
                if me != self.scan_id:
                    return
                self.songs, seen = songs, set()
                order = sorted(range(len(songs)), key=lambda i: (songs[i]["artist"].casefold(), songs[i]["title"].casefold()))
                rows = []
                for i in order:
                    s = songs[i]
                    s_key = key_of(s["title"], s["artist"], s["album"])
                    status = "Already done" if s_key in have else "Duplicate" if s_key in seen else "New"
                    seen.add(s_key)
                    ticked = status == "New" if keep is None else s["path"] in keep
                    rows.append([ticked, s["title"], ", ".join(s["artists"]), s["album"], s["kind"],
                                 datetime.fromtimestamp(s["time"]).strftime("%d %b %Y, %H:%M"), status, i, s["time"]])
                for r in sorted(rows, key=lambda r: ("New", "Duplicate", "Already done").index(r[STATUS])):
                    self.store.append(r)      # new songs first, so they are easy to see
                if bad:
                    self.message = (self.message + " " if self.message else "") + (f"{bad} file{'' if bad == 1 else 's'} could not be read.")
                self.refresh()
            threading.Thread(target=work, daemon=True).start()

        def searched(self, *_):
            self.message = None
            self.filter.refilter()
            self.refresh()

        def matches(self, model, it, _):
            days = DATES[self.dates.get_active()][1]
            if days is not None:
                midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
                if model[it][TIME] < (midnight - timedelta(days=days)).timestamp():
                    return False
            q = self.search.get_text().casefold()
            return not q or any(q in (model[it][c] or "").casefold() for c in (TITLE, ARTIST, ALBUM))

        def toggled(self, _cell, path):
            if not self.busy:
                it = self.filter.convert_iter_to_child_iter(self.filter.get_iter(path))
                self.store[it][TICK] = not self.store[it][TICK]
                self.message = None
                self.refresh()

        def tick(self, rule):
            """Changes only the songs on show."""
            for r in self.filter:
                it = self.filter.convert_iter_to_child_iter(r.iter)
                self.store[it][TICK] = rule(self.store[it])
            self.message = None
            self.refresh()

        def refresh(self):
            n = sum(r[TICK] for r in self.filter)      # only songs on show are converted
            self.go.set_label("Stop" if self.busy else f"Convert {n} song{'' if n == 1 else 's'}" if n else "Convert")
            self.go.set_sensitive(self.busy and not self.stop or bool(n and self.dst.chosen) and not self.busy)
            self.open.set_sensitive(bool(self.dst.chosen))
            for w in [self.src, self.dst, self.search, self.dates, *self.pickers]:
                w.set_sensitive(not self.busy)
            if self.busy:
                return
            if self.message:
                text = self.message
            elif not self.src.chosen:
                text = "Start by choosing the folder with your songs."
            elif not self.store.iter_n_children(None):
                text = "No M4A or Opus songs in this folder."
            elif not self.dst.chosen:
                text = "Now choose where to save the MP3s."
            elif not len(self.filter):
                text = "No songs match this date or search."
            else:
                text = f"{n} of {len(self.filter)} songs ticked"
                if len(self.filter) < len(self.store):
                    text += f" ({len(self.store)} in the folder). Only the songs shown will be converted."
            self.info.set_text(text)

        def go_clicked(self, _b):
            if self.busy:
                self.stop = True
                self.info.set_text("Stopping after the current songs...")
                self.refresh()
                return
            songs = [self.songs[r[INDEX]] for r in self.filter if r[TICK]]
            chosen = {self.songs[r[INDEX]]["path"] for r in self.store if r[TICK]}
            folder = Path(self.dst.chosen)
            self.busy, self.stop = True, False
            self.bar.set_fraction(0)
            self.bar.set_text(f"0 of {len(songs)}")
            self.bar.show()
            self.refresh()
            self.info.set_text("Converting...")
            threading.Thread(target=self.work, args=(songs, folder, chosen)).start()

        def work(self, songs, folder, chosen):
            ok, problems, left = 0, [], chosen
            try:
                folder.mkdir(parents=True, exist_ok=True)
                plan = pick_names(songs, folder)

                def one(job):
                    if self.stop:
                        return None
                    convert(*job)
                    return True
                with ThreadPoolExecutor(os.cpu_count() or 2) as pool:
                    tasks = {pool.submit(one, j): j[0] for j in plan}
                    for i, task in enumerate(as_completed(tasks), 1):
                        name = tasks[task]["title"]
                        try:
                            if task.result():
                                ok += 1
                                left.discard(tasks[task]["path"])
                        except Exception as e:
                            problems.append(f"{name}: {e}")
                        if not self.stop:
                            GLib.idle_add(self.progress, i, len(plan), name)
            except Exception as e:
                problems.append(str(e))
            GLib.idle_add(self.finished, ok, problems, left)

        def progress(self, i, total, name):
            self.bar.set_fraction(i / total)
            self.bar.set_text(f"{i} of {total}")
            if not self.stop:
                self.info.set_text(f"Converted: {name}")

        def finished(self, ok, problems, left):
            stopped, self.busy, self.stop = self.stop, False, False
            if self.closing:
                Gtk.main_quit()
                return
            self.bar.hide()
            text = f"{'Stopped' if stopped else 'Done'}. {ok} song{'' if ok == 1 else 's'} converted."
            if problems:
                text += f" {len(problems)} had a problem."
                d = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.WARNING,
                                      buttons=Gtk.ButtonsType.OK, text="Some songs could not be converted")
                d.format_secondary_text("\n".join(problems[:10]) + ("\n..." if len(problems) > 10 else ""))
                d.connect("response", lambda d, _r: d.destroy())
                d.show()
            self.scan(text, keep=left)   # only songs that were not finished stay ticked

        def on_close(self, *_):
            if self.busy:
                self.closing = self.stop = True
                self.info.set_text("Finishing the current songs, then closing...")
                self.refresh()
                return True
            Gtk.main_quit()

    Window()
    Gtk.main()


if __name__ == "__main__":
    main()
