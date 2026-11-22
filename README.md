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
├── requirements.txt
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

They cover (61 tests) parsing (txt, docx, text PDF, scanned PDF), retrieval, the answer contract, the repair retry,
quote verification, error mapping and the API flow, all with a fake model.

## Build the .exe

```bat
pip install -r requirements-build.txt
pyinstaller NutriChek.spec
```

The result is `dist\NutriChek.exe` (single file, no console window). Send that file to the user.

**Updates in v1 are manual:** build a new `.exe` and replace the old one. Her settings, sessions and document
live in `%APPDATA%\NutriChek` and survive a replacement.

If Windows SmartScreen warns about an unknown publisher, choose "More info" then "Run anyway". Code signing
would remove the warning but is outside v1.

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
removed), up to 30 per run. Results appear in a table as they arrive: Да (with quote and location),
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

### Document library

Every loaded document is stored once (the same content is not duplicated) and each session has its own
document. A new session starts with the document of the current one. The arrow on the document card opens the
library: pick another document for this session, delete one (sessions that used it become empty), or upload a
new one. Old databases with a single document are migrated automatically on first start.

### Background sessions

A question or batch keeps running when you switch to another session. A pulsing dot marks a running session,
a green dot a session with a finished result you have not seen. Each session keeps its own unsent draft. At most
`MAX_PARALLEL_CALLS` (3) model calls run at once; `INDEX_CACHE` (3) documents are kept ready for search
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
- **API key** is stored in plain text in `config.json` (as requested), shown only masked, never logged.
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

## Future phase: auto-update (not implemented in v1)

Planned: PyInstaller + PyUpdater (or a small custom updater). The code is already shaped for it:

- the version lives in one place, `backend/__version__` (exposed to the UI by `bootstrap`);
- all user data is outside the install folder (`%APPDATA%\NutriChek`), so replacing the program is safe;
- a new `check_for_update()` / `install_update()` pair can be added to `backend/api.py` and called from a
  button in the settings panel without touching the rest of the code.

Until then, updates are manual: replace the `.exe`.
