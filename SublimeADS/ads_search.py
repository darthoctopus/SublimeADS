"""Sublime Text plugin: search NASA ADS and append BibTeX to a target file.

Commands (Command Palette):
    ADS: Set Target BibTeX File   -> pick/create the output .bib path
    ADS: Search                   -> enter a query, pick a result, append BibTeX

The heavy lifting (ADS API access) runs out-of-process via ``ads_backend.py``
using the python interpreter configured in ADS.sublime-settings ("python_path",
default "python3"). That interpreter must have the ``ads`` package installed and
an ADS API token available (ADS_DEV_KEY env var or ~/.ads/dev_key).
"""
import json
import os
import re
import subprocess
import threading

import sublime
import sublime_plugin

SETTINGS_FILE = "ADS.sublime-settings"


def _settings():
    return sublime.load_settings(SETTINGS_FILE)


def _backend_path():
    return os.path.join(os.path.dirname(__file__), "ads_backend.py")


def _short(text, length=160):
    text = (text or "").strip().replace("\n", " ")
    return text if len(text) <= length else text[: length - 1] + "\u2026"


def _format_authors(authors, limit=3):
    if not authors:
        return "Unknown authors"
    shown = ", ".join(authors[:limit])
    if len(authors) > limit:
        shown += ", et al."
    return shown


def _run_backend(args, on_done):
    """Run the backend script in a thread; deliver parsed JSON to on_done on the UI thread."""
    python_path = _settings().get("python_path", "python3")
    cmd = [python_path, _backend_path()] + list(args)

    def worker():
        try:
            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=60,
            )
            if proc.returncode != 0 and not proc.stdout:
                result = {
                    "ok": False,
                    "error": proc.stderr.decode("utf-8", "replace").strip()
                    or "backend exited with error",
                }
            else:
                result = json.loads(proc.stdout.decode("utf-8", "replace"))
        except Exception as exc:  # noqa: BLE001
            result = {"ok": False, "error": str(exc)}
        sublime.set_timeout(lambda: on_done(result), 0)

    threading.Thread(target=worker, daemon=True).start()


def _find_bib_files(base_dir):
    """Return .bib files in base_dir and one directory level below it."""
    found = []
    try:
        for name in os.listdir(base_dir):
            full = os.path.join(base_dir, name)
            if os.path.isfile(full) and name.lower().endswith(".bib"):
                found.append(full)
            elif os.path.isdir(full):
                try:
                    for sub in os.listdir(full):
                        subfull = os.path.join(full, sub)
                        if os.path.isfile(subfull) and sub.lower().endswith(".bib"):
                            found.append(subfull)
                except OSError:
                    pass
    except OSError:
        pass
    return sorted(found)


class AdsAppendTextCommand(sublime_plugin.TextCommand):
    """Insert text at the end of the view (used to append BibTeX to a buffer)."""

    def run(self, edit, text):
        self.view.insert(edit, self.view.size(), text)


class AdsSetBibtexFileCommand(sublime_plugin.WindowCommand):
    """Configure the target .bib file between queries.

    Presents a quick-panel of .bib files discovered in the directory of the
    currently open file (and one level down) instead of free-text input.
    """

    def run(self):
        view = self.window.active_view()
        file_name = view.file_name() if view else None
        if file_name:
            base_dir = os.path.dirname(file_name)
        else:
            folders = self.window.folders()
            base_dir = folders[0] if folders else None

        if not base_dir:
            sublime.error_message(
                "No working directory: open a file (or folder) first."
            )
            return

        self.base_dir = base_dir
        self.bib_files = _find_bib_files(base_dir)

        # Menu: existing .bib files, plus an option to type a new name.
        self.items = [
            [os.path.basename(p), os.path.relpath(p, base_dir)]
            for p in self.bib_files
        ]
        self.items.append(["Create new .bib file\u2026", base_dir])
        self.window.show_quick_panel(self.items, self._on_pick)

    def _on_pick(self, index):
        if index < 0:
            return
        if index < len(self.bib_files):
            self._store(self.bib_files[index])
            return
        # "Create new" was chosen.
        self.window.show_input_panel(
            "New BibTeX file name:",
            os.path.join(self.base_dir, "references.bib"),
            self._on_new_name,
            None,
            None,
        )

    def _on_new_name(self, path):
        path = os.path.expanduser(path.strip())
        if not path:
            return
        if not os.path.isabs(path):
            path = os.path.join(self.base_dir, path)
        if not path.lower().endswith(".bib"):
            path += ".bib"
        self._store(path)

    def _store(self, path):
        s = _settings()
        s.set("bibtex_file", path)
        sublime.save_settings(SETTINGS_FILE)
        sublime.status_message("ADS target BibTeX file set to: %s" % path)


class QueryInputHandler(sublime_plugin.TextInputHandler):
    """Collect the query inline in the Command Palette overlay."""

    def name(self):
        return "query"

    def placeholder(self):
        return "ADS query"

    def preview(self, text):
        return "Search NASA ADS for: %s" % text if text.strip() else ""


class AdsSearchCommand(sublime_plugin.WindowCommand):
    """Prompt for a query, show results, and append the chosen BibTeX entry.

    The query is entered via a TextInputHandler so that, when launched from the
    Command Palette, the field appears inline in the palette overlay rather than
    in the bottom input panel.
    """

    def input(self, args):
        if "query" not in args:
            return QueryInputHandler()
        return None

    def run(self, query):
        query = query.strip()
        if not query:
            return
        sublime.status_message("ADS: searching\u2026")
        _run_backend(["search", query], self._on_results)

    def _on_results(self, result):
        if not result.get("ok"):
            sublime.error_message("ADS search failed:\n%s" % result.get("error"))
            return
        self.results = result.get("results", [])
        if not self.results:
            sublime.status_message("ADS: no results.")
            return

        items = []
        for r in self.results:
            year = " (%s)" % r["year"] if r["year"] else ""
            items.append(
                [
                    "%s%s" % (r["title"], year),
                    _format_authors(r["authors"]),
                    _short(r["abstract"]),
                ]
            )
        self.window.show_quick_panel(items, self._on_pick)

    def _on_pick(self, index):
        if index < 0:
            return
        # If the active file is itself a .bib file, write there; otherwise use
        # the configured target file.
        view = self.window.active_view()
        active_file = view.file_name() if view else None
        self.target_view = None
        if active_file and active_file.lower().endswith(".bib"):
            bibtex_file = active_file
            self.target_view = view  # append into the live buffer
        else:
            bibtex_file = _settings().get("bibtex_file", "")
        if not bibtex_file:
            sublime.error_message(
                "No target BibTeX file set.\n"
                "Run 'ADS: Set Target BibTeX File' first."
            )
            return

        r = self.results[index]
        sublime.status_message("ADS: fetching BibTeX\u2026")

        def on_bibtex(result):
            if not result.get("ok"):
                sublime.error_message(
                    "ADS export failed:\n%s" % result.get("error")
                )
                return
            if self.target_view is not None:
                self._append_to_view(self.target_view, result["bibtex"])
            else:
                self._append_bibtex(bibtex_file, result["bibtex"])

        _run_backend(["export", r["bibcode"], self._make_key(r)], on_bibtex)

    @staticmethod
    def _make_key(r):
        # Mirror backend.make_bibkey; computed here to pass as an argument.
        particles = {
            "a", "an", "the", "on", "of", "in", "at", "to", "for",
            "and", "or", "is", "are", "with", "from", "by", "about",
        }
        authors = r["authors"]
        surname = authors[0].split(",")[0].strip() if authors else "anon"
        words = re.findall(r"[A-Za-z0-9]+", r["title"] or "")
        first_word = "untitled"
        for w in words:
            if w.lower() not in particles:
                first_word = w
                break
        else:
            if words:
                first_word = words[0]
        clean = lambda s: re.sub(r"[^A-Za-z0-9]", "", s)
        return "%s_%s_%s" % (clean(surname), clean(first_word), r["year"] or "nd")

    def _append_to_view(self, view, bibtex):
        sep = "\n\n" if view.size() > 0 else ""
        view.run_command(
            "ads_append_text", {"text": sep + bibtex.rstrip() + "\n"}
        )
        sublime.status_message("ADS: appended BibTeX to current buffer.")

    def _append_bibtex(self, path, bibtex):
        try:
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
            needs_nl = os.path.exists(path) and os.path.getsize(path) > 0
            with open(path, "a", encoding="utf-8") as fh:
                if needs_nl:
                    fh.write("\n")
                fh.write(bibtex.rstrip() + "\n")
            sublime.status_message("ADS: appended BibTeX to %s" % path)
        except Exception as exc:  # noqa: BLE001
            sublime.error_message("Failed to write BibTeX:\n%s" % exc)
