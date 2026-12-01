# SublimeADS

Search NASA ADS from Sublime Text and append BibTeX entries (with
`surname_firstword_year` citation keys) to a target `.bib` file.

## Install

Copy the `SublimeADS` folder into your Sublime Text `Packages` directory:

- macOS: `~/Library/Application Support/Sublime Text/Packages/`
- Linux: `~/.config/sublime-text/Packages/`
- Windows: `%APPDATA%\Sublime Text\Packages\`

(Find it quickly via **Preferences → Browse Packages…**)

## Requirements

The plugin calls an external Python interpreter to talk to ADS, so Sublime's
embedded Python needs no extra packages. That interpreter must have:

```bash
pip install ads
```

and an ADS API token, provided either by the `ADS_DEV_KEY` environment variable
or a `~/.ads/dev_key` file.

Set which interpreter to use by editing `ADS.sublime-settings`:

```json
{
    "python_path": "/usr/local/bin/python3"
}
```

## Usage

From the Command Palette (`Cmd/Ctrl+Shift+P`):

1. **ADS: Set Target BibTeX File** — pick from a quick-panel list of `.bib`
   files found in the directory of the current file (and one level down), or
   choose *Create new .bib file…*. Persisted in `ADS.sublime-settings` and
   changeable between queries.
2. **ADS: Search** — the query field appears inline in the Command Palette
   overlay. Type a query; results appear in the quick panel showing the
   title + year, authors, and an abstract preview (three rows per entry).
3. Select a result — its BibTeX is fetched, its citation key is rewritten to
   `surname_firstword_year`, and it is appended to the target file.

Network calls run on a background thread, so Sublime stays responsive.
