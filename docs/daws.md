# Rough-cut sessions per DAW

avmapper finds the editor's DAW on the Mac: the newest project file (`.logicx`, `.rpp`, `.ptx`, `.als`, `.aup3`, `.cpr`, `.song`) in the editing folder, the project folder, `~/Music` and `~/Documents`, templates left out; without one, the first installed app in `/Applications`. `AVMAPPER_DAW` overrides it.

Every session then gets, in `2 Edit/<session>/`:

- a session for that DAW with every track in place (see the table),
- `<session> (to share).aaf`: all tracks lined up, audio embedded as mono 24-bit WAV, to send to collaborators whose paths differ from yours. It is an export copy, the originals stay untouched. Turn it off with `AVMAPPER_SHARE_AAF=0`.

`1 Recordings/<session>/` holds links named by display name that point to the untouched originals, for any DAW.

| DAW / editor | Automatic today | Next step |
|---|---|---|
| Reaper | Native `.rpp`: opens with every track in place, parts and gaps, clock drift corrected by play rate | ReaScript for markers |
| Logic Pro | Template copy + links in `Media/Audio Files`, plus an FCPXML: *File > Import > Final Cut Pro XML* places every region. Logic has no API to place regions itself | |
| Pro Tools | The AAF: *File > Import > Session Data* | PTSL (Pro Tools Scripting SDK, gRPC) to build the session while Pro Tools runs; needs the SDK from Avid |
| Cubase / Nuendo | The AAF (*File > Import > AAF*) | DAWproject (Cubase 14 and later) |
| Studio One | The AAF | DAWproject, Studio One's own exchange format |
| Bitwig Studio | Links only (no AAF or XML import) | DAWproject, Bitwig's native exchange format |
| Ableton Live | Links only (no AAF or XML import) | Write the `.als` (gzipped XML) directly |
| DaVinci Resolve / Fairlight | FCPXML or the AAF | |
| Final Cut Pro | FCPXML | |
| Premiere Pro | The AAF | |
| Adobe Audition | The AAF via Premiere, or links | |
| Audacity | Links only | `mod-script-pipe` scripting while Audacity runs |
| Hindenburg | Links only (no AAF or XML import) | |

Drift is only corrected in the Reaper session; FCPXML and AAF place the tracks by offset. None of these has been opened in the real application yet: the formats are tested against their parsers here and wait for the test projects on the Mac.
