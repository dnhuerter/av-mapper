# avmapper

**avmapper is the archive brain for audio post.** Before anyone opens the DAW, it turns a mountain of raw material into a production map: it works out what every recording is, who speaks, where it was made and which episode, script and plan entry it belongs to, groups multitrack sessions, grades every track, and flags what is missing, cut off or poor. Every morning with new material it tells you the story in one mail (*"The archive holds 7 sessions. Person A recorded a new studio interview with Person B on Saturday."*), and when you need a clip weeks later you just ask, in plain words, by replying to that mail. Across Google Drive, Dropbox, OneDrive and external drives, without ever moving or copying an original. Getting started takes one step: **invite avmapper to your folder.**

**The principle:** avmapper takes work off your plate and never adds any. It supports and brings clarity: no data dumps, never a long assignment job for you. When it needs you, it asks at most three short questions that a one-word reply answers, and learns from every answer.

## The problem

Big audio productions drown in raw material. A documentary easily collects 90+ hours from studio sessions, field recorders, lavaliers, voice memos, messenger audio and archive sources, spread over several clouds and a stack of external drives. Before anyone can edit, someone has to listen through it all to work out what each file is, which tracks belong together, whether a take is complete and usable, where it fits in the script, and on which drive it lives. That work is slow, repetitive and easy to get wrong.

## The solution

avmapper does that groundwork automatically, in the background or overnight. It is an indexer that understands every recording on several levels at once:

- **What it is:** studio, field recorder, voice memo, messenger or camera audio, which device group (Zoom, Tascam, field recorders, Røde, lavaliers, smartphones with or without an interface, cameras), mono, stereo or multitrack.
- **When and where:** recording time from BWF, embedded metadata or the file name, and an estimate of the room (studio, hall, outdoors) and how reverberant it is.
- **What is in it:** transcript first, then speech vs. ambience/Foley, and which sounds are audible (waves, birds, traffic).
- **How good it is:** a traffic light per track (🟢 🟡 🔴) with the one reason that matters, measured over the speech passages only (SNR, noise floor, reverb, level spread, DNSMOS, bleed from other mics). With two mics on the same voice it says which one to take: *"Take Mic 1, Mic 2 is reverberant."* Advice, not measurements.
- **Who and where it belongs:** the people (voice fingerprints, voice register, production plan), the script and episode, the plan entry, the other tracks of the same session, each with a confidence stage A–D. What fits nowhere gets a plain-words description instead of a guess.

From that it builds a production map, groups the archive by episode, session, person, place, source or device, makes it searchable in everyday language, notifies you when pieces of the puzzle are missing or turn up, and sets up the rough cut in your own DAW, every track in sync, so the edit starts where the listening used to. It works as an editing assistant for audio engineers and producers. Sound comes first: video files are read for their sound only, the picture is left alone.

### Getting started: invite avmapper to your folder

Teams do not install anything. They share their project's top folder in Google Drive with the avmapper account (`avmapper@example.com` here; the real address stays out of the repo) as **Viewer**, the way they would invite a new colleague. avmapper can read, never change.

- **Every shared folder becomes a project of its own,** with its own index, timeline, voice memory and update-mail receivers. It finds new shares on its own ("Shared with me") and sends a short welcome mail to the person who shared the folder.
- **Everything in the folder counts:** recordings, scripts, plans and outlines in any subfolder, so a team keeps its own structure.
- **Mail is the interface.** The person who shared gets the update mails (more receivers can be added per project) and asks Recall by replying. Recall answers a reply only from that project's index, and only to that project's receivers, with Drive links instead of file paths. No team ever sees another team's material.
- **Stop sharing, and avmapper stops reading and mailing** that project.

During the alpha avmapper runs on the operator's Mac with one Google account for all teams, so the operator could in principle reach the material. For confidential interviews the goal is avmapper running entirely on the team's own Mac (see the roadmap).

### A typical Monday

You are responsible for the project and were not at the weekend recording. At 6 a.m. avmapper scans for new material, and when you start work there is one short update waiting. If nothing new arrived, there is no mail.

> **The archive holds 7 sessions. Person A recorded a new studio interview with Person B on Saturday.**
>
> Update on the recording from Saturday, 2026-11-07: new files have landed.
>
> The ZOOM F6 files belong to an interview: 2 voice tracks are there (Tr1, Tr2), and the ambience runs alongside and is complete (TrLR). Sound: Tr1 🟡 is noisy, Tr2 🟢. Sounds like a small room or studio, fairly dry. Complete.
>
> Heads-up: Tr1: noise floor -48.2 dBFS (target ≤ -50): check gain staging, denoise with DeepFilterNet if needed.
>
> I created the folder for you: …
>
> Recall: looking for a recording or have a question? Just reply to this email.

With a production plan in the project folder it names the scheduled people ("Host A's track (Tr1) & Guest B's track (Tr2) are there") and says things like *"the interview was planned with 2 tracks, only 1 arrived"*.

### Three questions, one-word answers

Some things avmapper cannot know for sure: whose voice is on a phone memo, or which of two planned interviews a file named "Interview Person A" belongs to. It never makes you sort them out in a list. Each update mail carries a short **check list** right under the picture: one thin bar that shows at a glance what is new, what is unsure and what is missing, then at most three questions, each with a number:

> Q12 “voice track, field recorder”: probably Person A, host (70 %): usual Zoom recorder, outdoors as usual, low voice. Is that right? *settles 6 recordings*

avmapper picks the three whose answers settle the most recordings: a voice that is also on five other open tracks beats a one-off, and a question that another answer settles anyway is not asked at all. Everything else waits quietly in the index. You reply in plain words: *"Q12 yes"*, *"Q13 that's Person C"*, *"Q14 2"* or *"Q14 the one on Tuesday"*, several in one reply, or just *"yes"* when the mail had one question. avmapper assigns the recording, teaches its project memory (voice, device, indoors or out) and right away checks the other open questions against what it just learned: *"Q15 sounds like Person A too, assigned."* A *"no"* is learned too: *"Q12 no"* or *"Q12 no, Person B"* rules that person out for that voice for good, so the same wrong guess never comes back on another recording. Every answer also corrects avmapper's own production plan right away: a plan entry you pick counts as recorded, a named voice fills the gap in its script. If an answer is unclear, it asks back instead of guessing. Anything that is not an answer is a Recall search.

### Ask the archive: Recall

Three weeks later the editor needs one clip: *"where is the voice memo of Person A in the car?"* Nobody remembers the file name, the phone it came from or the folder it landed in. With Recall you ask the way you would ask a colleague, and get the answer with the path to the untouched original.

- **Reply to any update mail.** Every update ends with *"Recall: looking for a recording or have a question? Just reply to this email."* Write your question in the reply; a few minutes later the hits arrive in the same thread, each with its display name, recording time, path and Drive link.
- **Type it into the timeline page.** The search box on the archive page understands the same everyday words and fades everything that does not match.
- **Double-click `Search recordings.command`** in the avmapper folder, type the question, read the hits.

Recall combines what avmapper already knows about each track: the person (voice library and production plan), the place (room estimate, outdoors, car and road sounds), the source (voice memo, messenger, field recorder, studio, camera), the script and every word of the transcript. Filler words like "where", "the", "wo", "ich" are ignored, English and German both work, and tracks that match person, place and source rank above a passing mention in a transcript. It runs on your machine; the question and the archive never leave it except as the reply mail to you.

Recall also knows where material lives when nobody on the team does anymore: *"the harbour atmo for episode 4 is on the external drive "B2", not connected right now."* The editor no longer plugs in drive after drive to look.

To answer replies, adjust `com.avmapper.recall.plist.example` (paths, the same mail app password), copy it to `~/Library/LaunchAgents/` and load it with `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.avmapper.recall.plist`. It checks the inbox every 5 minutes over IMAP and answers only replies from your own receiver address.

## The archive at a glance

![The archive timeline with sample data](docs/timeline.png)

Every recording session is a strand that branches off the time axis on the day it was recorded: above the line indoors, below it outdoors. Each track is a fibre in that strand, so a four-track interview with ambience reads differently from a solo studio take or a voice memo. A small illustration names the situation (studio, interview, field, atmo, memo), the figures count the voices and the waves count the ambience tracks. A recording nobody could assign to a script or plan person yet shows as a dashed rust strand; a click shows a short description of what it sounds like. Below the timeline the list is grouped for you, by episode first (unassigned recordings in their own group at the end), and one switch regroups it by session, person, place, source or device. The grouping lives only in the index; the files stay where they are. One search box goes through every display name, script and transcript, and a click opens the untouched original. The page runs locally in the browser and is rebuilt after every run.

<img src="docs/update-mail.png" alt="An update mail with sample data" width="420" align="right">

When new material lands, the morning mail looks like the page. It opens with the story in one or two sentences (how big the archive is, who recorded what with whom and when), then a picture of the last recording days with the new session highlighted (a click on it opens the big timeline in the browser), a short personal update per session with heads-ups, the project status and the size of the archive, and the Recall line to reply to. Both images use sample data and placeholder names.

<br clear="right">

## What it does today

- Scans your recordings source once a day at 06:00 local time (launchd, configurable) and only mails you when something new arrived. Sources: a Google Drive folder plus any local folders you list, which covers Dropbox, OneDrive and external drives (see below).
- **Transcribes every new recording first** (Whisper). Without a transcript, Brouhaha's voice activity detection stands in.
- **Reads metadata** with ffprobe: source type, device (e.g. a Zoom recorder from BWF `bext`), duration, codec, channels, recording time (BWF, MP4 `creation_time` or the file name, never the file system date).
- **Reads video files for their sound** (`.mp4`, `.mov`, `.mxf`, `.mts` and the like): ffmpeg pulls only the audio stream for analysis, the clip counts as camera sound (reference and backup, never the lead track of a session), and the original is never copied or downloaded. Clips are read from local sources and the Drive mirror only, because pulling gigabytes of video through the Drive API would be a copy.
- **Reads your project folder** (a Drive folder and/or a local folder, including every subfolder): Google Docs, Sheets, PDFs, Word, text and Markdown files. It decides on its own what is a production plan, a script or an outline, and pulls dates, times, places, hosts and guests, planned tracks and devices out of the plan. Plans do not have to be tables: call notes or to-do docs with lines like "Interview with Guest B on 14.01.2027 at 15:30" count too, while release and publishing dates are left out. Nothing extracted leaves your machine; the index is cached locally in `.cache/`.
- **Writes its own production plan when there is none**: most real productions have no recording schedule, just to-do lists, topic lists, release plans, mails and scripts. avmapper reads all of them and keeps a production memory of its own: the project name, who is host, producer, guest or protagonist ("Produktion: Person P", "Guests: Person K, Person L" in any document), the places, and from the scripts who speaks which part and which sections there are. The recordings so far flow in too. Every fact carries its source and a confidence. From that it keeps a timeline of planned and recorded sessions and knows per script what is still missing: *"Episode 5: Person K's part is not recorded yet"*, *"Section 2 is not spoken yet"*, *"Episode 6 is ready to record, no take yet"*. It also matches "Interview Person L" to the host and that guest without any plan. If a detailed plan exists, the plan is right; avmapper only flags a contradiction once ("the plan has Person B as guest, the mail says host"). The update mail gets at most three of these points, each only once: avmapper takes work off your plate and never turns into a to-do list of its own. Cached locally in `.cache/project_index.json`.
- **Understands folders the way the team actually built them:** real productions rarely sort by kind. An editor often gives every person their own folder ("Scripts Person A", "Scripts Person B", "Scripts Person C") and copies the same script for each of them under a new name, every copy with its own feedback. avmapper does not call that chaos, it reads it as a second axis. It splits each folder name into a kind (scripts, recordings, masters, feedback) and an owner, learned from the tree itself with no rules per project: when sibling folders repeat the same kind word with different names, those names are people; a name the project already knows counts on its own. The owner is matched with the roles from the production memory (author, host, editor). Copies of one script are recognised by their text, whatever they are called, and kept as one script family with one version per person; a take of any copy counts for the script, and its open points are reported once, not three times. Comments from every copy land in the episode's feedback markers, each marked with whose copy it came from (*"(Person A, in Person B's copy)"*). The index shows this logical view; nothing is renamed or moved, and nobody is asked to tidy up.
- **Checks every session against the plan**: with several appointments on one day it picks the one closest in time, names the tracks after the scheduled people ("Guest B's track") and gives a heads-up when something is missing ("the interview was planned with 2 tracks, only 1 arrived").
- **Knows people by their voice**: every recording gets voice fingerprints (WeSpeaker, a 26 MB model that runs offline on the CPU), grouped into who speaks when. avmapper learns each regular voice once, from a solo host take or an interview where everyone else is already known, and from then on names tracks by voice instead of guessing from track order. A file with several voices shows who talks how much ("Voices: Host A 62%, voice 2 38%"). Fingerprints stay on your machine in `.cache/voices.json`, never in reports or the repo.
- **Builds a project memory as it goes**: every certain assignment (a voice it recognises, the only person left on a track) teaches avmapper a little more about that person: role (host, guest), voice register, the device they usually record with, whether they are mostly out in the field or indoors, and for guests the place the plan puts them or where a script says they live ("Kim, 34, aus Leipzig", "Lio lebt in Halle"). Over a production this turns into the knowledge an assistant editor carries around: the host records on a Zoom and does the reportage trips, the protagonist lives in Town Z. avmapper cross-references it for tracks nobody could name yet: *"probably Host A (70 %): usual Zoom recorder, outside as usual, low voice. Is that right?"* or a guest because their town is mentioned in the transcript. Those are questions in the check list with a confidence, never silent assignments; a one-word reply confirms or corrects them and the memory learns from it, and a contradicting voice register rules a person out. The memory lives next to the voice fingerprints in `.cache/voices.json`, local and gitignored.
- **Understands the show's setup from context:** it reads the scripts the way an editor would. Unlabelled prose is narration by the host, labelled lines ("Author B: ...") are other voices, and the host's name comes from the self-introduction, the credits or the folder ("scripts for ..."). A crime show narrated by one host with a short off-voice in the call-to-action comes out as a *solo* show with one expected speaker; a script where two voices share the lines is a *dialogue*. Without a plan entry, a new take of a solo show is named after the host ("Host, voice track, studio") and checked against its script, with no guests expected. The expected number of speakers is stored with every recording for speaker diarization. Real names stay in the local cache.
- **Notices recordings that never arrived:** when a planned appointment from the last week has passed and no recording from that time (or upload from that day) exists, you get one heads-up mail: *"no recording has arrived for the planned interview on Thursday, 2027-01-14 at 15:30. Was it moved, or is the upload still pending?"* Each appointment is reported once, even on days without new files.
- **Recognizes messenger, phone and remote audio**: WhatsApp, Telegram, Signal, iMessage, iPhone and Android voice memos, and call recordings from Riverside, Zencastr, SquadCast, Cleanfeed, Zoom and Teams (file name patterns, extensions, encoder tags). Messenger apps strip almost all metadata, so usually only the date in the name and the codec are left; those files are matched by name, content and plan. Phone and messenger audio is judged by milder standards, with a heads-up when it runs too long for broadcast. Remote recordings get a heads-up to check the guest's mic, and avmapper looks for a local recording of the same length as a double-ender and lines it up: where to place it under the remote take and how far the two clocks drift per hour, so the edit starts in sync.
- **Checks multitrack interviews for bleed, per speaker**: compares the parallel tracks every half second, shows who is in front how often, and warns when one voice is too loud on another mic (less than 15 dB apart). The voice fingerprints add who exactly bleeds into which track, and flag a second voice that belongs to no other track (two people on one mic).
- **Reads your naming convention** `<show> S<season> E<episode> <title> <status>` (status e.g. "Aufnahme <speaker>", "Master", "Version 1"). The episode code is the strongest name signal and beats loose word overlap. Real show codes never go in the repo; any short prefix counts.
- **Assigns every recording with a confidence stage and its reasons**, from independent signals: the name (file name and folder count as one, because the same person picks both), the content (the transcript follows the script) and the production plan (date and people match).
  - **A, certain:** plan and content agree. Assigned automatically.
  - **B, likely:** two signals agree. Assigned automatically, marked in the report.
  - **C, hint:** one signal, usually the file name. Still creates the episode folder; wrong matches show up in the mail.
  - **D, unclear:** a tie between scripts or no signal at all. No script is assigned.
- **Reads file names against the plan and the scripts, like an editor would:** "Interview Kim", "Aufnahme 2.2.26" or just "Aufnahme 2.2." is enough (without a year, the plan's appointment on that day decides, and the recording's time stamp picks between years). A date in the name points to that day's appointment in the production plan, a person to the appointment with that person, and without a plan entry a script whose voices include that person tells who talks ("Interview Kim" is a conversation between the host and Kim). This also kicks in when the embedded date is only an export date. When the name fits several appointments, or names a day the plan does not know, avmapper does not guess: the update mail asks *"the file name fits several planned recordings (…): which one is it?"*. A plan entry found through the name still counts as the name signal, not as a second one.
- **Uses voice and sound as clues, too:** every voice gets its median speaking pitch. When the plan says "Frau Kim" or "Herr Lio" (or Moderatorin, Mr, Ms), a lower or higher voice settles which of two interviews that day it was and which track is whose. This is a weak hint, used only where it is unambiguous and never shown as a label. Recordings without a voice or a usable name are placed by how they sound: birds and wind mean outdoors in nature, so an atmo goes to the plan entry "garden" or "park" when it is the only one; traffic means the street or the station. Several fits get the same question in the mail.
- **Explains what nobody assigned yet, in plain words:** for a recording without script or plan entry the mail says what happens in it, e.g. *"Here 3 people talk (by pitch one woman and 2 men), first indoors in a small room, then outside in the street."* The place is classified every 30 seconds (PANNs), so a walk from the flat onto the street shows up as such.
- **Keeps retakes with their episode:** a name with an addition such as Nachaufnahme, Neuaufnahme, Retake, Pickup, Feedback, Fix or Part 2 never starts a new episode folder. The take joins the existing folder of the same episode (same script name or episode code), is marked "retake" or "part" in its display name, and leaves the first take's feedback markers alone.
- **Knows the device groups** from embedded device names first (BWF originator, encoder) and factory file names second: Zoom (`ZOOM0002_Tr1`, `Scene001-001_Tr1`, PodTrak `MIC1.WAV`), Tascam (`DR0000_0001`), Sound Devices (`MIXPRE-001`), cameras (`C0001`, `MVI_0001`) and phones, taken from the makers' manuals ([docs/devices.md](docs/devices.md)). They still need one real file per device; adjust any group in `devices.local.json` without touching the code. Camera audio is kept as reference and backup for syncing, not as a main track.
- **Uses the device type as a clue for the plan:** a field recorder means an appointment on location, a studio take the studio, a phone memo a memo or phone appointment, a remote recording a call. When the name fits several appointments, that settles which one.
- **Measures script fidelity** for host and narration takes: how closely the transcript follows the script. Interviews get no script check, because they are not read from a script.
- **Groups sessions and multitracks**: same device, same day, same length and same start time or file name stem. Two mono speech tracks become a multitrack interview; a parallel stereo track without speech is flagged as ambience.
- **One take, one folder, across devices:** a second recorder, the camera's reference sound or the guest's local double-ender that ran at the same time joins the same session (aligned double-ender, or both clocks overlapping for at least half of the shorter track; messenger notes never join). All tracks of the session land in one session folder and one rough cut in your DAW, as links named by display name, never as copies. avmapper lines them up under the longest track by sound (`analyse_audio.py --align`, offset and clock drift per hour), falls back to the devices' clocks and says so, and the bleed check uses those offsets. The mail tells you where each track goes ("camera +600.00 s, by the clocks only").
- **Detects ambience and Foley** (no speech) and tags sounds with PANNs (AudioSet classes).
- **Estimates room and reverb**: place from PANNs environment classes, reverb from Brouhaha's C50. A weighted hint, not a fact.
- **Scores quality per track from 1 to 5, shown as a traffic light** over speech passages only: Brouhaha SNR, noise floor measured in the pauses (ffmpeg), level spread, reverb, DNSMOS. Studio recordings get stricter limits (noise floor ≤ -60 dBFS, otherwise -50; C50 ≥ 15 dB). All limits are configurable.
- **Flags takes that seem to end mid-sentence.**
- **Gives a concrete heads-up** when something stands out: noise floor, room, outside noise, level swings, cut-off takes, ambience shorter than the interview.
- **Index, not copies:** originals are never renamed, moved or copied. Every track gets a readable display name such as "Person A, voice track, studio, mic 1" (who from the production plan, what, which source, which mic). `1 Recordings` and, with Logic, the project's `Media/Audio Files` get a link with that name that points to the untouched original; the mail only shows display names. A local archive index (`.cache/archive_index.json`) maps every display name to the original file, its Drive link, recording time and session. With `AVMAPPER_RECORDINGS_DIR` pointing to a local mirror of the recordings folder (e.g. Google Drive for desktop), avmapper reads the originals there and downloads nothing; without it, the links point to the downloaded file in `downloads/`.
- **Every source, one memory:** besides the Drive folder, `AVMAPPER_SOURCES` lists more folders, separated by `;`: the Dropbox and OneDrive sync folders on the Mac (`~/Library/CloudStorage/...`), folders on external drives, or simply `/Volumes` for every external drive that is plugged in. avmapper only reads there; no API keys, no copies. External drives are recognised by their volume UUID, so a renamed drive is the same drive and nothing is analysed twice. A local drive memory (`.cache/drives.json`) knows which drive holds which recordings: the archive index, the timeline and Recall keep showing those recordings while the drive sits in a drawer, Recall says "on the external drive "B2", not connected right now", and when a drive that holds archive material has been away for more than a day, you get one heads-up mail. Files that changed in the last two minutes (still syncing or copying) are picked up on the next run.
- **Archive timeline with full-text search:** `.cache/timeline.html` is a local page that shows the whole archive at a glance, like a family tree on graph paper: every session is a strand that branches off the time axis on its recording day (above the axis indoors, below outdoors), every track is a fibre in that strand, coloured by kind (interview, studio, field, ambience, memo; ambience fibres always green) and faded when the quality is poor. Each strand carries a small flat illustration of the recording situation, one figure per voice, one wave per ambience track, and its kind, track count and length, so a multitrack interview, a solo studio take and a field atmo are told apart at a glance. Unassigned recordings are dashed rust strands with their plain-words description. The list below is grouped by episode and switches to session, person, place, source or device. One search box (Recall) understands everyday questions across display names, people, places, sources, scripts and every transcript ("Person A in the car", "the harbour at night") and shows the hits with the spoken passage; one click opens the untouched original, or its Drive link. The page is rebuilt after every run (`python3 timeline.py` rebuilds it by hand), works offline, and never leaves the machine.
- **An update mail in the same look that tells the story first:** *"The archive holds 7 sessions. Person A recorded a new studio interview with Person B on Saturday."* (names from the plan or the voice library, kind and weekday from the recording, in English or German). Then an HTML mail with the same warm paper, serif headline and calm text (plain text stays as a fallback), and inside it a picture of the last recording days in grey, the new session in red with its illustration and a tag such as "new · interview, 2 voices, 48 min", so you see at a glance where the new material sits. Below the text, the archive and project status: sessions, hours, tracks, how many scripts the project has and the next planned recording, plus a link to the local timeline; a click on the picture opens it too. Every mail ends with the Recall line, and a reply is answered with the hits. The picture is drawn with matplotlib from `.venv-analysis`; without it the mail goes out as text only.
- **A tidy project folder:** `1 Recordings` holds every session's tracks as links named by display name (the originals never move), `2 Edit` the session folder with the rough cut, the script and `avmapper_report.json` with everything it detected.
- **A rough cut in your own DAW, ready before you sit down:** avmapper sees which DAW you work in from the Mac itself (the newest Logic, Reaper, Pro Tools, Ableton, Cubase, Studio One, Bitwig or Audacity project, else the installed app) and builds the session there, every track already in sync on the timeline. Reaper gets a native `.rpp` that opens ready, with clock drift corrected; Bitwig, Studio One and Cubase get a DAWproject; Pro Tools gets a real session built through its scripting interface while it runs; Logic keeps its template and gets an FCPXML that places every region in one import. **Stopped recorders are put back together:** when one mic was stopped while the other ran on, its parts sit at their real place under the running track with the gap visible; when the whole recorder was stopped and restarted, the clock (a break of at most 15 minutes) and the transcript (the first part ends mid-sentence, or the break was a minute or two) tell that it is one take, and the parts go back to back in recording order, each mic on its own track. **The timeline already tells you what you will hear:** coloured regions where the place changes (the interview starts in the flat, then they walk out into the street), the speakers named where they talk, and every heads-up as a marker at the spot where it happens: the 10 seconds with the most noise or reverb, the first siren or wind gust, the sentence a take breaks off in. Every session also gets an AAF with the audio embedded to send to collaborators in Pro Tools, Nuendo, Resolve or Premiere. Which way works for which DAW: [docs/daws.md](docs/daws.md).
- Places comments from the script Google Doc on the timeline via the transcript (`Feedback_Marker.txt`), from every person's copy of that script.
- Sends one short, personal update per session (not per file), in English or German (`AVMAPPER_MAIL_LANG=en|de`).

- **Projects shared by other teams** (`shares.py`): every folder shared with the avmapper Google account becomes its own project, read only (`drive.readonly`), with its own index, voice memory, state and downloads under `.cache/projects/<folder>/`, a welcome mail on the first share, update mails tagged with the project name (`[avmapper · Talk Show]`) to that project's receivers, and Recall answers routed by sender and project tag. A project without a receiver is never run, so nothing falls back to the local receiver.

## Benchmarks

Claims need proof. `benchmarks/run.py` generates labeled test audio with no real content (synthetic speech, noise, reverb, a multitrack session) and uses made-up project documents in `benchmarks/fixtures`, runs avmapper on them and checks the results. It writes [`benchmarks/RESULTS.md`](benchmarks/RESULTS.md).

| Area | Cases | Result (2026-12-17) |
|---|---|---|
| Script matching by file name | 6 | 6 pass |
| Source type and date from file names | 5 | 5 pass |
| Speech vs. ambience (audio) | 2 | 2 pass |
| Quality score, clean vs. noisy | 2 | 2 pass |
| Reverb, church-like vs. dry | 2 | 2 pass |
| Multitrack interview grouping | 1 | 1 pass |
| Project documents: plan, script, outline detection and plan parsing | 5 | 5 pass |
| Plan check: missing tracks, unplanned day | 2 | 2 pass |
| Messenger and remote apps from file names | 9 | 9 pass |
| Multitrack bleed | 1 | 1 pass |
| Naming convention and retake additions | 4 | 4 pass |
| Device groups, incl. factory names from the manuals | 12 | 12 pass |
| Confidence stages A–D | 4 | 4 pass |
| Plan and script from the file name, ambiguity asked in the mail | 4 | 4 pass |
| Voice register and place from sounds | 2 | 2 pass |
| Device type and plan | 3 | 3 pass |
| **Total** | **64** | **57 pass here; the 7 audio cases need `.venv-analysis` and last passed on 2026-12-12** |

The first run found two real bugs (voice memo counters matched episode numbers, and a synthetic echo was not flagged as reverb), which are fixed. PANNs sound tags are not covered yet because the model download was blocked in the test environment. Synthetic audio is a start; the next step is a small labeled set of real recordings, kept outside the repo.

Run it: `python3 benchmarks/run.py` (needs ffmpeg, a speech synthesizer such as macOS `say` or `espeak-ng`, and `.venv-analysis`).

## Roadmap

Sound first. Video files are already read for their sound; the picture comes later.

- **Production plans, next steps:** written dates like "5 March", a free-text role correction by mail ("Person K is the producer"), and the timeline page showing planned sessions next to recorded ones.
- **Project communication (stage 2):** pick up changes to the plan from the conversations around it, read-only and only from the labels, channels or projects you allow. Everything stays local and never lands in the repo.
  1. Gmail first: Google is already connected, so it only needs read access filtered by label or sender.
  2. Slack and Linear next: each needs its own app with a token, set up once.
  3. Extract agreements such as "interview moved to Tuesday" with a language model, with a benchmark for the error rate.
- **Index, not copies, everywhere:** the project folder, the rough cut, the mail, the timeline and the search already use display names and links to the originals (see above). The index also remembers originals on drives that are not connected (see above).
- **Every source, next steps:** follow a drive that is mounted under a new name (find its recordings again by UUID and relative path), a drive inventory page ("what is on B2, how full is it, when was it last seen"), and spotting the same take on two drives or in two clouds as one recording.
- **Timeline, next steps:** the script as a band below the timeline with its gaps (the production memory already knows which sections are missing), filters per kind, and semantic search ("wind at the dike") on top of Recall's word search, so a question finds a clip even when it uses other words than the transcript.
- **Rough-cut sessions, next steps:** a native Ableton set, markers in the AAF and the Pro Tools session, and the script's feedback as markers ([docs/daws.md](docs/daws.md)).
- **Speakers, next steps:** overlapping speech, sub-frame drift precision, and dropping the aligned double-ender straight into the rough-cut session.
- **Deeper analysis:** iXML (scene, take, track names), semantic completeness check, duplicate detection (original vs. messenger copy), CLAP for free-text sound search.
- **avmapper on the team's own Mac (end goal for confidential material):** a Mac app the team installs and signs into once with its own Google account, read only. Analysis, index, timeline and Recall all run on their machine and the mails go from their account to themselves; the operator never receives anything unless the team sends it. It shares the code with today's shared-folder mode.
- **Video picture** (shots, faces, slates), once the sound side is solid.

The principles behind the matching: [architecture & roadmap](architecture_roadmap.md).

## Test drive: try it on real material in minutes

Everything that needs real data is tested in one go on an external drive. Set the drive up once, double-click, read the report.

**How to set up the drive.** One folder per project at the top level of the drive; avmapper treats each one as its own project with its own index, voices and mail. Inside, any structure works, the way a team really keeps it:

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

**Run it.** Plug in the drive and double-click `Set up test drive.command` in the avmapper folder. It updates avmapper, checks the setup (ffmpeg, transcription, analysis models, which it downloads now if missing, AAF, mail, the daily job, which it repairs if it points to an old folder), finds the drive (it asks once if several are plugged in and remembers the answer), runs every project fresh and on its own, and opens `Desktop/avmapper test run/Report.txt`: green, yellow or red for assignment, voices, plan, multitrack, rough cut per DAW, AAF, Recall (including "on drive Y, not connected right now"), check list, mail and timeline. The rough cuts land in `Desktop/avmapper test run/<project>/`. Your Drive projects, your daily index and other teams are not touched; test mails go only to you (`AVMAPPER_TEST_RECEIVER`, else your own receiver address). The drive is only read.

**What only you can do (once):**

- allow access when macOS asks whether Terminal or Python may read the removable drive
- the mail app password for the avmapper sender (README Setup step 6, it lives in the launchd plist)
- the Google sign-in for shared projects: `python3 shares.py --login` (Setup step 7)
- the Recall job that answers replies (see Recall above)

A big documentary drive can take a night: the window shows the progress, and the report opens when it is done.

## Setup (macOS)

1. Python 3.11 with `google-api-python-client`, `google-auth` and `pyaaf2` (for the AAF to share), optionally `py-ptsl` for Pro Tools sessions. For transcription, a venv `.venv-whisper` with `mlx-whisper`.
2. ffmpeg for metadata, levels and quality: `brew install ffmpeg`. Without it everything still runs, just without those fields.
3. Analysis models (optional, each one works on its own): create `.venv-analysis` with Python 3.11 and install
   `pip install "torch<2.6" "torchaudio<2.6" "numpy<2" panns_inference onnxruntime soundfile librosa git+https://github.com/marianne-m/brouhaha-vad.git`.
   The first run downloads the models (PANNs about 330 MB, Brouhaha 47 MB, DNSMOS 1 MB, WeSpeaker 26 MB) to `~/panns_data` and `~/.cache/avmapper`.
4. Put the service account key (JSON) in `Credentials/` and share the Drive folders with the service account.
5. Copy `avmapper.config.example.json` to `avmapper.local.json` and fill it in (Drive folder IDs for recordings, scripts and the project folder, or a local project folder, optionally the local mirror of the recordings folder (`AVMAPPER_RECORDINGS_DIR`) so nothing gets downloaded, more sources such as Dropbox, OneDrive or `/Volumes` (`AVMAPPER_SOURCES`), editing folder (`AVMAPPER_SCHNITT_DIR`, it gets `1 Recordings` and `2 Edit`), optionally the DAW (`AVMAPPER_DAW`, otherwise detected) and `AVMAPPER_SHARE_AAF=0` to skip the AAF, mail addresses, mail language). This file stays local.
6. Adjust `com.avmapper.checkrecordings.plist.example` (paths, SMTP app password; it runs daily at 06:00, change `StartCalendarInterval` for another time), copy it to `~/Library/LaunchAgents/` and load it:
   `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.avmapper.checkrecordings.plist`

   macOS asks once whether Python may read the Dropbox/OneDrive folders and removable volumes; allow it, or the scheduled run sees nothing there (System Settings → Privacy & Security → Files and Folders).

7. Projects from other teams (optional): create an OAuth client of type "Desktop app" in Google Cloud, save it as `Credentials/oauth_client.json`, and sign in once as the avmapper account with `python3 shares.py --login` (read-only scope; the token stays in `Credentials/`). From then on every run also handles the shared folders. Receivers per project live in `.cache/projects.json` (`"recipients": [...]`); edit them there.

Run once by hand: `python3 check_new_recordings.py`. Tests: `python3 -m unittest discover tests`.

Device name patterns: copy a group from `DEVICE_GROUPS` in `detection.py` into `devices.local.json` (gitignored) and change it, e.g. `{"rode": {"name": "^rec\\d+"}}`. Environment variables override `avmapper.local.json`. Tool paths: `AVMAPPER_FFPROBE`, `AVMAPPER_FFMPEG`, `AVMAPPER_ANALYSIS_PYTHON`. Limits: `AVMAPPER_NOISE_FLOOR_STUDIO`, `AVMAPPER_NOISE_FLOOR`, `AVMAPPER_C50_MIN`.
