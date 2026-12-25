# Benchmark results (2026-12-25)

| Area | Case | Result |
|---|---|---|
| Script matching | Episode 12 Station Take2.wav → Episode 12 Station.gdoc | pass |
| Script matching | E13 Airport final.wav → Episode 13 Airport.gdoc | pass |
| Script matching | Interview_Harbour_Tr1.WAV → Interview Harbour.gdoc | pass |
| Script matching | Neue Aufnahme 12.m4a → none | pass |
| Script matching | ZOOM0001_Tr1.WAV → none | pass |
| Script matching | Episode Interview.wav → none | pass |
| Source type and date | PTT-20261103-WA0001.opus → messenger, 2026-11-03 | pass |
| Source type and date | AUDIO-2026-11-03-14-22-05.m4a → messenger, 2026-11-03T14:22:05 | pass |
| Source type and date | Recording_20261103_142205.m4a → voice_memo, 2026-11-03T14:22:05 | pass |
| Source type and date | ZOOM0007.WAV → field_recorder, - | pass |
| Source type and date | 260311_001.WAV → field_recorder, - | pass |
| Naming convention | ABC S01 E03 Harbour Aufnahme Host.wav → ABC S01 E03, new folder | pass |
| Naming convention | ABC S1E3 Harbour Nachaufnahme.wav → ABC S01 E03, retake | pass |
| Naming convention | XYZ S02 E11 Night Part 2.m4a → XYZ S02 E11, part | pass |
| Naming convention | Episode 12 Station Take2.wav → none, new folder | pass |
| Device groups | ZOOM F6 → zoom | pass |
| Device groups | TASCAM DR-40X → tascam | pass |
| Device groups | MixPre-6 II → field_recorder | pass |
| Device groups | RODECaster Pro II → rode | pass |
| Device groups | DJI Mic 2 → lavalier | pass |
| Device groups | iPhone 15 → smartphone | pass |
| Device groups | C0001.WAV → camera | pass |
| Device groups | Scene001-001_Tr1.wav → zoom | pass |
| Device groups | MIC1.WAV → zoom | pass |
| Device groups | DR0000_0001.wav → tascam | pass |
| Device groups | MIXPRE-001.WAV → field_recorder | pass |
| Device groups | MVI_0001.MP4 → camera | pass |
| Confidence | name only → stage C | pass |
| Confidence | name + plan → stage B | pass |
| Confidence | name + content + plan → stage A | pass |
| Confidence | no signal → stage D | pass |
| Messenger and remote apps | WhatsApp Audio 2026-11-03 at 14.22.05.ogg → whatsapp | pass |
| Messenger and remote apps | AUD-20261103-WA0002.m4a → whatsapp | pass |
| Messenger and remote apps | audio_2026-11-03_14-22-05.ogg → telegram | pass |
| Messenger and remote apps | Audio Message.caf → imessage | pass |
| Messenger and remote apps | signal-2026-11-03-142205.m4a → signal | pass |
| Messenger and remote apps | New Recording 3.m4a → iphone_memo | pass |
| Messenger and remote apps | riverside_guest_raw.wav → riverside | pass |
| Messenger and remote apps | GMT20261103-142205_Recording.m4a → zoom | pass |
| Messenger and remote apps | ZOOM0001_Tr1.WAV → none | pass |
| Project list | Harbour Session 1/Audio Files → Harbour Session 1 | pass |
| Project list | Harbour Session 2/Media/Audio Files → Harbour Session 2 | pass |
| Project list | Harbour Session 1/Bounces → Harbour Session 1 · Bounces | pass |
| Project list | Audio Files → Audio Files | pass |
| Project list | Harbour/Guests → Guests | pass |
| Multitrack bleed | Tr1 8 dB into Tr2 → bleed; Tr2 25 dB into Tr1 → clean | pass |
| Project documents | Folge_12.txt → script | pass |
| Project documents | Produktionsplan.csv → plan | pass |
| Project documents | ideas.md → outline | pass |
| Project documents | notes_week2.md → plan | pass |
| Project documents | plan parsed → 4 entries, interview with 2 people and 2 tracks | pass |
| Plan check | 1 of 2 planned interview tracks → heads-up 'missing tracks' | pass |
| Plan check | recording on an unplanned day → no plan match | pass |
| Script versions | one version fits the recording better → that one | pass |
| Script versions | recording ends before they differ → open, but compared | pass |
| Script passages | misheard name and number → read, only the unspoken passage is missing | pass |
| Script passages | two words misheard as one → the script's words | pass |
| Script passages | an added “keine” → stays as heard | pass |
| Plan from file name | Interview 2.2.26.wav → planned interview Noa & Kim | pass |
| Plan from file name | Interview Lio.wav → interview on 2026-02-09 | pass |
| Plan from file name | Interview Kim.wav, no plan → script says Noa and Kim talk | pass |
| Plan from file name | Interview Noa.wav (host of both) → asked in the mail, no guess | pass |
| Voice and place | two interviews that day, lower voice → the one with Herr Lio | pass |
| Voice and place | atmo with birds, no name → plan entry in the garden | pass |
| Device type and plan | Interview 2.2.26.wav from a field_recorder → Garten | pass |
| Device type and plan | Interview 2.2.26.wav from a studio → Studio A | pass |
| Device type and plan | Interview 2.2.26.wav from a voice_memo → Handy | pass |
| Audio | skipped (ffmpeg, speech synthesizer or .venv-analysis missing) | skip |

**67 / 67 passed**
