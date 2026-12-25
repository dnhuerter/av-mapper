# avmapper

**The production memory for big audio projects.** Before anyone opens the DAW, avmapper reads your archive once and keeps it up to date: a mountain of raw material becomes a searchable, edit-ready production map, without moving or copying a single original.

**The principle:** avmapper takes work off your plate and never adds any. No data dumps, no long sorting jobs. When it needs you, it asks at most three short questions that a one-word reply answers, and it learns from every answer.

## The problem

A documentary easily collects 90+ hours of audio: studio sessions, field recorders, lavaliers, phone memos, messenger audio, remote calls, camera sound, spread over several clouds and a drawer of external drives. Before the edit can start, someone has to listen through all of it to work out what each file is, who speaks, which tracks belong together, whether a take is usable, where it fits in the script and which drive it lives on. That is days of slow, error-prone work, and it is repeated every time someone new joins or a clip is needed weeks later.

## What avmapper does

- **Understands every recording.** Device, source, time and place from metadata and file names; a transcript; who speaks, by voice; studio, room or outdoors by sound. It reads your project folder too and finds the scripts, plans, outlines and roles on its own, even when there is no proper plan.
- **Puts it where it belongs.** Every track is matched to its episode, script, plan entry, person and session, with a confidence stage and the reason. Multitrack takes from several devices become one session. What fits nowhere gets a plain-words description instead of a guess.
- **Grades the sound.** A traffic light per track with the one reason that matters, and advice like *"take Mic 1, Mic 2 is reverberant."*
- **Builds the rough cut in your DAW.** avmapper spots the DAW you work in (Logic, Reaper, Pro Tools, Cubase, Studio One, Bitwig and more) and opens the session with every track in sync and named, stopped recorders pieced back together, heads-ups as markers, plus an AAF to share. The edit starts where the listening used to.
- **Links the whole project in one map.** Episodes, script copies, recordings, people, places and the plan on one page, each connected to what it belongs to, and a short list of what is still loose: the memo no episode claims, the script with no take, the guest who was planned but never heard. That is how you know nothing fell through.
- **Tells you the story in one short mail.** Only when something new arrived: *"Person A recorded a new studio interview with Person B on Saturday."* What is missing, cut off or poor, and at most three questions.
- **Works in the background.** Point it at a project folder, on a drive or in Google Drive, once and forget it. It goes on after sleep, a restart or an unplugged drive, leaves the Mac free for your work, keeps no copies of your audio, and tells you when the whole folder is transcribed. Recordings that arrive later are picked up by themselves.
- **Never fails in silence.** A recording it could not read stays open, is tried again on the next run and gets one line in the next update mail. A night that was cut short continues where it stopped: finished downloads, transcripts and sound analyses are kept. If its own memory is damaged, avmapper stops and tells you why, once, instead of mistaking the whole archive for new.
- **Knows where each episode stands.** It finds your own show folder by itself and reads it only as context: which episode or chapter has a session, which is mastered, what is music or SFX, with or without episode codes. None of it is mistaken for new recordings.
- **Knows the deadlines before you do.** It reads when episodes actually came out from the show's public podcast feed, spots the rhythm (say, every two weeks on Fridays) and works back from the next releases: when the recording, the script and the final cut are due. The timeline shows them ahead as dashed marks, and a reply like *"when is the next cut due?"* gets one line back.
- **Shows a recording at a glance.** In the [Mac app](macos/README.md), one page per recording: sound values, device, location and related files on the left, the takes as waveforms and all parallel tracks in the middle, the transcript with its script match on the right, including every passage that leaves the script. Click a word and the audio jumps there. It says what the recording is for and what of the script is still missing, tells an edited studio voice from a raw one full of retakes, shows dropouts of every device on one time axis, plays all microphones of a recording together with a mute per track, and exports the synced tracks as an AAF.
- **Finds anything later: Recall.** Reply to any mail with *"the voice memo of Person A in the car"* and get the hits back, including *"on drive B2, not connected right now."* Or ask *"is S5E1 mastered?"*

Sound comes first: video files are read for their sound only. Every capability in detail: [docs/features.md](docs/features.md).

## Three days in the archive

These examples follow eight sample files across three recording days. The timeline groups tracks by recording day. Indoor recordings rise above the line and outdoor recordings fall below it.

![Three recording days with the new interview highlighted in red](docs/timeline.png)

The eight files add up to **200 minutes**. Count simultaneous tracks only once and there are **155 minutes** of material. Read the rings from the centre outwards to see recording types, devices and individual files.

![File minutes by type, including interview, studio, ambience, field recording, voice memo and WhatsApp](docs/distribution.png)

The update email shows what changed. Here, three new files belong to a single interview. Reply with a question to search the archive.

![Example update email for a 47-minute interview recorded on three files](docs/update-mail.png)

## Three questions, one-word answers

> Q12 "voice track, field recorder": probably Person A, host (70 %): usual Zoom recorder, outdoors as usual, low voice. Is that right? *settles 6 recordings*

avmapper asks only the questions that settle the most recordings. Reply *"Q12 yes"*, *"Q13 that's Person C"* or *"Q12 no"*, and it assigns, learns the voice, device and place, corrects its own production plan and rechecks the rest. Anything that is not an answer is a Recall search.

## Getting started: invite avmapper to your folder

Teams install nothing. They share their project's top folder in Google Drive with the avmapper account (`avmapper@example.com` here) as **Viewer**, like inviting a new colleague. Every shared folder becomes its own project with its own index, voice memory and mail receivers. avmapper only reads, mail is the whole interface, and no team ever sees another team's material. Stop sharing, and avmapper stops.

Also reads Dropbox, OneDrive and external drives, and remembers what is on a drive while it sits in a drawer.

## Checking a script ending

Keep one series per project and use a season and episode code such as `S02E04` in script and recording names. A linked script can also supply the code. Put versions in the project folder. Mark the intended version with `recording ready` or `aufnahmebereit` in its path. Equally ranked conflicting versions stay unresolved.

On a scan, avmapper compares transcripts across takes with the narrative paragraphs. It flags a possible missing ending after at least 50 matched word positions if at least 100 words remain with two substantial paragraphs. A later pickup can clear that flag. This checks the ending only. It also checks for a longer draft continuing the same text and for an outro or sign-off seen in at least 75% of three or more earlier scripts that season.

Local English and German rules check a small set of explicit promises and answer cues. Implicit endings, paraphrases and editorial intent still need human review. The checks run on existing text without a language model. Results go to `.cache/script_review.json` and the recording report. New recording emails for the operator include brief hints. Shared-folder emails omit them.

## Test drive

Put one folder per project ([layout](docs/setup.md#test-drive-try-it-on-real-material-in-minutes)) on an external drive (e.g. a talk podcast, a solo knowledge podcast, a documentary), each with its recordings as they came off the devices and its documents. Plug it in and double-click `Set up test drive.command`. It checks and repairs the setup, runs every project and opens a green/yellow/red report for assignment, voices, plan, multitrack, rough cut per DAW, AAF, Recall, questions, mail and timeline. The drive is only read; test mails go only to you.

Your steps, once: allow drive access when macOS asks, the mail app password ([setup](docs/setup.md), step 6), the Google sign-in for shared projects (step 7) and the Recall job ([setup](docs/setup.md#answering-recall-replies)).

## Roadmap

- **avmapper on the team's own Mac:** the Mac app exists and reads the archive on the operator's Mac. The team can sign in with its own Google account, so a private Drive folder is listed without sharing it with anyone. For now that covers names only. Next are trials with real projects, then the full analysis inside the app, everything local, for confidential material.
- **Project communication:** read Gmail, then Slack and Linear (read-only, filtered) to catch changes like "interview moved to Tuesday".
- **Smarter search and timeline:** semantic search ("wind at the dike"), the script with its gaps under the timeline.
- **Deeper analysis:** iXML, duplicate detection across drives and clouds, overlapping speech, markers in AAF and Pro Tools.
- **Video picture** (shots, faces, slates), once the sound side is solid.

Principles behind the matching: [architecture & roadmap](architecture_roadmap.md). Proof: 64 benchmark cases on synthetic audio and made-up documents, plus a spoken test project with known mistakes, [docs/features.md](docs/features.md#benchmarks).

## Setup

macOS, Python 3.11 (`pip install -r requirements.txt`), ffmpeg, optional local models. Step by step: [docs/setup.md](docs/setup.md). All settings live in one place, `config.py`: environment first, then your local `avmapper.local.json`, which never enters the repo. Run once by hand with `python3 check_new_recordings.py`. The tests and the recognition benchmark run on every pull request; locally, `python3 -m pytest` and `python3 benchmarks/run.py`. Where code belongs: [AGENTS.md](AGENTS.md).
