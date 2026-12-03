# NutriChek

A desktop app (Windows and macOS) for a nutritionist-in-training. She loads one large document about vitamins,
minerals and related topics, then asks questions or states a guess. NutriChek answers **strictly from
that document**: `Да` with an exact quote and its location, or `Нет` when the document does not say it.
The interface is in Russian.

- Python 3.11+, pywebview (WebView2) window, HTML/CSS/JS UI, no Node.js build step
- SQLite for sessions and history, `config.json` for settings
- OpenAI-compatible API (ZvenoAI by default)
- Packaged into one `.exe` with PyInstaller

## File tree

```
NutriChek/
├── main.py                  # starts the pywebview window, exposes the Python API to JS
├── backend/
│   ├── api.py               # the JS bridge: every method the UI can call
│   ├── ai_client.py         # OpenAI-compatible client, API error -> Russian message
│   ├── engine.py            # retrieval -> model -> strict contract validation -> one repair retry
│   ├── batch.py             # list of claims: grouping, per-item validation, CSV export
│   ├── prompts.py           # all model instructions (English)
│   ├── documents.py         # .txt/.docx/.pdf parsing, chunking, BM25 retrieval, quote verification
│   ├── storage.py           # SQLite: sessions, messages, the active document
│   ├── settings.py          # config.json (API key never leaves Python in full)
│   ├── errors.py            # short Russian error messages
│   ├── log.py               # logging with API-key redaction
│   ├── vault.py             # API key encrypted with the Windows account (DPAPI)
│   ├── ocr.py               # scanned PDFs through the OCR built into Windows
│   ├── exporters.py         # session/answer -> Word and PDF
│   ├── claims_file.py       # lists of claims from .txt/.docx/.xlsx/.csv
│   ├── updater.py           # update check against GitHub Releases
│   ├── describe.py          # short descriptions and keywords of files
│   ├── richtext.py          # the formatting language of answers + strip_markup
│   ├── history.py           # memory of the last exchanges for follow-up questions
│   ├── themeboot.py         # writes web/boot.js so the app starts in the saved theme
│   └── paths.py             # %APPDATA%/NutriChek, PyInstaller resource paths
├── web/
│   ├── index.html
│   ├── style.css            # theme tokens, breathing background, all animations
│   ├── app.js               # sessions, Q&A flow, clarification picker, upload, settings
│   └── fonts/fonts.css      # optional offline fonts
├── tests/                   # offline tests (no network, no pywebview)
│   ├── test_backend.py
│   └── test_batch.py
├── tools/make_icon.py       # regenerates assets/icon.ico
├── assets/icon.ico
├── NutriChek.spec           # PyInstaller spec
├── installer.iss            # Inno Setup script -> NutriChek-Setup.exe
├── requirements.txt
├── requirements-ocr.txt     # optional Windows OCR packages
└── requirements-build.txt
```

## Setup and run (Windows)

1. Install Python 3.11 or 3.12 from python.org (tick "Add python.exe to PATH").
2. In the project folder:

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

Add `--debug` (`python main.py --debug`) to open the browser developer tools.

WebView2 is built into Windows 11 and current Windows 10. If the window is blank on an old PC, install the
"Evergreen WebView2 Runtime" from Microsoft.

First launch: click the gear, paste the ZvenoAI API key, press **Проверить соединение**, then **Сохранить**.
Drop a `.txt`, `.docx` or text `.pdf` into the left panel.

## Tests

```bat
pip install -r requirements-build.txt
python -m unittest discover -s tests -v
```

They cover (127 tests) parsing (txt, docx, text PDF, scanned PDF), retrieval, the answer contract, the repair retry,
quote verification, error mapping and the API flow, all with a fake model.

## Build the .exe

```bat
pip install -r requirements-build.txt
pyinstaller NutriChek.spec
```

The result is `dist\NutriChek.exe` (single file, no console window). Send that file to the user.

Her settings, sessions and documents live in `%APPDATA%\NutriChek` and survive any update.

If Windows SmartScreen warns about an unknown publisher, choose "More info" then "Run anyway". Code signing
would remove the warning but is outside v1.

## Windows installer and releases (v1.1)

`installer.iss` is an [Inno Setup](https://jrsoftware.org/isinfo.php) script. The workflow
`.github/workflows/build-windows.yml` builds `NutriChek.exe` and then `NutriChek-Setup.exe` on GitHub:

1. Actions → **Build Windows app** → **Run workflow**, then download the artifact **NutriChek-Setup**.
2. Or push a tag such as `v1.2.0`: both files are attached to the GitHub Release, and the in-app button
   **Проверить обновления** (Settings) finds it. Keep `backend/__init__.py` `__version__` in step with the tag.

The installer is per-user (no administrator rights), Russian, creates Start-menu and desktop shortcuts, closes a
running NutriChek when updating and never touches `%APPDATA%\NutriChek`. It is not code-signed, so SmartScreen
asks once: **More info → Run anyway**.

## What is new in 1.1

- Interface: zoom 85–150 % (Settings, or Ctrl +/−/0), hotkeys (listed in Settings), pinned sessions.
- Under every answer: copy, bookmark, personal note, open the document at the quote, save as Word or PDF.
- Top bar: search over the whole history, bookmarks, statistics ("стоит повторить" lists claims the document did
  not confirm; they disappear once the same claim later gets Да), save the whole session as Word or PDF.
- Lists of claims: load from `.txt`, `.docx`, `.xlsx`, `.csv`; no 30-claim limit (ceiling 500).
- In-app document viewer with the quote highlighted (`document_view` in `backend/api.py`).
- Scanned PDFs are recognised with the OCR built into Windows (`backend/ocr.py`, packages in
  `requirements-ocr.txt`; needs a recognition language in Windows, Russian for Russian text). Without it the old
  scanned-PDF message is shown.
- API key encrypted with the Windows account (`backend/vault.py`).
- Update check and one-click install from GitHub Releases (`backend/updater.py`).
- New tests: `tests/test_v11.py`. `python tests/ocr_windows_check.py` checks real OCR on a Windows PC.

## What is new in 1.3

- **Formatted answers.** In «Объяснение» the model may use `**bold**`, `*italic*`, colours `{green:..}` `{red:..}`
  `{orange:..}` `{blue:..}` `{gray:..}`, lists, `## headings` and `| tables |` (`backend/richtext.py` describes the
  language, `richBlocks` in `web/app.js` builds elements from it, never raw HTML). Copy, export, bookmarks, search and
  the model's own memory use the plain text (`strip_markup`).
- **The model does the work.** The explanation prompt now asks it to add up, compare, convert and combine facts from
  several excerpts, to show the numbers it used and to mark what is missing instead of inventing it. Quotes are still
  verified verbatim. A language model can slip in arithmetic: the calculation is shown so it can be checked, and
  «Подумать ещё раз» (thinking) helps with longer sums.
- **Memory of the chat.** The last few exchanges (Settings → «Помнить предыдущие вопросы», default 3, 0 = off) go to the
  model as `<history>` (`backend/history.py`), marked as «not evidence». A short follow-up («сложи», «а для детей?») also
  looks up the files with the previous question and the excerpts it quoted (`retrieval_query` in `backend/engine.py`),
  so the same passages are found again. It works in both modes.
- **Dark start without a flash.** The webview keeps no localStorage between runs, so `main.py` writes the saved theme
  into `web/boot.js` (`backend/themeboot.py`) and `index.html` loads it first, together with an inline background
  colour. The webview also keeps its storage between runs now (`private_mode=False`, `%APPDATA%\NutriChek\webview`).

## macOS version (Apple Silicon)

The app is the same code; only the packaging differs. User data lives in
`~/Library/Application Support/NutriChek`. A Mac app can only be built on a Mac, so it is built in the
cloud by GitHub Actions (`.github/workflows/build-mac.yml`, runner `macos-14`, arm64).

**Get the installer**

1. Put the project in a GitHub repository (private is fine).
2. Open the **Actions** tab, choose **Build macOS app**, press **Run workflow**.
3. When it is green (about 5 minutes), open the run and download the artifact **NutriChek-mac**
   (a zip with `NutriChek.dmg`). Pushing a tag like `v1.0.0` also attaches the `.dmg` to a Release.

**Install (for the user)**

1. Open `NutriChek.dmg`, drag **NutriChek** onto the **Applications** (Программы) folder in the same window.
2. Open Launchpad (or Finder, Программы) and start NutriChek. To keep it in the Dock, right-click its icon,
   Options, Keep in Dock.
3. The first start: the app is not signed with a paid Apple developer certificate, so macOS may say it cannot
   verify the developer. Right-click the app, choose **Открыть**, then **Открыть** again. If the message says
   the app is "damaged", run once in Terminal: `xattr -cr /Applications/NutriChek.app`. Or:
   System Settings, Privacy and Security, **Всё равно открыть**. This is needed only once.

**Build it yourself on a Mac**

```sh
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-build.txt
pyinstaller --noconfirm --clean NutriChek.spec      # dist/NutriChek.app
```

Updates are manual: build a new `.dmg`, drag the new app over the old one. Settings, sessions and documents
survive.

## Where to change model and API settings

- **In the app** (normal way): gear icon. API key, model ID, base URL. Saved to `%APPDATA%\NutriChek\config.json`.
- **Defaults for a fresh install:** `DEFAULTS` in `backend/settings.py`.
- **Advanced values** (only in `config.json`, not shown in the UI):

| key | default | meaning |
|---|---|---|
| `context_chars` | 100000 | documents up to this size are sent to the model in full |
| `retrieval_chars` | 36000 | for larger documents: size of the locally selected excerpts |
| `request_timeout` | 120 | seconds |
| `explain` | true | short explanation under each answer (also a switch in Settings) |
| `model_label` | DeepSeek V4.1 Flash | name shown in the top bar |

- **Model instructions:** `backend/prompts.py`.

## Architecture

```
UI (web/)  --window.pywebview.api-->  backend/api.py
                                         |-- documents.py   parse -> chunks -> BM25 index
                                         |-- engine.py      build context, call model, validate
                                         |      |-- prompts.py
                                         |      '-- ai_client.py  (OpenAI-compatible HTTP)
                                         |-- storage.py     SQLite
                                         '-- settings.py    config.json
```

How a question is answered:

1. The document was split into chunks at load time, labelled by page (`Стр. 12`) and/or section heading.
2. If the document fits `context_chars`, the full text goes to the model. Otherwise the best chunks are chosen
   locally (BM25 with Russian-friendly stemming plus neighbouring chunks) and the answer notes that the check
   covered the most relevant fragments.
3. The model must return the JSON contract (`status`, `verdict`, `quote`, `source_location`,
   `clarification_options`, `clarification_question`).
4. The app validates it. A `yes` is accepted only if the quote is found **verbatim** in the document
   (case, spacing and quote style are ignored). The shown location is the real chunk label, not the model's claim.
   Invalid JSON or an unverifiable quote triggers one stricter retry, then an error. An answer is never fabricated.
5. `clarify` opens the keyboard picker (Up/Down, Enter, Esc, mouse, plus "Другое" with free text). The chosen
   option is sent back and the model must then answer yes/no.
6. Only a finished answer is saved to history. Each question is checked independently (no chat memory), which
   keeps it strict and saves tokens.

Reasoning is off by default (see "Thinking" below).

### Explanation under each answer

Every Да/Нет can carry one short plain-language sentence (what the quote means, or what the document says
instead). It is on by default and can be switched off in Settings ("Пояснение к ответу"), which also makes
answers a little faster and cheaper (`explain` in `config.json`). The explanation is generated from the
document only. Unlike the quote, it is not verified word for word, so the quote remains the proof.

### Batch check (list of claims)

The list button in the input bar opens "Проверка списка": one claim per line (numbering and bullets are
removed), up to 500 per run (a safety ceiling; the old limit of 30 is gone). Results appear in a table as they arrive: Да (with quote and location),
Нет, Уточнить (the model asks what to specify) or Ошибка.

- Claims go to the model in groups of 5 (3 for a large document that needs local excerpt search), so the
  document is sent once per group instead of once per claim.
- Each result is validated on its own. Only the failed items are asked again, once. An item that still fails
  is shown as "Ошибка", never as a made-up answer. A "Да" always has a quote found verbatim in the document.
- It runs in a background thread; the page polls its status. "Остановить" keeps the finished results.
- A fatal problem (wrong key, no internet, unknown model) stops the run and keeps what was already checked.
  A rate limit waits 8 seconds and retries once.
- The finished table is saved in the session history and can be exported as CSV (semicolons, UTF-8 with BOM,
  opens correctly in Excel; cells that start with `=`, `+`, `-` or `@` are escaped).
- One batch at a time across the whole app. While it runs you can switch to other sessions and keep asking there
  (see "Background sessions"); coming back to the session shows the live table again.
- Output budget for a model that thinks before answering: 3000 tokens for a single question, 6000 for a
  group. If the model spends it all on thinking, the app says so instead of showing an empty answer.

- The finished table can also be saved as a Word file (.docx: table with verdicts, quotes and locations).

### Thinking (reasoning) and token usage

The spark button in the input bar turns on "Размышление": the request carries `reasoning_effort: "high"`
(otherwise `"low"`) and the token budget is tripled. If the service rejects the parameter, the app falls back
to a plain request and remembers that. Every answer shows the document name, whether thinking was on and the
token count (including tokens spent on thinking). A single Да/Нет without thinking has a
"Подумать ещё раз" button that repeats the same question with thinking on.

### Mode "Объяснение"

The switch above the input bar changes "Проверка" (strict Да/Нет) to "Объяснение": a free-form question
answered in a few sentences from the document, with up to 5 quotes. Quotes are verified word for word and
unverifiable ones are dropped. When none survives, the card says it is a retelling without a literal quote.
If the document does not cover the question, the answer says so. The batch button is disabled in this mode.

### Knowledge base: folders and the eye (v1.2)

Files live in named **folders**: create the folder first, then add files to it (the «+» on the folder, drag and
drop onto the folder, or «С компьютера» to take every .txt/.docx/.pdf of a disk folder, subfolders included).
A folder has an **eye**: open = the model may search its files in this session, closed = it may not. The eye is
remembered per session; a new session inherits the eyes of the current one, and a new folder is open. The same
content is stored once per folder. The first folder-less state of old databases is migrated into «Без папки».

A question searches all files of all open folders at once (`LibraryIndex` in `backend/documents.py`). With several
files every chunk label starts with the file name, so a quote always shows its file and «В документе» opens that
exact file at the quote. With a single open file the labels stay as they were.

Marks right of each file after a question (also saved with the answer, so they return when the session is
reopened): ✓ green = the file's text reached the model with a strong match, ~ yellow = words match but weakly
(best match below 35 % of the overall best, or not selected), ✗ orange = nothing. The file the answer quotes gets
a ring. The marks are computed by the same keyword search that feeds the model (`LibraryIndex.scan`), sent to the
page as the `scan` event before the model call, and the eye animation (`scanEye` in `web/app.js`) plays them
over about two seconds. With reduced-motion the marks simply appear.

Each file can carry a short description and keywords (menu of the folder → «Описать файлы (ИИ)», see
`backend/describe.py`): written only for files without one, never over a description edited by hand. Until then
the first words of the file are shown. Importing runs in the background (`import_status`), failed files are listed
with a reason and do not stop the rest.

### Background sessions

A question or batch keeps running when you switch to another session. A pulsing dot marks a running session,
a green dot a session with a finished result you have not seen. Each session keeps its own unsent draft. At most
`MAX_PARALLEL_CALLS` (3) model calls run at once; `INDEX_CACHE` (3) file sets are kept ready for search
(both in `backend/api.py`). Deleting a session cancels its work.

## Decisions on details the brief left open

- **Default model ID** is `deepseek/deepseek-v4.1-flash` (the full ID from the ZvenoAI catalog, in the form
  `vendor/model`). The label "DeepSeek V4.1 Flash" is only a display name.
- **Gold** appears in exactly six places: active-session bar, "Да" badge outline, section-divider dots,
  gear hover glint, title underline, line under the session name in the top bar.
- **Partly scanned PDFs:** if fewer than half the pages have text, the scanned-PDF warning is shown. If a few
  pages are empty, the document loads and the card lists the skipped pages, so a missing page is never silent.
- **Cross-language:** retrieval for a large document matches words, so a question in another language than the
  document may miss fragments. Small documents (sent in full) are not affected.
- **Deleting the last session** creates a fresh empty one. Deleting asks for confirmation inline.
- **Passwords/encrypted PDFs** are refused with a clear message.
- **API key** is encrypted with the Windows account (DPAPI) in `config.json` under `api_key_enc`, shown only masked, never logged. Elsewhere (macOS, development) it stays in plain text as before. An older plain key is encrypted on first start.
- The UI has no emoji and only inline SVG icons.

## Fonts

The UI loads Inter Tight (fallback Manrope) from Google Fonts, which needs internet (the app needs it anyway
for the API). For fully offline fonts: put the variable `.woff2` files into `web/fonts/` and swap the Google
Fonts `<link>` in `web/index.html` for `fonts/fonts.css` (see the comment in that file).

## Troubleshooting

- Log file: `%APPDATA%\NutriChek\nutrichek.log` (the API key is redacted).
- "Модель с таким идентификатором не найдена": check the model ID in Settings.
- "Документ слишком большой": the app already retries with fewer excerpts once; choose a model with a larger
  context or lower `retrieval_chars`.

## Auto-update

Done in 1.1 as a manual button (Settings → Обновления), see "Windows installer and releases". The app never
updates by itself in the background.
