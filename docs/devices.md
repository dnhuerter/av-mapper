# Device groups: what the recorders leave behind

avmapper recognizes the device first from embedded data (BWF `bext` originator, encoder tag), then from the
factory file names below. The patterns live in `DEVICE_GROUPS` in `detection.py`; override any group in
`devices.local.json`. Checked against the makers' manuals in December 2026, not yet against real files.

| Group | Factory file names (manual) | Embedded data | Source |
|---|---|---|---|
| Zoom H5/H6 | project folder `ZOOM0001`–`ZOOM9999`, files `ZOOM0002_LR.WAV`, `ZOOM0002_Tr1.WAV`, `ZOOM0002_Tr34.WAV`, backup `_BU` | BWF | [H6 manual](https://www.manualslib.com/manual/2621329/Zoom-H6.html?page=21) |
| Zoom H6essential (multitrack mode) | project `PRJ001`, tracks `TR_MIC.WAV`, `TR_1.WAV`–`TR_4.WAV`, mix `PRJ001_MIX`; 32-bit float | metadata writing optional | [H6essential v4 supplement](https://zoomcorp.com/media/documents/E_H6essential_v4.00_Supplementary.pdf) |
| Zoom F3 | `210101_001_Tr1.WAV` (date or user name, take number, track) | file name and take in metadata | [F3 manual](https://www.manualslib.com/manual/2563335/Zoom-F3.html?page=13) |
| Zoom F6/F8 | `Scene001-001.wav` (poly), `Scene001-001_Tr1.wav` (mono), `_Tr1_2` (stereo), `Scene001_001_32FP.wav` (dual/float); scene name can be the date, the folder or a user name | BWF `bext` + iXML (scene, take) | [F6 manual](https://www.manualslib.com/manual/1622864/Zoom-F6.html?page=41), [F8 manual](https://www.manualslib.com/manual/957991/Zoom-F8.html?page=50) |
| Zoom PodTrak P4next | folder `YYMMDD_HHMMSS`, master stereo there, multitrack `MIC1.WAV`–`MIC4.WAV`, `PHONES.WAV`, `USB.WAV` | | [P4next manual](https://zoomcorp.com/media/documents/E_P4next.pdf) |
| Tascam DR series | word mode `DR0000_0001.wav`, date mode `110101_0000.wav` (yymmdd) | | [DR-05 manual](https://www.manualslib.com/manual/1084092/Tascam-Dr-05.html?page=97) |
| Tascam DR-10L Pro (lavalier) | default `YYMMDD_0001.wav`, `[001]` added on a name clash; folder `SOUND`; 16/24-bit or 32-bit float | BWF `bext` + iXML | [DR-10L Pro manual](https://manual.tascam.jp/dr-10l_pro/om/en/manual.html) |
| Sound Devices MixPre | `MIXPRE-001.WAV` (name up to 20 characters, dash, 3-digit number) | BWF with timecode, track names and notes | [MixPre-3 II guide](https://images.static-thomann.de/pics/atg/atgdata/document/manual/436772_mixpre3_ug_en.pdf) |
| Røde Wireless PRO / Interview PRO | transmitter name followed by a sequential number; name settable (letters, digits, `_`) | 32-bit float option | [Røde: default names](https://new.rode.com/about/news-info/how-to-set-default-names-for-wireless-pro-and-interview-pro-recordings) |
| DJI Mic 2 | WAV, a new file every 30 min (23 min at 32-bit float); names not documented | | [DJI Mic 2 FAQ](https://www.dji.com/mic-2/faq) |
| Smartphones | iPhone Voice Memos `Neue Aufnahme N.m4a` / `New Recording N.m4a`, encoder `com.apple.VoiceMemos`; Android `Recording_YYYYMMDD_HHMMSS.m4a` | MP4 `creation_time` | |
| Cameras | Sony `C0001.MP4` (sidecar `C0001M01.XML`) or Cam ID + reel (`A001C001…`); Canon `MVI_0001.MP4` + `MVI_0001.XML` | make/model, timecode | [Sony](https://helpguide.sony.net/ilc/2510/v1/en/contents/0601_set_xavc_s_file_name.html), [Canon XF605](https://www.manualslib.com/manual/2427154/Canon-Xf605.html?page=38) |

Not documented by the maker, so matched by embedded name only: RØDECaster Pro II, Røde and DJI transmitter
files. One real file per device would settle these.

## Device type as a hint for the plan

When several plan entries fit a file, the device type narrows them down: a field recorder or lavalier means
an appointment on location (not the studio, a memo or a call), a studio take means the studio, a phone memo
or messenger file means a memo or phone appointment, a remote recording means a call.
