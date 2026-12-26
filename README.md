# takemap

**The production memory for big audio projects.** Before anyone opens the DAW, takemap turns a mountain of raw recordings into a searchable, edit-ready production map, without moving or changing a single original.

Formerly avmapper. The repository, settings (`AVMAPPER_...`), folders and background jobs keep the old name for now, so existing setups go on running.

![One recording in the Mac app: sound values and files on the left, waveform and parallel tracks in the middle, transcript with script match on the right](docs/mac-app.png)

*The Mac app with made-up sample data.*

## The problem

A documentary easily collects 90+ hours of audio: studio sessions, field recorders, lavaliers, phone memos, messenger audio, remote calls and camera sound, spread over several clouds and a drawer of external drives. Before the edit can start, someone has to listen through all of it. What is this file? Who speaks? Which tracks belong together? Is the take usable, where does it fit in the script, and what is still missing? That is days of slow, error-prone work, and it starts again whenever someone new joins or a clip is needed weeks later.

## The idea

**Start it once and forget it.** takemap takes work off your plate and never adds any. It reads the project in the background, says when it is done, and asks at most three short questions along the way.

**Clear at every step.** A half-finished project should already make sense: what is there, what belongs together, what is missing. Never a data dump.

## What you get

- **Every recording explained.** Device, time and place, who speaks (by voice), what is said, how good it sounds and why. takemap finds the scripts, plans and roles in your project folder on its own, even when there is no proper plan.
- **Everything in its place.** Each track is matched to its episode, script, person and session, with a confidence and the reason. Microphones and cameras that ran together become one session. What fits nowhere is described in plain words instead of guessed.
- **One page per recording.** The Mac app shows the recording on top and the tracks recorded with it below, as its context. The space bar plays the recording alone, a click on the tracks plays all synced microphones together, each with its own mute, and a red frame shows which of the two you hear. Click a word and the audio jumps there. Passages that leave the script are red, and gaps in the script and dropouts are named. The app is dark by default, one click makes it light.
- **A rough cut in your DAW.** Logic, Reaper, Pro Tools, Cubase, Studio One, Bitwig and more: tracks named and in sync, stopped recorders pieced back together, notes as markers, plus an AAF to share. The edit starts where the listening used to.
- **The whole project on one map.** Episodes, scripts, recordings, people and places, and what is still loose: the memo no episode claims, the script without a take, the guest who was planned but never heard.
- **Status and deadlines.** Which episode is in the edit or mastered, read from your own show folder. When the next script, recording and final cut are due, worked out from the rhythm of the public podcast feed.
- **Answers by mail: Recall.** Reply to any mail with *"the voice memo of Person A in the car"* and get the hits back, even *"on drive B2, not connected right now."*

![A whole project in the Mac app: recording days on a timeline, below it every episode with date, length and status](docs/mac-project.png)

*A whole project: every episode with its status, red where someone should look.*

Every capability in detail: [docs/features.md](docs/features.md). The app: [macos/README.md](macos/README.md).

## How it works for you

<p>
<img src="docs/mac-start.jpg" width="49%" alt="Start page of the Mac app: where are your documents, where are your audio files">
<img src="docs/mac-progress.jpg" width="49%" alt="Project list of the Mac app: 88 of 214 recordings transcribed, about 5 hours left">
</p>

*Show it the folders, then watch the progress, or don't.*

1. **Hand over the project.** Choose the project folder in the Mac app, on the Mac, on a drive or in Google Drive, and the transcription starts by itself. takemap needs a Drive folder shared with it as **Viewer**, like inviting a colleague. Other teams can also just share theirs: they install nothing, and no team sees another team's material.
2. **Carry on.** From the first minute the project shows its recordings, sorted by file name for now, and says in one sentence where it stands. The project list shows how far each one is and roughly how long it still takes. A folder on the Mac or an external drive is read in place, without copying audio. Recordings from Drive are fetched in batches and deleted from the Mac once they are indexed, so it does not fill up. You can close the app and keep using the Mac. The work picks up again after sleep, a restart or an unplugged drive. Folders shared by other teams, Dropbox, OneDrive and connected drives are checked once a day.
3. **Hear back.** A notification tells you when a folder is transcribed. Recordings that arrive later are picked up by themselves. The daily check sends one short mail, only when there is something to say. A recording that could not be read stays open and is tried again, never dropped in silence.

Transcription, voice recognition and sound analysis run on the Mac with local models. Originals are only ever read.

When takemap is unsure, it asks what settles the most recordings, and one word is enough:

> Q12 "voice track, field recorder": probably Person A, host (70 %): usual Zoom recorder, outdoors as usual, low voice. Is that right? *settles 6 recordings*

Reply *"Q12 yes"* or *"Q12 that's Person C"*. It learns the voice, device and place, and rechecks the rest.

## Where it stands

takemap is in development and runs on its operator's Mac. Trials with real projects are under way. The recognition is checked on every change with made-up documents, and a [spoken test project](docs/features.md#benchmarks) with known mistakes tests the script match.

**Next**

- **On the team's own Mac:** the full analysis inside the app, for confidential material. The sign-in with your own Google account is built, for file names only so far.

**Later**

- Project communication, read only: Gmail, then Slack and Linear, to catch changes like "interview moved to Tuesday".
- Search by meaning ("wind at the dike"), and the script with its gaps under the timeline.
- Duplicates across drives and clouds, overlapping speech, drift correction in the AAF.
- Video: today takemap reads only the sound of a clip. Shots, faces and slates come once the sound side is solid.

Principles behind the matching: [architecture & roadmap](architecture_roadmap.md).

## Setup

macOS, Python 3.11 (`pip install -r requirements.txt`), ffmpeg, optional local models. Step by step: [docs/setup.md](docs/setup.md). All settings live in one place, `config.py`: environment first, then your local `avmapper.local.json`, which never enters the repo. Run once by hand with `python3 check_new_recordings.py`. To try it on real material, put one folder per project on an external drive and double-click `Set up test drive.command` ([test drive](docs/setup.md#test-drive-try-it-on-real-material-in-minutes)). The tests and the recognition benchmark run on every pull request; locally, `python3 -m pytest` and `python3 benchmarks/run.py`. Where code belongs: [AGENTS.md](AGENTS.md).
