# Setup (macOS)


1. Python 3.11 with `pip install -r requirements.txt` (Google Drive client and `pyaaf2` for the AAF to share), optionally `py-ptsl` for Pro Tools sessions. For transcription, a venv `.venv-whisper` with `mlx-whisper`.
2. ffmpeg for metadata, levels and quality: `brew install ffmpeg`. Without it everything still runs, just without those fields.
3. Analysis models (optional, each one works on its own): create `.venv-analysis` with Python 3.11 and install
   `pip install "torch<2.6" "torchaudio<2.6" "numpy<2" panns_inference onnxruntime soundfile librosa matplotlib git+https://github.com/marianne-m/brouhaha-vad.git`.
   The first run downloads the models (PANNs about 330 MB, Brouhaha 47 MB, DNSMOS 1 MB, WeSpeaker 26 MB) to `~/panns_data` and `~/.cache/avmapper`.
   For the optional voice and synchronisation test, install the offline speech synthesiser with `brew install espeak-ng` or put its executable in `~/.local/bin`. With the WeSpeaker model installed, run `PYTHONPATH=tests .venv-analysis/bin/python -m unittest test_detection.VoiceModelTest`. This creates synthetic voices locally. Production scans do not require eSpeak NG.
4. Put the service account key (JSON) in `Credentials/` and share the Drive folders with the service account. audiomap asks Google for read access only (`drive.readonly`).
5. Copy `avmapper.config.example.json` to `avmapper.local.json` and fill it in (Drive folder IDs for recordings, scripts and the project folder, or a local project folder, optionally the local mirror of the recordings folder (`AVMAPPER_RECORDINGS_DIR`) so nothing gets downloaded, more sources such as Dropbox, OneDrive or `/Volumes` (`AVMAPPER_SOURCES`), editing folder (`AVMAPPER_SCHNITT_DIR`, it gets `1 Recordings` and `2 Edit`), the show folder around it with masters and music is found and read on its own (`AVMAPPER_WORKSPACE_DIR` only to override), optionally the DAW (`AVMAPPER_DAW`, otherwise detected) and `AVMAPPER_SHARE_AAF=0` to skip the AAF, mail addresses, mail language, optionally the show's podcast feed `AVMAPPER_FEED_URL` and lead times `AVMAPPER_LEAD_DAYS`). This file stays local.
6. Adjust `com.avmapper.checkrecordings.plist.example` (paths, SMTP app password; it runs daily at 06:00, change `StartCalendarInterval` for another time), copy it to `~/Library/LaunchAgents/` and load it:
   `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.avmapper.checkrecordings.plist`

   macOS asks once whether Python may read the Dropbox/OneDrive folders and removable volumes; allow it, or the scheduled run sees nothing there (System Settings → Privacy & Security → Files and Folders).

7. Projects from other teams (optional): create an OAuth client of type "Desktop app" in Google Cloud, save it as `Credentials/oauth_client.json`, and sign in once as the audiomap account with `python3 shares.py --login` (read-only scope; the token stays in `Credentials/`). From then on every run also handles the shared folders. Receivers per project live in `.cache/projects.json` (`"recipients": [...]`); edit them there.

Run once by hand: `python3 check_new_recordings.py`. Tests: `python3 -m unittest discover tests`.

**When a run stops or is slow.** The log names each recording as it starts (`Recording 3/12: ...`), and every problem is one `Warning:` line with its cause. To look at one recording alone, ask the model process directly:

- Sound: `.venv-analysis/bin/python -I analyse_audio.py take.wav`
- Text: `echo '["take.wav", "mlx-community/whisper-small-mlx"]' | .venv-whisper/bin/python -I workers.py transcribe_audio.py`

The next run continues an interrupted one: complete downloads stay in `downloads/by-id/`, transcripts in `.cache/transcripts/`, sound analyses in `.cache/pending_analysis/` until the recordings are indexed.

**What gets cleaned up.** Every run deletes the project documents it downloaded once they are read, and downloaded recordings that are older than 30 days, neither on Drive nor indexed, and not linked from `1 Recordings`. Indexed recordings stay, because the rough cuts and the Mac app play them from there. Originals are never touched.

Device name patterns: copy a group from `DEVICE_GROUPS` in `detection.py` into `devices.local.json` (gitignored) and change it, e.g. `{"rode": {"name": "^rec\\d+"}}`. Environment variables override `avmapper.local.json`. Tool paths: `AVMAPPER_FFPROBE`, `AVMAPPER_FFMPEG`, `AVMAPPER_ANALYSIS_PYTHON`. Limits: `AVMAPPER_NOISE_FLOOR_STUDIO`, `AVMAPPER_NOISE_FLOOR`, `AVMAPPER_C50_MIN`.

## One project folder in the background

`python3 background.py "/path/to/project"` (or `background.py <recordings> <documents>` if they are separate) starts the folder and returns at once. Close the window, use the Mac, close the lid: the work pauses while the Mac sleeps, goes on when it wakes and starts again after a restart. On mains power it keeps the Mac from falling asleep on its own, on battery it does not. A macOS notification and a short mail say when every recording is transcribed, or what is still open. Mail password and ffmpeg path come from the daily job (step 6), without it there is only the notification.

- **Little space:** originals are read where they are and never copied. Text, results and session files are written, but no AAF, because it would hold all audio a second time.
- **The Mac stays usable:** low priority for processor and disk, one folder at a time.
- **External drive:** if it is unplugged, the work waits for it.
- **Google Drive:** `python3 background.py drive:<folder id>`, with the ID from the end of the folder's link. If only the documents are on Drive: `python3 background.py <recordings> drive:<folder id>`. The folder has to be shared with the service account of step 4 above as a viewer. Recordings, videos included, are fetched in batches of up to 10 GB and deleted from the Mac as soon as they are indexed, and 5 GB always stay free. Drive itself is only read. Transcripts and reports stay, but playing a recording or opening its rough cut needs the original on the Mac.

Each folder has its own index in `.cache/folders/`, with the log in `run.log`. Rough cuts go to `~/avmapper/`, one folder per project. If macOS asks whether Python may read the folder, allow it. Recordings that arrive later are found by themselves: a small job looks into finished folders every hour and starts the ones with new recordings. A stopped folder stays stopped.

To stop it early: the same command with `--stop`, or Stop in the Mac app. A later start goes on from there.

## Google sign-in for the Mac app

The app operator does this once, users only click `Connect Google`.

1. In [Google Cloud](https://console.cloud.google.com/), enable the Google Drive API and fill in the consent screen (audience: external, scope `drive.metadata.readonly`).
2. Create an OAuth client of type "Desktop app" and save it as `Credentials/oauth_client.json`, the same file as in step 7. It never enters the repo.
3. Build the app ([macos/README.md](../macos/README.md)). `build.sh` puts the client into it.

While the consent screen is in testing, only listed test users can sign in and Google ends each sign-in after 7 days. Published but not yet verified, Google shows a warning and allows 100 users in total.

## Test drive: try it on real material in minutes

Everything that needs real data is tested in one go on an external drive. Set the drive up once, double-click, read the report.

**How to set up the drive.** One folder per project at the top level of the drive; audiomap treats each one as its own project with its own index, voices and mail. Inside, any structure works, the way a team really keeps it:

```
TEST DRIVE/
  Talk podcast/          two hosts, one guest now and then
    Recordings/          one session as it came off the recorder (e.g. ZOOM0001_Tr1.WAV, _Tr2, _TrLR)
    Docs/                production plan or to-do list, one script or outline per episode
  Knowledge podcast/     solo host with guests
    ...                  host takes, a remote call with its local double-ender, scripts, a copy per person
  Documentary/           lots of reportage
    ...                  field recorder, lavaliers, camera clips, phone memos, atmos, a plan with places
```

**What is worth putting in, per project:**

- at least one file from every device you use (recorder, lavalier, phone, camera, messenger), untouched, with its factory name
- one multitrack session (all tracks of one take), and if you have one, a take where the recorder was stopped and restarted
- a production plan, a to-do list or call notes with dates, people and places (any format: Doc, Sheet, PDF, Word, text)
- the scripts, and if each person gets their own copy, those copies too
- a few things nobody labelled: a voice memo, an atmo, a file called "Neue Aufnahme 12"

**Run it.** Plug in the drive and double-click `Set up test drive.command` in the avmapper folder. It updates audiomap, checks the setup (ffmpeg, transcription, analysis models, which it downloads now if missing, AAF, mail, the daily job, which it repairs if it points to an old folder), finds the drive (it asks once if several are plugged in and remembers the answer), runs every project fresh and on its own, and opens `Desktop/avmapper test run/Report.txt`: green, yellow or red for assignment, voices, plan, multitrack, rough cut per DAW, AAF, Recall (including "on drive Y, not connected right now"), check list, mail and timeline. The rough cuts land in `Desktop/avmapper test run/<project>/`. Your Drive projects, your daily index and other teams are not touched; test mails go only to you (`AVMAPPER_TEST_RECEIVER`, else your own receiver address). The drive is only read.

**What only you can do (once):**

- allow access when macOS asks whether Terminal or Python may read the removable drive
- the mail app password for the audiomap sender (step 6 above, it lives in the launchd plist)
- the Google sign-in for shared projects: `python3 shares.py --login` (step 7 above)
- the Recall job that answers replies (below)

A big documentary drive can take a night: the window shows the progress, and the report opens when it is done.

## Answering Recall replies

To answer replies, adjust `com.avmapper.recall.plist.example` (paths, the same mail app password), copy it to `~/Library/LaunchAgents/` and load it with `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.avmapper.recall.plist`. It checks the inbox every 5 minutes over IMAP and answers only replies from your own receiver address.

While the daily run is working, Recall still answers searches. Answers to check list questions wait until the run is done, so nothing gets overwritten.

Recall keeps pending replies in the project's private `.cache/recall-outbox/` directory. A rejected reply stays unanswered and reuses the prepared text on the next run. After an interrupted SMTP submission, Recall checks the IMAP folder marked `\Sent` for the same Message-ID. It waits at least ten minutes before retrying an absent message. If the folder cannot be checked, the reply remains pending and Recall logs a warning. A confirmed submission removes the reply text. Only a receipt remains until IMAP confirms the Answered flag.

## Spoken test project (development only)

Neither the app nor the daily run needs this. The voices are `m22` and `f01` of [Kartoffel-TinyVoca](https://huggingface.co/SebastianBodza/Kartoffel-TinyVoca-Small) by Sebastian Bodza (CC-BY-4.0, about 60 MB, runs on the CPU). Name the model if you share its audio.

```
python3.11 -m venv .venv-voices
.venv-voices/bin/pip install torch numpy safetensors huggingface_hub
python3 benchmarks/spoken.py
```

It also needs `.venv-whisper`. The project stays in `.cache/spoken/project`, so you can use it for a background run as well: `python3 background.py .cache/spoken/project`.
