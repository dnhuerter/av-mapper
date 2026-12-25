# Rough-cut sessions per DAW

audiomap finds the editor's DAW on the Mac: the newest project file (`.logicx`, `.rpp`, `.ptx`, `.als`, `.aup3`, `.cpr`, `.song`, `.bwproject`) in the editing folder, the project folder, `~/Music` and `~/Documents`, templates left out; without one, the first installed app in `/Applications`. `AVMAPPER_DAW` overrides it.

Every session then gets, in `2 Edit/<session>/`:

- a session for that DAW with every track in place (see the table),
- `<session> (to share).aaf`: all tracks lined up, audio embedded as mono 24-bit WAV, to send to collaborators whose paths differ from yours. It is an export copy, the originals stay untouched. Turn it off with `AVMAPPER_SHARE_AAF=0`.

`1 Recordings/<session>/` holds links named by display name that point to the untouched originals, for any DAW.

## Markers on the timeline

Every rough cut also shows what audiomap heard, at the spot:

- **Places** as regions: where the recording happens and where it changes (every 30 s, e.g. indoors in the flat, then out in the street), coloured warm indoors, green in nature, grey-blue in the street. A place that several mics heard counts once.
- **Speakers** by name (plan, voice library, else "voice 2"): turns of 3 s or more, short pauses bridged; the same person heard on two mics is one turn.
- **Heads-ups** (reverb, noise floor, outside noise, level swings, remote mic, double-ender, a take that ends mid-sentence) as red markers on the track they belong to, at the spot where it is worst (noisiest or most reverberant 10 s, first outside noise); file-wide ones such as the noise floor at the track start.

| Format | Places | Speakers | Heads-ups |
|---|---|---|---|
| Reaper `.rpp` | Coloured regions | Named items on a "Speakers" track | Red markers |
| DAWproject | Coloured markers | Markers | Red markers |
| FCPXML (Logic, Final Cut, Resolve) | Markers with duration | Markers with duration | Markers |
| AAF, Pro Tools session | Not yet | Not yet | Not yet |

| DAW / editor | Automatic today | Next step |
|---|---|---|
| Reaper | Native `.rpp`: opens with every track in place, parts and gaps, clock drift corrected by play rate | ReaScript for markers |
| Logic Pro | Template copy + links in `Media/Audio Files`, plus an FCPXML: *File > Import > Final Cut Pro XML* places every region. Logic has no API to place regions itself | |
| Pro Tools | A real session (`<session>/<session>.ptx`) built from the AAF through PTSL, Pro Tools' scripting interface, when Pro Tools 2022.12 or later is running with no session open (`pip install py-ptsl`, open source, no Avid SDK download needed). Otherwise the AAF: *File > Import > Session Data* | |
| Cubase / Nuendo | DAWproject (Cubase 14 and later), plus the AAF (*File > Import > AAF*, also Nuendo) | |
| Studio One | DAWproject (6.5 and later), plus the AAF | |
| Bitwig Studio | DAWproject (5.0.9 and later), drift corrected by warp markers | |
| Ableton Live | Links only: Live imports neither AAF, XML nor DAWproject | A native `.als`: the format is undocumented and changes with every Live version, so a set written blind may not open. It gets built once a real Live set from the test projects is there to copy the structure from |
| DaVinci Resolve / Fairlight | FCPXML or the AAF | |
| Final Cut Pro | FCPXML | |
| Premiere Pro | The AAF | |
| Adobe Audition | The AAF via Premiere, or links | |
| Audacity | Links only | `mod-script-pipe` scripting while Audacity runs |
| Hindenburg | Links only (no AAF or XML import) | |

Drift is corrected in the Reaper session (play rate) and the DAWproject (warp markers); FCPXML and AAF place the tracks by offset. The DAWproject validates against the official schema (bitwig/dawproject `Project.xsd`). None of these has been opened in the real application yet: the formats are tested against their parsers here and wait for the test projects on the Mac.
