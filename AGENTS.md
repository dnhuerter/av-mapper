# Where code belongs

Read this before changing code. Update it in the same pull request when a module is added or its job changes.

## Modules

| Module | Owns |
|---|---|
| `check_new_recordings.py` | The nightly run: `scan()` calls the steps in order. Also still holds Drive access, the transcript cache, feedback sync and mail sending. **It must not grow.** |
| `detection.py` | What a recording is: names and episode codes, device, source, time, content, quality, voices, sessions, script match, confidence |
| `analyse_audio.py` | Audio models. Runs as a separate process in `.venv-analysis`; nothing imports it |
| `transcribe_audio.py` | Whisper. Runs as a separate process in `.venv-whisper`; nothing imports it |
| `workers.py` | Keeps those two processes up for a whole run: start, question and answer, crash, timeout |
| `local_copies.py` | Downloaded Drive files: which are complete, how many at a time, which may be deleted |
| `word_times.py` | Start time of every word in a transcript; transcribing older recordings again to get them |
| `drive_docs.py` | Text of the documents in a Drive folder: fetched once, again only when changed |
| `project_docs.py` | Project documents: scripts, production plan, people, matching sessions to the plan, open points |
| `editorial.py` | Script coverage and the check for a missing ending |
| `workspace.py` | The editor's own show folder, read only: what is in the edit, mastered or music |
| `releases.py` | Podcast feed, release rhythm and deadlines |
| `questions.py` | Questions to the user and what takemap learns from the answers |
| `search.py`, `recall_delivery.py` | Recall: search and mail replies; sending each reply safely |
| `report_mail.py` | All mail wording and layout, English and German |
| `timeline.py`, `projectmap.py` | Timeline and charts; project map |
| `pages.py` | Local server behind the mail's timeline link: hands out timeline and project map only |
| `daw.py` | Rough cuts per DAW and AAF |
| `sources.py`, `shares.py` | Local folders and external drives; shared Drive projects |
| `storage.py`, `config.py` | Atomic writes, reading saved JSON (`read_json`) and the index lock; settings |
| `problems.py` | Errors: a warning in the log (`warn`), the macOS notification, announcing a stopped run |
| `background.py` | One project folder, local or on Drive, in the background: launchd job, retries, notification and mail when it is done |
| `testrun.py` | Test drive and its report |
| `benchmarks/spoken.py`, `benchmarks/speak.py` | Test recordings with known mistakes, read by a real run; the synthetic voices behind them. Development only |
| `macos/core/` | Read-only data for the Mac app. `macos/web/` displays it, `macos/*.swift` is the shell, `macos/icon.py` draws the app icon |

## Where new code goes

- **How a recording is recognized or matched:** `detection.py`, or `project_docs.py` if a plan or script decides it. Never in the mail, timeline or app code.
- **A new sentence in a mail:** `report_mail.py`, in both languages.
- **A new setting:** read it through `config.py` and add it to `avmapper.config.example.json`.
- **A model that runs in its own venv:** a file with a function `answer(...)`, called through `workers.ask`.
- **Drive, mail or transcription code:** a module of its own, called from `check_new_recordings.py`.
- **A new job that fits no row above:** a new module and a new row.
- **A module the Mac app imports:** also add it to the copy list in `macos/build.sh`.

## Rules

1. Search for an existing function before writing one. Episode codes, for example, are parsed only in `detection.py`.
2. Never swallow an error silently. Report it with `problems.warn`, and leave the recording unprocessed so the next run retries it.
3. Every recognition mistake found in practice becomes a case in `benchmarks/run.py`, with made-up names.
4. Original recordings are only read. Never rename, move or change them; link to them.
5. No real names, project names, folders, IDs, mail addresses or logins in the repo.

## Checked on every pull request

- `python3 -m pytest`
- `python3 benchmarks/run.py` fails if a recognition case fails. The audio cases need local models and are skipped there.
- `check_new_recordings.py` may not have more lines than on the target branch. To add something there, move something out.
