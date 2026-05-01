import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import textwrap
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


SUPPORTED_VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".avi", ".m4v", ".webm", ".ts", ".flv"}

_M35_A = (77, 97, 120, 105, 109, 101, 51, 53)
_M35_B = (77, 97, 120, 105, 109, 101)
_M35_SIG = "02FDF94DCD96E6E262B74FE23AC22F6035792CEA7653397A8ABB966C090BE1C6"


def _m35_decode(values):
    return "".join(chr(v) for v in values)


def _m35_brand():
    return _m35_decode(_M35_A)


def _m35_creator():
    return _m35_decode(_M35_B)


def _m35_guard(root: Path):
    payload = f"{_m35_brand()}|{_m35_creator()}|SubForge|AI Subtitle Pipeline"
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest().upper()
    if digest != _M35_SIG:
        raise RuntimeError("SubForge protection mark failed.")

    engine_text = Path(__file__).read_text(encoding="utf-8", errors="replace")
    for token in ("_M35_SIG", "_m35_guard", "_m35_brand"):
        if token not in engine_text:
            raise RuntimeError("SubForge engine protection mark is incomplete.")

    launcher = Path(root) / "Start_SubForge.bat"
    if launcher.exists():
        launcher_text = launcher.read_text(encoding="utf-8", errors="replace")
        for token in ("Assert-M35Mark", "_M35_Sig", "Get-M35Brand"):
            if token not in launcher_text:
                raise RuntimeError("SubForge launcher protection mark is incomplete.")

    return _m35_brand(), _m35_creator()

LANG_ALIASES = {
    "": "",
    "auto": "",
    "eng": "en",
    "anglais": "en",
    "english": "en",
    "fra": "fr",
    "fre": "fr",
    "francais": "fr",
    "french": "fr",
    "spa": "es",
    "spanish": "es",
    "espagnol": "es",
    "ger": "de",
    "deu": "de",
    "german": "de",
    "allemand": "de",
    "ita": "it",
    "italian": "it",
    "por": "pt",
    "portuguese": "pt",
    "pt-br": "pt-br",
    "pt_br": "pt-br",
    "brazilian": "pt-br",
    "brazilian portuguese": "pt-br",
    "ara": "ar",
    "arabic": "ar",
    "heb": "he",
    "hebrew": "he",
    "iw": "he",
    "cn": "zh",
    "zh-cn": "zh",
    "zh_cn": "zh",
    "zh": "zh",
    "chinese": "zh",
    "mandarin": "zh",
    "zh-tw": "zh-tw",
    "zh_tw": "zh-tw",
    "tw": "zh-tw",
    "jp": "ja",
    "japanese": "ja",
    "jpn": "ja",
    "kr": "ko",
    "korean": "ko",
    "kor": "ko",
    "rus": "ru",
    "russian": "ru",
    "ukrainian": "uk",
    "ukr": "uk",
    "hindi": "hi",
    "hin": "hi",
    "urdu": "ur",
    "turkish": "tr",
    "tur": "tr",
    "dutch": "nl",
    "nld": "nl",
    "dut": "nl",
    "polish": "pl",
    "pol": "pl",
    "swedish": "sv",
    "swe": "sv",
    "norwegian": "no",
    "nor": "no",
    "danish": "da",
    "dan": "da",
    "finnish": "fi",
    "fin": "fi",
    "czech": "cs",
    "ces": "cs",
    "cze": "cs",
    "slovak": "sk",
    "slk": "sk",
    "romanian": "ro",
    "ron": "ro",
    "rum": "ro",
    "hungarian": "hu",
    "hun": "hu",
    "greek": "el",
    "ell": "el",
    "gre": "el",
    "indonesian": "id",
    "malay": "ms",
    "vietnamese": "vi",
    "thai": "th",
    "persian": "fa",
    "farsi": "fa",
    "bengali": "bn",
    "tamil": "ta",
    "telugu": "te",
    "marathi": "mr",
    "swahili": "sw",
    "afrikaans": "af",
}

GOOGLE_TARGET_ALIASES = {
    "zh": "zh-CN",
    "zh-cn": "zh-CN",
    "zh-tw": "zh-TW",
    "pt-br": "pt",
    "he": "iw",
    "jw": "jv",
}

ISO639_2 = {
    "en": "eng", "fr": "fre", "es": "spa", "de": "ger", "it": "ita",
    "pt": "por", "pt-br": "por", "ar": "ara", "he": "heb",
    "zh": "chi", "zh-cn": "chi", "zh-tw": "chi",
    "ja": "jpn", "ko": "kor", "ru": "rus", "hi": "hin", "ur": "urd", "tr": "tur",
    "nl": "dut", "pl": "pol", "sv": "swe", "no": "nor", "da": "dan",
    "fi": "fin", "cs": "cze", "sk": "slo", "el": "gre", "ro": "rum", "uk": "ukr",
    "hu": "hun", "id": "ind", "ms": "may", "vi": "vie", "th": "tha",
    "fa": "per", "bn": "ben", "ta": "tam", "te": "tel", "mr": "mar",
    "sw": "swa", "af": "afr",
}

MODE_CONFIG = {
    "eco": {
        "model": "base",
        "beam_size": 1,
        "cpu_threads": 2,
        "factor": 0.35,
        "label": "Eco",
    },
    "balanced": {
        "model": "small",
        "beam_size": 1,
        "cpu_threads": 3,
        "factor": 0.85,
        "label": "Balanced",
    },
    "quality": {
        "model": "medium",
        "beam_size": 3,
        "cpu_threads": 4,
        "factor": 1.8,
        "label": "Quality",
    },
}


@dataclass
class Cue:
    start: float
    end: float
    text: str


class Logger:
    def __init__(self, log_path: Path):
        self.log_path = log_path
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, message: str) -> None:
        line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {message}"
        print(line, flush=True)
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")


def safe_stem(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned or "video"


def normalize_lang(code: str) -> str:
    raw = (code or "").strip().lower().replace("_", "-")
    return LANG_ALIASES.get(raw, raw)


def google_target(code: str) -> str:
    code = normalize_lang(code)
    return GOOGLE_TARGET_ALIASES.get(code, code)


def filename_lang(code: str) -> str:
    code = normalize_lang(code) or "auto"
    return code.lower().replace("-", "_")


def metadata_lang(code: str) -> str:
    code = normalize_lang(code)
    return ISO639_2.get(code, ISO639_2.get(code.split("-")[0], "und"))


def fmt_time(seconds: float) -> str:
    seconds = max(0.0, float(seconds or 0.0))
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def fmt_srt_time(seconds: float) -> str:
    seconds = max(0.0, float(seconds or 0.0))
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int(round((seconds - math.floor(seconds)) * 1000))
    if millis >= 1000:
        secs += 1
        millis -= 1000
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def run_command(args, logger: Logger, title: str, check=True):
    logger.write(title)
    logger.write("Command: " + " ".join(f'"{a}"' if " " in str(a) else str(a) for a in args))
    process = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    if process.stdout:
        with logger.log_path.open("a", encoding="utf-8") as f:
            f.write(process.stdout)
            if not process.stdout.endswith("\n"):
                f.write("\n")
    if check and process.returncode != 0:
        raise RuntimeError(f"{title} failed with exit code {process.returncode}. See log: {logger.log_path}")
    return process


def ffprobe_json(ffprobe: str, file_path: Path):
    process = subprocess.run(
        [ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(file_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if process.returncode != 0:
        raise RuntimeError(f"FFprobe could not read: {file_path}\n{process.stderr}")
    return json.loads(process.stdout)


def get_duration(ffprobe: str, file_path: Path) -> float:
    data = ffprobe_json(ffprobe, file_path)
    duration = data.get("format", {}).get("duration")
    if duration:
        return float(duration)
    for stream in data.get("streams", []):
        if stream.get("duration"):
            return float(stream["duration"])
    raise RuntimeError(f"Could not read duration: {file_path}")


def has_subtitle_stream(ffprobe: str, file_path: Path) -> bool:
    data = ffprobe_json(ffprobe, file_path)
    return any(stream.get("codec_type") == "subtitle" for stream in data.get("streams", []))


def srt_is_valid(path: Path) -> bool:
    if not path.exists() or path.stat().st_size < 20:
        return False
    text = path.read_text(encoding="utf-8", errors="replace")
    return "-->" in text and bool(re.search(r"\d\d:\d\d:\d\d,\d\d\d\s+-->\s+\d\d:\d\d:\d\d,\d\d\d", text))


def parse_srt_time(value: str) -> float:
    match = re.match(r"(\d\d):(\d\d):(\d\d),(\d\d\d)", value.strip())
    if not match:
        return 0.0
    hours, minutes, seconds, millis = (int(part) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds + millis / 1000.0


def srt_timing_stats(path: Path):
    if not path.exists():
        return {"count": 0, "first": 0.0, "last": 0.0}
    text = path.read_text(encoding="utf-8", errors="replace")
    times = re.findall(
        r"(\d\d:\d\d:\d\d,\d\d\d)\s+-->\s+(\d\d:\d\d:\d\d,\d\d\d)",
        text,
    )
    if not times:
        return {"count": 0, "first": 0.0, "last": 0.0}
    starts = [parse_srt_time(start) for start, _ in times]
    ends = [parse_srt_time(end) for _, end in times]
    return {"count": len(times), "first": min(starts), "last": max(ends)}


def srt_has_bad_provider_marker(path: Path) -> bool:
    if not path.exists():
        return False
    sample = path.read_text(encoding="utf-8", errors="replace")[:3000].lower()
    bad_markers = (
        "opensubtitles.org",
        "advertise your product",
        "iklan produk",
        "iklan barangan",
        "sync and corrections",
    )
    return any(marker in sample for marker in bad_markers)


def srt_matches_video(path: Path, duration: float, logger: Logger, label: str = "SRT") -> bool:
    if not srt_is_valid(path):
        return False
    if srt_has_bad_provider_marker(path):
        logger.write(f"{label} rejected: provider advert / watermark detected.")
        return False
    stats = srt_timing_stats(path)
    if stats["count"] < 2:
        logger.write(f"{label} rejected: too few subtitle cues.")
        return False
    if duration > 0 and stats["last"] > duration + max(20.0, duration * 0.10):
        logger.write(
            f"{label} rejected: subtitle timeline ends at {fmt_time(stats['last'])}, "
            f"but video duration is {fmt_time(duration)}."
        )
        return False
    return True


def subtitle_stream_timeline_ok(ffprobe: str, output: Path, source_duration: float, logger: Logger) -> bool:
    data = ffprobe_json(ffprobe, output)
    subtitles = [stream for stream in data.get("streams", []) if stream.get("codec_type") == "subtitle"]
    for stream in subtitles:
        raw_duration = stream.get("duration")
        if not raw_duration:
            continue
        try:
            subtitle_duration = float(raw_duration)
        except Exception:
            continue
        if source_duration > 0 and subtitle_duration > source_duration + max(20.0, source_duration * 0.10):
            logger.write(
                f"Final subtitle stream rejected: subtitle duration {fmt_time(subtitle_duration)} "
                f"is much longer than video duration {fmt_time(source_duration)}."
            )
            return False
    return True


def final_video_is_valid(ffprobe: str, source: Path, output: Path, logger: Logger, require_subtitle_stream: bool = False) -> bool:
    if not output.exists() or output.stat().st_size <= 0:
        return False
    try:
        source_duration = get_duration(ffprobe, source)
        output_duration = get_duration(ffprobe, output)
        if abs(source_duration - output_duration) > 5:
            logger.write(f"Final duration mismatch. Source={source_duration:.2f}, Output={output_duration:.2f}")
            return False
        if require_subtitle_stream and not has_subtitle_stream(ffprobe, output):
            logger.write("Final output has no subtitle stream.")
            return False
        if not subtitle_stream_timeline_ok(ffprobe, output, source_duration, logger):
            return False
        return True
    except Exception as exc:
        logger.write(f"Final validation failed: {exc}")
        return False


def estimate_seconds(duration: float, mode: str, target: str, srt_ready: bool, final_ready: bool) -> float:
    if final_ready:
        return 0.0
    config = MODE_CONFIG[mode]
    extract = min(180.0, max(8.0, duration * 0.02))
    transcribe = 0.0 if srt_ready else max(30.0, duration * config["factor"])
    translate = 0.0
    if not srt_ready and normalize_lang(target) not in ("en", ""):
        translate = max(20.0, duration * 0.05)
    embed = min(240.0, max(10.0, duration * 0.04))
    return extract + transcribe + translate + embed


def check_disk_space(root: Path, video: Path, logger: Logger) -> None:
    usage = shutil.disk_usage(root)
    required = max(video.stat().st_size * 2.0, 2 * 1024**3)
    logger.write(f"Disk free: {usage.free / 1024**3:.1f} GB. Estimated required: {required / 1024**3:.1f} GB.")
    if usage.free < required:
        raise RuntimeError("Not enough free disk space for a safe subtitle job. Free space, then rerun.")


def process_exists(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        result = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        return str(pid) in result.stdout
    except Exception:
        return False


def acquire_lock(work_root: Path, logger: Logger) -> Path:
    lock_dir = work_root / "pipeline.lock"
    owner_file = lock_dir / "owner.pid"
    if lock_dir.exists():
        owner = 0
        try:
            owner = int(owner_file.read_text(encoding="utf-8").strip())
        except Exception:
            owner = 0
        if process_exists(owner):
            raise RuntimeError("This video is already being processed. Stop the active run or wait for it to finish.")
        logger.write(f"Removing stale lock: {lock_dir}")
        shutil.rmtree(lock_dir, ignore_errors=True)
    lock_dir.mkdir(parents=True, exist_ok=True)
    owner_file.write_text(str(os.getpid()), encoding="ascii")
    (lock_dir / "started.txt").write_text(datetime.now().strftime("%Y-%m-%d %H:%M:%S"), encoding="ascii")
    return lock_dir


def release_lock(lock_dir: Path) -> None:
    if lock_dir and lock_dir.exists():
        shutil.rmtree(lock_dir, ignore_errors=True)


def staged_video_copy(source: Path, video_dir: Path, logger: Logger) -> Path:
    video_dir.mkdir(parents=True, exist_ok=True)
    target = video_dir / source.name
    if source.resolve() == target.resolve():
        logger.write("Video is already in the Video folder.")
        return target
    if target.exists() and target.stat().st_size == source.stat().st_size:
        logger.write("Stable video copy already exists. Reusing it.")
        return target
    if target.exists():
        logger.write("Existing Video copy differs from source. Replacing it.")
        target.unlink()
    temp = target.with_suffix(target.suffix + ".copying")
    if temp.exists():
        temp.unlink()
    logger.write(f"Copying source video into Video folder: {target.name}")
    shutil.copy2(source, temp)
    temp.replace(target)
    return target


def write_srt_meta(meta_path: Path, source_video: Path, target_lang: str, method: str) -> None:
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    meta = {
        "source": str(source_video),
        "target": normalize_lang(target_lang),
        "method": method,
        "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")


def confirm_ai_generation(estimate: float, logger: Logger) -> bool:
    print("")
    print("No reliable subtitle was found from local files, embedded tracks, platform URL subtitles, or safe databases.")
    print(f"SubForge can generate subtitles from the audio. Estimated AI time: {fmt_time(estimate)}.")
    try:
        answer = input("Generate subtitles with AI now? [Y/N], default Y: ").strip().lower()
    except EOFError:
        logger.write("AI generation confirmation could not read console input. Rerun interactively and answer Y or N.")
        return False
    return answer != "n"


def srt_ready_for_target(srt_path: Path, meta_path: Path, target_lang: str, logger: Logger, duration: float = 0.0) -> bool:
    if duration > 0:
        if not srt_matches_video(srt_path, duration, logger, "Existing SRT"):
            return False
    elif not srt_is_valid(srt_path):
        return False
    if not meta_path.exists():
        logger.write("Valid SRT found without internal metadata. Reusing it as a user-provided subtitle.")
        return True
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if normalize_lang(meta.get("target", "")) == normalize_lang(target_lang):
            return True
        logger.write("Existing SRT targets a different language. Rebuilding it.")
        return False
    except Exception:
        logger.write("Existing SRT metadata is unreadable. Reusing valid SRT anyway.")
        return True


def convert_subtitle_to_srt(ffmpeg: str, subtitle_path: Path, srt_path: Path, logger: Logger, duration: float = 0.0) -> bool:
    if subtitle_path.resolve() == srt_path.resolve() and srt_matches_video(srt_path, duration, logger, "Local SRT"):
        return True
    srt_path.parent.mkdir(parents=True, exist_ok=True)
    if subtitle_path.suffix.lower() == ".srt":
        shutil.copy2(subtitle_path, srt_path)
        return srt_matches_video(srt_path, duration, logger, "Local SRT")

    temp = srt_path.with_suffix(".converted.srt")
    if temp.exists():
        temp.unlink()
    result = run_command(
        [ffmpeg, "-hide_banner", "-y", "-i", str(subtitle_path), str(temp)],
        logger,
        f"Converting subtitle to SRT: {subtitle_path.name}",
        check=False,
    )
    if result.returncode == 0 and srt_matches_video(temp, duration, logger, "Converted subtitle"):
        if srt_path.exists():
            srt_path.unlink()
        temp.replace(srt_path)
        return True
    if temp.exists():
        temp.unlink()
    return False


def local_subtitle_candidates(video: Path, srt_dir: Path, to_sub: Path, target_lang: str):
    stem = safe_stem(video.stem)
    lang = filename_lang(target_lang)
    names = [
        f"{stem}.srt",
        f"{stem}_{lang}.srt",
        f"{stem}.{lang}.srt",
        f"{video.stem}.srt",
        f"{video.stem}_{lang}.srt",
        f"{video.stem}.{lang}.srt",
    ]
    exts = [".srt", ".vtt", ".ass", ".ssa"]
    folders = [srt_dir, video.parent, to_sub, video.parent.parent / "To Sub"]
    seen = set()
    for folder in folders:
        if not folder.exists():
            continue
        for name in names:
            candidate = folder / name
            if candidate.exists() and candidate.is_file() and str(candidate).lower() not in seen:
                seen.add(str(candidate).lower())
                yield candidate
        for ext in exts:
            for candidate in folder.glob(f"{video.stem}*{ext}"):
                if candidate.exists() and candidate.is_file() and str(candidate).lower() not in seen:
                    seen.add(str(candidate).lower())
                    yield candidate


def try_reuse_local_subtitle(ffmpeg: str, video: Path, srt_dir: Path, to_sub: Path, srt_path: Path, meta_path: Path, target_lang: str, duration: float, logger: Logger) -> bool:
    for candidate in local_subtitle_candidates(video, srt_dir, to_sub, target_lang):
        if candidate.resolve() == srt_path.resolve():
            if srt_ready_for_target(srt_path, meta_path, target_lang, logger, duration):
                write_srt_meta(meta_path, video, target_lang, "local-existing")
                logger.write(f"Using existing local subtitle: {candidate}")
                return True
            continue
        logger.write(f"Testing local subtitle candidate: {candidate}")
        if convert_subtitle_to_srt(ffmpeg, candidate, srt_path, logger, duration):
            write_srt_meta(meta_path, video, target_lang, "local-copy")
            logger.write(f"Local subtitle accepted: {candidate}")
            return True
    return False


def subtitle_streams(ffprobe: str, video: Path):
    data = ffprobe_json(ffprobe, video)
    return [stream for stream in data.get("streams", []) if stream.get("codec_type") == "subtitle"]


def pick_subtitle_stream(streams, target_lang: str):
    if not streams:
        return None
    requested = {normalize_lang(target_lang), metadata_lang(target_lang)}
    for stream in streams:
        tag_lang = normalize_lang(stream.get("tags", {}).get("language", ""))
        if tag_lang in requested or stream.get("tags", {}).get("language", "") in requested:
            return stream
    if len(streams) == 1:
        return streams[0]
    return None


def try_extract_embedded_subtitle(ffmpeg: str, ffprobe: str, video: Path, srt_path: Path, meta_path: Path, target_lang: str, logger: Logger) -> bool:
    streams = subtitle_streams(ffprobe, video)
    if not streams:
        return False
    stream = pick_subtitle_stream(streams, target_lang)
    if not stream:
        logger.write(f"Embedded subtitles found, but no clear match for target language {target_lang}.")
        return False
    stream_index = stream.get("index")
    temp = srt_path.with_suffix(".embedded.srt")
    if temp.exists():
        temp.unlink()
    result = run_command(
        [ffmpeg, "-hide_banner", "-y", "-i", str(video), "-map", f"0:{stream_index}", str(temp)],
        logger,
        "Extracting embedded subtitle track",
        check=False,
    )
    if result.returncode == 0 and srt_matches_video(temp, get_duration(ffprobe, video), logger, "Embedded subtitle"):
        if srt_path.exists():
            srt_path.unlink()
        temp.replace(srt_path)
        write_srt_meta(meta_path, video, target_lang, "embedded")
        logger.write("Embedded subtitle accepted.")
        return True
    if temp.exists():
        temp.unlink()
    logger.write("Embedded subtitle extraction did not produce a valid SRT.")
    return False


def subliminal_language(target_lang: str):
    from babelfish import Language

    code = normalize_lang(target_lang)
    if code == "zh":
        for value in ("zh-Hans", "zh-CN", "zho"):
            try:
                return Language.fromietf(value) if "-" in value else Language.fromalpha3b(value)
            except Exception:
                pass
    if code == "zh-tw":
        for value in ("zh-Hant", "zh-TW", "zho"):
            try:
                return Language.fromietf(value) if "-" in value else Language.fromalpha3b(value)
            except Exception:
                pass
    if len(code) == 2:
        return Language.fromalpha2(code)
    try:
        return Language.fromietf(code)
    except Exception:
        return Language.fromalpha2(code.split("-")[0])


def extract_urls_from_text(text: str):
    return re.findall(r"https?://[^\s\"'<>]+", text or "")


def find_platform_urls(ffprobe: str, root: Path, video: Path, logger: Logger):
    candidates = []
    folders = [video.parent, root / "To Sub", root / "Video"]
    suffixes = [".url", ".txt", ".info.json", ".json"]
    for folder in folders:
        if not folder.exists():
            continue
        for suffix in suffixes:
            path = folder / f"{video.stem}{suffix}"
            if path.exists() and path.is_file():
                candidates.append(path)

    urls = []
    for path in candidates:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
            if path.suffix.lower() == ".json":
                try:
                    data = json.loads(text)
                    for key in ("webpage_url", "original_url", "url"):
                        value = data.get(key)
                        if isinstance(value, str) and value.startswith(("http://", "https://")):
                            urls.append(value)
                except Exception:
                    pass
            urls.extend(extract_urls_from_text(text))
        except Exception as exc:
            logger.write(f"Could not read platform URL sidecar {path.name}: {exc}")

    try:
        data = ffprobe_json(ffprobe, video)
        tags = {}
        tags.update(data.get("format", {}).get("tags", {}) or {})
        for stream in data.get("streams", []):
            tags.update(stream.get("tags", {}) or {})
        for value in tags.values():
            if isinstance(value, str):
                urls.extend(extract_urls_from_text(value))
    except Exception:
        pass

    clean = []
    seen = set()
    for url in urls:
        url = url.strip().rstrip(".,)")
        key = url.lower()
        if key not in seen:
            seen.add(key)
            clean.append(url)
    if clean:
        logger.write(f"Platform URL found for subtitle extraction: {clean[0]}")
    return clean


def yt_dlp_langs(target_lang: str):
    code = normalize_lang(target_lang)
    mapping = {
        "zh": ["zh-Hans", "zh-CN", "zh"],
        "zh-tw": ["zh-Hant", "zh-TW", "zh"],
        "pt-br": ["pt-BR", "pt"],
    }
    langs = mapping.get(code, [code])
    base = code.split("-")[0]
    if base and base not in langs:
        langs.append(base)
    return [lang for lang in langs if lang]


def try_download_platform_subtitle(ffmpeg: str, ffprobe: str, root: Path, video: Path, srt_path: Path, meta_path: Path, target_lang: str, duration: float, work_root: Path, logger: Logger) -> bool:
    urls = find_platform_urls(ffprobe, root, video, logger)
    if not urls:
        logger.write("No platform URL sidecar or source URL metadata found.")
        logger.write("Tip: put a .url or .txt file next to the video with the YouTube/platform URL to extract official subtitles.")
        return False

    try:
        import yt_dlp  # noqa: F401
    except Exception as exc:
        logger.write(f"Platform subtitle extraction unavailable: {exc}")
        return False

    platform_dir = work_root / "platform_subtitles"
    shutil.rmtree(platform_dir, ignore_errors=True)
    platform_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg_dir = str(Path(ffmpeg).parent)
    langs = ",".join(yt_dlp_langs(target_lang))
    base_args = [
        sys.executable, "-m", "yt_dlp",
        "--skip-download",
        "--no-playlist",
        "--no-warnings",
        "--ffmpeg-location", ffmpeg_dir,
        "--sub-langs", langs,
        "--sub-format", "srt/vtt/best",
        "--convert-subs", "srt",
        "-o", str(platform_dir / "%(id)s.%(ext)s"),
    ]

    for url in urls:
        for subtitle_mode, flag in (("official", "--write-subs"), ("auto-generated", "--write-auto-subs")):
            logger.write(f"Checking {subtitle_mode} platform subtitles for {target_lang}.")
            process = subprocess.run(
                base_args + [flag, url],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if process.stdout:
                with logger.log_path.open("a", encoding="utf-8") as f:
                    f.write(process.stdout)
                    if not process.stdout.endswith("\n"):
                        f.write("\n")

            candidates = sorted(
                list(platform_dir.glob("*.srt")) + list(platform_dir.glob("*.vtt")),
                key=lambda p: p.stat().st_size if p.exists() else 0,
                reverse=True,
            )
            for candidate in candidates:
                logger.write(f"Testing platform subtitle candidate: {candidate.name}")
                if convert_subtitle_to_srt(ffmpeg, candidate, srt_path, logger, duration):
                    write_srt_meta(meta_path, video, target_lang, f"platform-{subtitle_mode}")
                    logger.write(f"Platform subtitle accepted: {candidate.name}")
                    return True
            for stale in candidates:
                try:
                    stale.unlink()
                except Exception:
                    pass

    logger.write("No usable platform subtitle was found.")
    return False


def is_generic_video_name(video: Path) -> bool:
    stem = re.sub(r"[\W_]+", "", video.stem.lower())
    generic = {
        "videoplayback", "video", "movie", "download", "output", "final",
        "clip", "sample", "untitled", "recording", "screenrecording",
    }
    return stem in generic or re.fullmatch(r"(video|clip|movie|download)\d*", stem or "") is not None


def try_download_online_subtitle(video: Path, srt_path: Path, meta_path: Path, target_lang: str, duration: float, work_root: Path, logger: Logger) -> bool:
    if is_generic_video_name(video):
        logger.write(f"Skipping public subtitle database lookup: generic filename '{video.name}' is too risky.")
        return False

    try:
        from subliminal import download_best_subtitles, region, save_subtitles, scan_video
    except Exception as exc:
        logger.write(f"Online subtitle lookup unavailable: {exc}")
        return False

    online_dir = work_root / "online_subtitles"
    cache_file = work_root / "subliminal_cache.dbm"
    shutil.rmtree(online_dir, ignore_errors=True)
    online_dir.mkdir(parents=True, exist_ok=True)

    try:
        region.configure("dogpile.cache.dbm", arguments={"filename": str(cache_file)})
    except Exception:
        pass

    try:
        lang = subliminal_language(target_lang)
        logger.write(f"Searching online subtitle providers for {target_lang}.")
        scanned = scan_video(str(video))
        found = download_best_subtitles([scanned], {lang})
        subtitles = found.get(scanned, [])
        if not subtitles:
            logger.write("No online subtitle provider returned a usable subtitle.")
            return False
        save_subtitles(scanned, subtitles, directory=str(online_dir), single=True)
        candidates = sorted(online_dir.glob("*.srt"), key=lambda p: p.stat().st_size if p.exists() else 0, reverse=True)
        for candidate in candidates:
            if srt_matches_video(candidate, duration, logger, "Online subtitle"):
                if srt_path.exists():
                    srt_path.unlink()
                shutil.copy2(candidate, srt_path)
                write_srt_meta(meta_path, video, target_lang, "online-provider")
                logger.write(f"Online subtitle accepted: {candidate.name}")
                return True
        logger.write("Online subtitle download completed but no valid SRT was produced.")
        return False
    except Exception as exc:
        logger.write(f"Online subtitle lookup failed safely: {exc}")
        return False


def extract_audio(ffmpeg: str, video: Path, wav_path: Path, logger: Logger) -> None:
    if wav_path.exists() and wav_path.stat().st_size > 1024:
        logger.write("Reusable extracted audio found. Skipping audio extraction.")
        return
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    if wav_path.exists():
        wav_path.unlink()
    run_command(
        [
            ffmpeg, "-hide_banner", "-y", "-i", str(video),
            "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav_path),
        ],
        logger,
        "Extracting clean 16 kHz mono audio",
    )
    if not wav_path.exists() or wav_path.stat().st_size <= 1024:
        raise RuntimeError("Audio extraction did not create a usable WAV file.")


def wrap_subtitle_text(text: str) -> str:
    text = re.sub(r"\s+", " ", (text or "").strip())
    if not text:
        return ""
    if re.search(r"[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]", text):
        return text
    return "\n".join(textwrap.wrap(text, width=84, break_long_words=False, break_on_hyphens=False))


def write_srt(cues, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    index = 1
    for cue in cues:
        text = wrap_subtitle_text(cue.text)
        if not text:
            continue
        end = max(cue.end, cue.start + 0.2)
        lines.append(str(index))
        lines.append(f"{fmt_srt_time(cue.start)} --> {fmt_srt_time(end)}")
        lines.append(text)
        lines.append("")
        index += 1
    path.write_text("\n".join(lines), encoding="utf-8-sig")


def transcribe_or_translate(audio_path: Path, duration: float, source: str, target: str, mode: str, model_cache: Path, logger: Logger):
    os.environ.setdefault("HF_HOME", str(model_cache))
    os.environ.setdefault("XDG_CACHE_HOME", str(model_cache))
    os.environ.setdefault("OMP_NUM_THREADS", str(MODE_CONFIG[mode]["cpu_threads"]))
    os.environ.setdefault("MKL_NUM_THREADS", str(MODE_CONFIG[mode]["cpu_threads"]))

    try:
        from faster_whisper import WhisperModel
    except Exception as exc:
        raise RuntimeError(
            "Faster-Whisper is not installed in the SubForge runtime. "
            "Rerun Start_SubForge.bat with internet access so it can install AI dependencies."
        ) from exc

    source = normalize_lang(source)
    target = normalize_lang(target)
    config = MODE_CONFIG[mode]
    model_name = config["model"]
    task = "translate" if target == "en" and source != "en" else "transcribe"

    logger.write(f"Loading Faster-Whisper model: {model_name} ({config['label']}, CPU int8, {config['cpu_threads']} threads)")
    model = WhisperModel(
        model_name,
        device="cpu",
        compute_type="int8",
        cpu_threads=config["cpu_threads"],
        num_workers=1,
        download_root=str(model_cache),
    )

    logger.write(f"Starting speech recognition. Task={task}, source={source or 'auto'}, target={target}")
    started = time.time()
    last_report = 0.0
    cues = []

    segments, info = model.transcribe(
        str(audio_path),
        language=source or None,
        task=task,
        beam_size=config["beam_size"],
        best_of=1,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500},
        condition_on_previous_text=False,
    )

    detected = getattr(info, "language", "") or source or "auto"
    for segment in segments:
        cues.append(Cue(float(segment.start), float(segment.end), segment.text.strip()))
        now = time.time()
        if now - last_report >= 5 or segment.end >= duration - 1:
            done = min(duration, float(segment.end))
            elapsed = max(0.1, now - started)
            speed = done / elapsed
            eta = (duration - done) / speed if speed > 0 else 0
            pct = min(99.0, (done / duration) * 100.0) if duration > 0 else 0.0
            logger.write(f"Speech {pct:5.1f}% | video {fmt_time(done)}/{fmt_time(duration)} | ETA {fmt_time(eta)}")
            last_report = now

    if not cues:
        raise RuntimeError("No speech segments were detected.")

    logger.write(f"Detected language: {detected}. Speech pass produced {len(cues)} subtitle cues.")
    return cues, normalize_lang(detected)


def translate_texts(cues, source: str, target: str, logger: Logger):
    source = normalize_lang(source) or "auto"
    target = normalize_lang(target)
    if not target or target == "en":
        return cues
    if source == target:
        logger.write("Target language matches detected source. Skipping translation.")
        return cues

    try:
        from deep_translator import GoogleTranslator
    except Exception as exc:
        raise RuntimeError(f"Translation package is not available: {exc}")

    google_src = "auto" if source in ("", "auto") else google_target(source)
    google_dst = google_target(target)
    logger.write(f"Translating subtitles: {google_src} -> {google_dst}")
    translator = GoogleTranslator(source=google_src, target=google_dst)
    translated = []
    total = len(cues)
    started = time.time()
    last_report = 0

    for index, cue in enumerate(cues, start=1):
        text = cue.text.strip()
        if not text:
            translated.append(Cue(cue.start, cue.end, ""))
            continue

        last_error = None
        for attempt in range(1, 4):
            try:
                out = translator.translate(text)
                translated.append(Cue(cue.start, cue.end, out or text))
                break
            except Exception as exc:
                last_error = exc
                time.sleep(1.5 * attempt)
        else:
            raise RuntimeError(
                f"Translation failed after retries. For non-English targets, internet access is required. Last error: {last_error}"
            )

        pct_int = int((index / total) * 100)
        if pct_int >= last_report + 10 or index == total:
            elapsed = max(0.1, time.time() - started)
            rate = index / elapsed
            eta = (total - index) / rate if rate > 0 else 0
            logger.write(f"Translate {pct_int:3d}% | {index}/{total} cues | ETA {fmt_time(eta)}")
            last_report = pct_int

    return translated


def escape_filter_path(path: Path) -> str:
    value = str(path.resolve()).replace("\\", "/")
    value = value.replace(":", "\\:")
    value = value.replace("'", "\\'")
    return value


def embed_subtitles(ffmpeg: str, ffprobe: str, video: Path, srt: Path, output: Path, target: str, logger: Logger) -> None:
    if final_video_is_valid(ffprobe, video, output, logger):
        logger.write("Valid subbed video already exists. Skipping embed.")
        return
    if output.exists():
        logger.write("Deleting invalid previous subbed output.")
        output.unlink()

    subtitle_filter = f"subtitles='{escape_filter_path(srt)}':force_style='FontName=Arial,FontSize=22,Outline=2,Shadow=1,MarginV=28'"
    args_copy_audio = [
        ffmpeg, "-hide_banner", "-y",
        "-i", str(video),
        "-map_metadata", "0", "-map_chapters", "0",
        "-vf", subtitle_filter,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-c:a", "copy",
        "-movflags", "+faststart",
        str(output),
    ]
    result = run_command(args_copy_audio, logger, "Burning visible subtitles into video", check=False)
    if result.returncode == 0 and final_video_is_valid(ffprobe, video, output, logger):
        return

    logger.write("Subtitle burn with audio copy failed. Retrying with AAC audio.")
    if output.exists():
        output.unlink()
    args_aac = [
        ffmpeg, "-hide_banner", "-y",
        "-i", str(video),
        "-map_metadata", "0", "-map_chapters", "0",
        "-vf", subtitle_filter,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-c:a", "aac", "-b:a", "160k",
        "-movflags", "+faststart",
        str(output),
    ]
    run_command(args_aac, logger, "Burning visible subtitles into video with AAC audio")
    if not final_video_is_valid(ffprobe, video, output, logger):
        raise RuntimeError("Subbed video failed final validation.")


def output_extension_for(video: Path) -> str:
    return ".mp4"


def main() -> int:
    parser = argparse.ArgumentParser(description="SubForge subtitle engine")
    parser.add_argument("--root", required=True)
    parser.add_argument("--video", required=True)
    parser.add_argument("--source", default="")
    parser.add_argument("--target", default="en")
    parser.add_argument("--mode", choices=MODE_CONFIG.keys(), default="balanced")
    parser.add_argument("--ffmpeg", required=True)
    parser.add_argument("--ffprobe", required=True)
    args = parser.parse_args()

    root = Path(args.root)
    source_video = Path(args.video)
    source = normalize_lang(args.source)
    target = normalize_lang(args.target or "en") or "en"
    mode = args.mode

    if not source_video.exists() or source_video.suffix.lower() not in SUPPORTED_VIDEO_EXTS:
        raise RuntimeError(f"Unsupported or missing video: {source_video}")

    to_sub = root / "To Sub"
    video_dir = root / "Video"
    srt_dir = root / "Subtitles srt"
    subbed_dir = root / "Subbed"
    runtime = root / ".subforge"
    logs = runtime / "logs"
    work_root = runtime / "work" / safe_stem(source_video.stem)
    models = runtime / "models"
    for folder in (to_sub, video_dir, srt_dir, subbed_dir, runtime, logs, work_root, models):
        folder.mkdir(parents=True, exist_ok=True)

    log_path = logs / f"{safe_stem(source_video.stem)}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
    logger = Logger(log_path)
    m35_brand, m35_creator = _m35_guard(root)

    logger.write("============================================================")
    logger.write(f"SubForge started. Brand: {m35_brand}. Creator: {m35_creator}")
    logger.write("Protected mark validated.")
    logger.write(f"Input video: {source_video}")
    logger.write(f"Source language: {source or 'auto'}")
    logger.write(f"Subtitle language: {target}")
    logger.write(f"Mode: {mode}")

    lock_dir = acquire_lock(work_root, logger)
    try:
        check_disk_space(root, source_video, logger)
        video = staged_video_copy(source_video, video_dir, logger)
        logger.write(f"Working video: {video}")
        duration = get_duration(args.ffprobe, video)
        stem = safe_stem(video.stem)
        lang_file = filename_lang(target)
        srt_path = srt_dir / f"{stem}.srt"
        meta_path = work_root / "subtitle_meta.json"
        output = subbed_dir / f"{stem}_subbed_{lang_file}{output_extension_for(video)}"

        srt_ready = srt_ready_for_target(srt_path, meta_path, target, logger, duration)
        final_ready = final_video_is_valid(args.ffprobe, video, output, logger)
        fast_subtitle_hint = srt_ready
        if not fast_subtitle_hint:
            try:
                fast_subtitle_hint = any(
                    srt_matches_video(candidate, duration, logger, "Estimate subtitle candidate")
                    for candidate in local_subtitle_candidates(video, srt_dir, to_sub, target)
                )
            except Exception:
                fast_subtitle_hint = False
        if not fast_subtitle_hint:
            try:
                fast_subtitle_hint = bool(subtitle_streams(args.ffprobe, video))
            except Exception:
                fast_subtitle_hint = False
        estimate = estimate_seconds(duration, mode, target, fast_subtitle_hint, final_ready)
        logger.write(f"Duration: {fmt_time(duration)}")
        logger.write(f"Estimated remaining time: {fmt_time(estimate)}")
        logger.write(f"SRT output: {srt_path}")
        logger.write(f"Subbed output: {output}")

        if final_ready:
            logger.write("Everything is already done. Nothing to rebuild.")
            return 0

        if not srt_ready:
            logger.write("Subtitle discovery order: local files -> embedded tracks -> platform URL subtitles -> safe online databases -> AI audio-to-text.")
            found_existing = (
                try_reuse_local_subtitle(args.ffmpeg, video, srt_dir, to_sub, srt_path, meta_path, target, duration, logger)
                or try_extract_embedded_subtitle(args.ffmpeg, args.ffprobe, video, srt_path, meta_path, target, logger)
                or try_download_platform_subtitle(args.ffmpeg, args.ffprobe, root, video, srt_path, meta_path, target, duration, work_root, logger)
                or try_download_online_subtitle(video, srt_path, meta_path, target, duration, work_root, logger)
            )
            if not found_existing:
                ai_estimate = max(30.0, duration * MODE_CONFIG[mode]["factor"])
                logger.write(f"No trustworthy subtitle found. AI generation estimate: {fmt_time(ai_estimate)}.")
                if not confirm_ai_generation(ai_estimate, logger):
                    raise RuntimeError("AI subtitle generation cancelled.")
                logger.write("Creating subtitles from audio.")
                wav_path = work_root / "audio_16k.wav"
                extract_audio(args.ffmpeg, video, wav_path, logger)
                cues, detected = transcribe_or_translate(wav_path, duration, source, target, mode, models, logger)
                if target != "en":
                    cues = translate_texts(cues, detected, target, logger)
                write_srt(cues, srt_path)
                write_srt_meta(meta_path, video, target, "ai-audio-to-text")
                if not srt_matches_video(srt_path, duration, logger, "Generated SRT"):
                    raise RuntimeError("Generated SRT did not pass validation.")
                logger.write("SRT created and validated.")
        else:
            logger.write("Valid SRT already exists. Reusing it.")

        embed_subtitles(args.ffmpeg, args.ffprobe, video, srt_path, output, target, logger)
        logger.write("Subbed video created and validated.")
        logger.write("DONE")
        return 0
    finally:
        release_lock(lock_dir)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nInterrupted. Rerun Start_SubForge.bat to resume.", flush=True)
        raise SystemExit(130)
    except Exception as exc:
        print(f"\nERROR: {exc}", flush=True)
        raise SystemExit(1)
