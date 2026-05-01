# SubForge

**SubForge** is a Windows subtitle pipeline for turning fresh videos into subtitled videos with a clean, resumable workflow.

Put videos in `To Sub`, run the batch file, choose a subtitle language, and SubForge creates:

- an `.srt` subtitle file in `Subtitles srt`
- a video with visible burned-in subtitles in `Subbed`

The project is designed around one practical idea:

> fast enough to use, accurate enough to trust, and calm enough for a low-end PC.

Brand: **Maxime35**

---

## Folder Structure

```text
SubForge/
|-- Start_SubForge.bat
|-- subforge_engine.py
|-- requirements.txt
|-- To Sub/
|-- Video/
|-- Subtitles srt/
`-- Subbed/
```

### `To Sub`

Drop fresh videos here.

Example:

```text
To Sub/movie_fr.mp4
```

### `Video`

SubForge copies the selected source video here before processing.

This keeps `To Sub` as a simple drop folder and gives each run a stable local video path.

### `Subtitles srt`

Stores generated subtitle files.

Example:

```text
Subtitles srt/movie_fr.srt
```

### `Subbed`

Stores videos with subtitles burned directly into the image.

Example:

```text
Subbed/movie_fr_subbed_en.mp4
```

The subtitles are **visible subtitles**, not just a hidden selectable track. This is slower than soft subtitles, but it works in normal players without needing to manually enable a subtitle track.

---

## How To Use

1. Put one or more videos in `To Sub`.
2. Double-click `Start_SubForge.bat`.
3. Choose a video, or process all videos.
4. Enter the source language, or leave blank for auto-detect.
5. Choose a subtitle language from the quick menu, or type a custom language code.
6. Choose a quality mode.
7. Check the ETA shown before launch.

SubForge then:

1. checks FFmpeg, FFprobe, Python, disk space, and dependencies
2. copies the source video into `Video`
3. searches for local subtitles, embedded tracks, platform URL subtitles, and safe online databases
4. asks before falling back to audio-to-text with Faster-Whisper if no reliable subtitle is found
5. writes and validates the `.srt`
6. burns visible subtitles into the video
7. validates the final output

The launcher shows an estimate before starting heavy work. If a valid `.srt` already exists, the job is usually fast because SubForge only burns and validates. If no reliable subtitle is found, SubForge asks before launching AI generation and shows the estimated AI time.

---

## Quality Modes

### Eco

Fastest and coolest mode.

- model: `base`
- CPU int8
- low thread count
- best for quick drafts

### Balanced

Recommended default.

- model: `small`
- CPU int8
- controlled thread count
- good balance between speed and accuracy

### Quality

Best subtitle quality.

- model: `medium`
- CPU int8
- slower but more accurate

---

## Language Support

SubForge accepts many common ISO language codes, including:

```text
en English
fr French
es Spanish
de German
it Italian
pt Portuguese
pt-br Brazilian Portuguese
ar Arabic
he Hebrew
zh Chinese
zh-tw Chinese traditional
ja Japanese
ko Korean
ru Russian
uk Ukrainian
hi Hindi
ur Urdu
tr Turkish
nl Dutch
pl Polish
sv Swedish
no Norwegian
da Danish
fi Finnish
cs Czech
sk Slovak
ro Romanian
hu Hungarian
el Greek
id Indonesian
ms Malay
vi Vietnamese
th Thai
fa Persian
bn Bengali
ta Tamil
te Telugu
mr Marathi
```

Quick menu languages:

```text
1 en     English
2 fr     French
3 es     Spanish
4 zh     Chinese simplified
5 zh-tw  Chinese traditional
6 ja     Japanese
7 ko     Korean
8 ar     Arabic
9 custom code
```

SubForge first tries to reuse subtitles that already exist:

- `.srt` files near the video
- embedded subtitle tracks inside the source video
- platform subtitles from YouTube and other supported sites when a source URL is available
- safe online subtitle providers when the filename is specific enough to avoid bad matches

For platform subtitles, put a `.url` or `.txt` file next to the video with the same base name and the source URL inside it.

Example:

```text
To Sub/movie.mp4
To Sub/movie.url
```

If no reliable subtitle is found, SubForge asks before creating subtitles from the audio.

For English subtitles, SubForge can use Whisper translation directly.

For non-English target subtitles, such as Chinese or Japanese, SubForge transcribes the original speech first, then translates the subtitle text. This requires internet access for the translation step.

Chinese shortcuts:

```text
zh     Simplified Chinese
zh-cn  Simplified Chinese
zh-tw  Traditional Chinese
```

---

## Resume System

SubForge is resumable.

If the process stops:

- existing valid `.srt` files are reused
- existing valid subbed videos are skipped
- temporary extracted audio can be reused
- broken outputs are rebuilt automatically

Just run `Start_SubForge.bat` again.

---

## Output Naming

Input:

```text
movie.mp4
```

English subtitles:

```text
Subtitles srt/movie_en.srt
Subbed/movie_subbed_en.mp4
```

Chinese subtitles:

```text
Subtitles srt/movie_zh.srt
Subbed/movie_subbed_zh.mp4
```

---

## Requirements

SubForge needs:

- Windows
- Python 3.9+
- FFmpeg and FFprobe
- internet for first model/package download
- internet for non-English target translation

The batch file automatically creates a hidden local Python environment in `.subforge`.

FFmpeg is auto-detected from:

- local `Tools/ffmpeg/bin`
- the existing `Video-Enhancer` project tools
- system `PATH`

---

## Notes

- Video and audio are copied when possible.
- Final subtitles are burned into the video so they are visible in normal players.
- Public subtitle databases are skipped for generic filenames such as `videoplayback.mp4` to avoid wrong subtitle matches.
- Subtitle generation uses controlled CPU settings to avoid overheating low-end PCs.
- Logs and temporary files live in the hidden `.subforge` folder.
