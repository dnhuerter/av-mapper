# avmapper for macOS

Local demo for Apple Silicon. The Swift shell hosts a local WebKit view. A read-only adapter uses the bundled AVMapper modules and the Mac's Python 3 and afinfo. No web server or remote fonts are used.

Build on a Mac with Xcode Command Line Tools installed. From the macos directory in this repository, run `./build.sh "$PWD/avmapper.app"`. Open the resulting app. To link an existing archive, run `open -n "$PWD/avmapper.app" --args --welcome --connect "/path/to/av-mapper/.cache"` with your own local cache path. The app looks up the project title in the adjacent local configuration and keeps the selected folder paths and summary metadata in local app preferences.

Click the SD card or Open project for recent projects. The right panel scrolls independently, including its heading. The × beside the update date hides the entry from the list. Files, indexes and Drive permissions remain intact. Undo restores the most recently removed entry for a few seconds. To add it later, select its folders again or use the archive linking command above. Launch with `--projects` to open the list directly.

## Your own Google Drive

Click the link symbol next to the documents question, then `Connect Google`. The browser opens, you sign in with your own account, and Drive folder links open with your own rights. Nothing has to be shared with anyone. avmapper asks for names and folders only (`drive.metadata.readonly`), never for file contents. The sign-in stays in your Mac's keychain, the names go straight from Google to your Mac. `Disconnect` withdraws it at Google and deletes it here. Without a sign-in the app reads Drive through the connected archive, as before.

The line appears only in builds that contain a Google client, see [setup](../docs/setup.md#google-sign-in-for-the-mac-app). After each new build macOS asks once whether avmapper may use its keychain entry.

## Projects

New project checks the selected folders. Choose a folder in either field to check one combined folder, or choose separate folders. The folder preview itself checks names and available metadata only. The indexed view reads previously computed results. It does not import, change originals, send emails, or initiate a transcription. Refresh reads the current state again.

New project looks for the recordings and then hands the whole folder to the Mac by itself ([how it works](../docs/setup.md#one-project-folder-in-the-background)). From then on the app can be closed. Stop, at the top of the preview, ends the work, and Transcribe in background goes on from there. The project list shows how many recordings have their text, a macOS notification says when the folder is done, and the entry then opens as an indexed project. This needs a connected archive, because the work runs in its avmapper folder. A Google Drive folder works the same way if it holds the recordings as well and is shared with the service account of the archive. Documents in Drive with audio on the Mac are only previewed. Removing the entry from the list does not stop the work.

The status line moves while avmapper looks for files. Once the recording count is known, the line shows how many recordings have been checked. After at least four recordings and two seconds, the app estimates the time left for that step from the average check time so far. Building the overview follows separately.

For Google Drive, click the link icon beside Where are your documents, paste a folder URL and press Return. You can also paste directly on the welcome screen. Click New project to read file metadata. This uses the linked archive's service account with the drive.metadata.readonly scope. Give that account Viewer access to the folder. The preview does not request sharing, download content, or sign into a personal Google account. The selected folder ID is saved with the recent project. This Mac build uses the Python.org 3.11 interpreter and its google-api-python-client and google-auth packages for Drive links. For local audio durations, select a separate audio folder. Drive-only recordings have unknown durations.

The overview progress line follows four equally weighted steps. These group the files, prepare the entries, build the timeline and summarize recording types. The percentage tracks completion of those steps. Each step may take a different amount of time.

The list shows recordings first. Episodes that only have documents so far are folded into one line below, a click opens it. Until a folder is transcribed, the top right says that the list is based on file names.

Up to twelve recordings appear individually. Larger timelines group older recordings by date, keeping the latest dated recording directly accessible. Files from the same day or without dates can be browsed by number. Choose a group to narrow the timeline and list. Use the back arrow or Escape for one level, or select Project again to see the whole project. Today marks the current local date.

Choose a recording or list row to open the full-window file view. A list row starts with its most recent recording in the selected range. The left column holds metadata and related files, the middle the takes and parallel tracks, the right the transcript with its script match. Every take is a track below that starts at 00:00:00, only files named as parts (`Part 1`, `Part 2`) start where the part before ends. The waveform above shows the selected file. Every length and position reads hours:minutes:seconds, such as 00:02:11. The selected take is darker, red only marks what needs attention: dropouts, passages off script, open checks.

The text at the top says what the recording is for, how much of the script it covers, which take it is, whether a studio voice is already edited or still raw with retakes, and where the edit stands. Lines without evidence are left out. A script is named as fully recorded, or with its share, the largest missing passages and where the reading ended. An intro or outro that another script repeats and that its complete recording leaves out too counts as fixed and not as missing. A correction counts as a complete new recording only if an earlier recording of the episode is read again in full and the timing shows it is not an edited copy. Audio and video files on the left are the heads of their tracks and sit level with them, scripts and plans stand above, and a click on the script opens it in Google Drive.

Tracks of one session share a time axis: several microphones of a recorder, a second device, a camera. Hatched parts show where a device starts late, stops early or has no signal for at least 3 seconds, and the file next to the track names them. Positions come from the nightly run, by sound where possible. It also marks tracks placed only by the devices' clocks or not synced at all. A folder preview has no such results. There, tracks of one session are files with the same recording time and length from one device, read from the files (Broadcast WAV).

Export (AAF) saves these tracks in sync as one file with embedded 24-bit audio. It needs ffmpeg and the pyaaf2 package in Python 3.11. Clock drift between devices is not corrected in the AAF.

Pinch on the trackpad to zoom waveform, tracks, markers and time scale together, down to two seconds, where single words and the pauses between them show. A click on a word in the transcript jumps there, and playback goes on. New transcripts store when each word starts. Older ones only have times per passage, so the place of a word is estimated from the sound until `python3 word_times.py` has transcribed them again. Zooming aims at the position line, not at the pointer: it moves to the middle and comes back into view after scrolling away. Scroll over the waveform to move along, the transcript follows. Without zoom, scrolling moves the position. When zoomed in, a running playback keeps the line in the middle until you scroll away, a click or the space bar takes it back. Press 0 or Show all to go back. Plus and minus zoom as well. The whole view fits the window, the waveform gives way first. Below 1000 px width the columns stack and the page scrolls.

Related files are grouped by type. A production plan shows up if it names a day on which the episode was recorded. Length is the running time of the selected recording. Device names the exact model if the file does, otherwise its kind. Location starts with the city or place from the production plan of that day, then lists what the recording sounds like, such as `Leipzig, outdoors: nature & street`. Studio and home studio need the plan, the script or the local profile of the person (`"records_at": "home"` in `voices.json`). Unknown stays empty.

Click the waveform, a track, the script bar, a transcript paragraph or a red point to move the position everywhere. Passages that leave the script are red in the transcript. Point at a red dot to read what was said, click the line below the tracks for the next one. With the waveform focused, the arrow keys move it by five seconds, less when zoomed in. The space bar plays the recording from there and stops it again, all three follow. It always plays the selected file alone. Play together, next to Tracks, plays it with the other synced tracks of its session from the same position, to hear the context. M mutes a track there. The dark frame shows what plays. Tracks without sync stay silent. Clock drift between devices is not corrected here either, and playback ends with the selected track. The app plays the original itself, so this needs the file on this Mac or a connected drive. Recordings known only from a Drive link cannot be played. Use Return to press a focused button in this view.

Waveform, facts and transcript are read when a recording is opened and are never saved in the summary. Waveforms are decoded locally with afconvert and need the original to be connected. Transcripts and sound values come from the avmapper index, so a folder preview only shows the waveform and format. Views saved by an earlier version need one Refresh.

The left and right arrow keys step through the recordings, one take at a time. Click the project name at the top or press Escape to return. Click the avmapper wordmark to go home or Switch project to open the project list.

The project includes font license files in web/. The sample UI test uses artificial data and a locally installed Chrome and Playwright. Run `node checks/preview.cjs` with Playwright available in the Node environment. The build is locally signed, without notarization.

## Mac preview checkpoint

The app starts with recent projects when available. Starting the app does not rescan the last selection. Cancel or Escape stops a manual scan. An explicit --connect still reads the supplied index.

Project groups recordings by episode code first. Explicit chapter, topic and interview labels, dated locations and indexed session IDs are additional signals. Timed takes from a common folder and device are split after a gap of more than 45 minutes or a change of day. A date alone creates a day group. Without a usable date or label, recordings stay in their source folder or appear as unsorted. Folders that every project names the same, such as `Audio Files`, show the name of the folder above. This is a read-only heuristic. No model is trained on project data. Material shows recording types.

Run in background returns to the project chooser while the scan continues. Select a scanning project to see its progress or cancel it. Other projects remain available. Quitting the app stops pending processes.

After a successful scan the app stores a local summary, including file names, dates, status and durations, under the user cache directory. Saved view reopens that snapshot. Refresh explicitly requests a new scan. Removing the project discards its snapshot. Undo restores the project entry, so the next open can require a scan.

Next field test: compare the suggested groups with the editor's expectations across varied projects. Check long recording days, unnamed folders, repeated interview names and mixed episode codes.
