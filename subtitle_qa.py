#!/usr/bin/env python3
"""Subtitle accessibility QA checker (SRT / WebVTT), zero dependencies.

Checks reading speed (CPS), line length/count, display duration, gaps
between cues, speaker identification (SDH mode), sound-effect notation,
timecode order/overlap, and empty cues.

Profiles encode publicly known delivery criteria (e.g. Netflix timed-text
style guides: 20 CPS adult / 17 CPS children for English, 42 characters
per line, minimum duration 5/6 s, maximum 7 s; BBC subtitle guidelines:
shorter lines, conservative reading speed). These values change over
time and vary by language and content type: always verify against the
official, current delivery specification before submitting.
공식 규격 대조 필요 — 프로파일 수치는 공개 자료 기준이며 납품 전
최신 공식 규격과 대조해야 합니다.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from dataclasses import dataclass, field

# ---------------------------------------------------------------- profiles

@dataclass(frozen=True)
class Profile:
    name: str
    cps: float                 # max characters per second
    max_line_chars: int        # max characters per line
    max_lines: int = 2
    min_duration: float = 5 / 6
    max_duration: float = 7.0
    min_gap: float = 0.08      # ~2 frames at 24/25 fps
    note: str = ""


PROFILES = {
    "netflix-en": Profile("netflix-en", cps=20, max_line_chars=42,
                          note="Netflix English adult (public style guide)"),
    "netflix-en-children": Profile("netflix-en-children", cps=17, max_line_chars=42,
                                   note="Netflix English children (public style guide)"),
    "netflix-ko": Profile("netflix-ko", cps=12, max_line_chars=16,
                          note="Netflix Korean adult (public style guide)"),
    "bbc": Profile("bbc", cps=17, max_line_chars=37,
                   note="BBC subtitle guidelines, conservative reading speed"),
    "generic": Profile("generic", cps=20, max_line_chars=42,
                       note="Generic streaming delivery defaults"),
}

# ------------------------------------------------------------------- model

@dataclass
class Cue:
    index: int
    start: float
    end: float
    lines: list[str]
    identifier: str = ""
    settings: str = ""

    @property
    def duration(self) -> float:
        return self.end - self.start

    @property
    def text(self) -> str:
        return "\n".join(self.lines)

    @property
    def visible_lines(self) -> list[str]:
        return [visible_text(l) for l in self.lines]

    @property
    def visible(self) -> str:
        return " ".join(l for l in self.visible_lines if l)

    @property
    def char_count(self) -> int:
        # CPS convention: visible characters including spaces/punctuation,
        # excluding markup tags and line breaks.
        return len(self.visible)

    @property
    def cps(self) -> float:
        return self.char_count / self.duration if self.duration > 0 else float("inf")


@dataclass
class Issue:
    cue: int
    severity: str  # "error" | "warning"
    code: str
    message: str

    def as_dict(self) -> dict:
        return {"cue": self.cue, "severity": self.severity,
                "code": self.code, "message": self.message}


TAG_RE = re.compile(r"<[^>]+>")
VOICE_RE = re.compile(r"<v(?:\.[^\s>]+)?\s+([^>]+)>")
SPEAKER_LABEL_RE = re.compile(r"^\s*(?:\[[^\]]{1,30}\]|[\w .'-]{1,30}:)\s*")
SOUND_CUE_RE = re.compile(r"\[[^\]]*\]|\([^)]*\)")


def visible_text(line: str) -> str:
    return html.unescape(TAG_RE.sub("", line)).strip()


def has_speaker_id(cue: Cue) -> bool:
    if VOICE_RE.search(cue.text):
        return True
    for line in cue.visible_lines:
        stripped = line.lstrip("-–— ").strip()
        if SPEAKER_LABEL_RE.match(stripped) and not stripped.startswith("["):
            return True
        # [NAME] label counts only when followed by dialogue text
        m = re.match(r"^\[([^\]]+)\]\s*\S", stripped)
        if m and m.group(1).isupper():
            return True
    return False


# ----------------------------------------------------------------- parsing

TS_RE = re.compile(
    r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})")


def parse_timestamp(value: str) -> float:
    m = TS_RE.fullmatch(value.strip())
    if not m:
        raise ValueError(f"bad timestamp: {value!r}")
    h, mnt, s, ms = m.groups()
    return int(h or 0) * 3600 + int(mnt) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000


def format_timestamp(seconds: float, vtt: bool = False) -> str:
    seconds = max(0.0, seconds)
    ms = int(round(seconds * 1000))
    h, rem = divmod(ms, 3_600_000)
    mnt, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    sep = "." if vtt else ","
    return f"{h:02d}:{mnt:02d}:{s:02d}{sep}{ms:03d}"


TIMING_RE = re.compile(
    r"(\S+)\s+-->\s+(\S+)(?:\s+(.*))?$")


def parse_subtitles(content: str) -> tuple[list[Cue], str]:
    """Return (cues, format) where format is 'srt' or 'vtt'."""
    content = content.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    fmt = "vtt" if content.lstrip().startswith("WEBVTT") else "srt"
    cues: list[Cue] = []
    blocks = re.split(r"\n\s*\n", content.strip())
    for block in blocks:
        lines = [l for l in block.split("\n")]
        if not lines:
            continue
        if fmt == "vtt" and lines[0].startswith(("WEBVTT", "NOTE", "STYLE", "REGION")):
            # header block may still contain nothing else
            if not any("-->" in l for l in lines):
                continue
            lines = [l for l in lines if not l.startswith("WEBVTT")]
        timing_at = next((i for i, l in enumerate(lines) if "-->" in l), None)
        if timing_at is None:
            continue
        m = TIMING_RE.match(lines[timing_at].strip())
        if not m:
            continue
        identifier = ""
        if timing_at > 0:
            candidate = lines[timing_at - 1].strip()
            if not candidate.isdigit():
                identifier = candidate
        cues.append(Cue(
            index=len(cues) + 1,
            start=parse_timestamp(m.group(1)),
            end=parse_timestamp(m.group(2)),
            lines=lines[timing_at + 1:],
            identifier=identifier,
            settings=(m.group(3) or "").strip(),
        ))
    return cues, fmt


def render_subtitles(cues: list[Cue], fmt: str = "srt") -> str:
    out: list[str] = []
    if fmt == "vtt":
        out.append("WEBVTT\n")
    for i, cue in enumerate(cues, 1):
        if fmt == "srt":
            out.append(str(i))
        elif cue.identifier:
            out.append(cue.identifier)
        timing = (f"{format_timestamp(cue.start, fmt == 'vtt')} --> "
                  f"{format_timestamp(cue.end, fmt == 'vtt')}")
        if cue.settings:
            timing += f" {cue.settings}"
        out.append(timing)
        out.extend(cue.lines)
        out.append("")
    return "\n".join(out).rstrip() + "\n"


# ------------------------------------------------------------------ checks

def check_cues(cues: list[Cue], profile: Profile, sdh: bool = False) -> list[Issue]:
    issues: list[Issue] = []

    def add(cue: Cue, severity: str, code: str, message: str) -> None:
        issues.append(Issue(cue.index, severity, code, message))

    for i, cue in enumerate(cues):
        visible = cue.visible_lines
        non_empty = [l for l in visible if l]

        if cue.end <= cue.start:
            add(cue, "error", "timecode-reversed",
                f"종료 시각이 시작보다 빠르거나 같음 ({format_timestamp(cue.start)} --> {format_timestamp(cue.end)})")
        if not non_empty:
            add(cue, "error", "empty-cue", "빈 자막 (표시할 텍스트 없음)")
            continue

        if cue.duration > 0:
            if cue.duration < profile.min_duration:
                add(cue, "error", "duration-too-short",
                    f"표시 시간 {cue.duration:.2f}초 < 최소 {profile.min_duration:.2f}초")
            if cue.duration > profile.max_duration:
                add(cue, "warning", "duration-too-long",
                    f"표시 시간 {cue.duration:.2f}초 > 최대 {profile.max_duration:.0f}초")
            if cue.cps > profile.cps:
                add(cue, "error", "cps-too-high",
                    f"읽기 속도 {cue.cps:.1f} CPS > 기준 {profile.cps:g} CPS "
                    f"({cue.char_count}자 / {cue.duration:.2f}초)")

        if len(non_empty) > profile.max_lines:
            add(cue, "error", "too-many-lines",
                f"{len(non_empty)}줄 > 최대 {profile.max_lines}줄")
        for line in non_empty:
            if len(line) > profile.max_line_chars:
                add(cue, "error", "line-too-long",
                    f"줄 길이 {len(line)}자 > 기준 {profile.max_line_chars}자: {line[:40]}…")

        # sound-effect notation [음악] etc.
        for line in non_empty:
            if line.count("[") != line.count("]"):
                add(cue, "error", "sound-cue-unbalanced",
                    f"청각 정보 표기 대괄호 짝이 맞지 않음: {line}")
            if "[]" in line.replace(" ", ""):
                add(cue, "error", "sound-cue-empty", "빈 청각 정보 표기 []")
            for m in re.finditer(r"\(([^)]{1,40})\)", line):
                # parenthesised sound cue instead of [brackets]
                if re.search(r"[가-힣a-zA-Z]", m.group(1)) and len(line) < 60:
                    add(cue, "warning", "sound-cue-parentheses",
                        f"청각 정보는 괄호가 아닌 대괄호 표기 권장: ({m.group(1)}) → [{m.group(1)}]")
                    break

        # speaker identification (SDH): multi-speaker cue without labels
        dialogue_lines = [l for l in non_empty if l.lstrip().startswith(("-", "–"))]
        if sdh and len(dialogue_lines) >= 2 and not has_speaker_id(cue):
            add(cue, "warning", "speaker-missing",
                "복수 화자 자막인데 화자 구분 표기([이름] 또는 이름:) 없음")
        if sdh and len(non_empty) == 1 and non_empty[0].startswith("-") \
                and not has_speaker_id(cue):
            add(cue, "warning", "speaker-missing",
                "대화 자막인데 화자 구분 표기 없음 (SDH)")

        if i > 0:
            prev = cues[i - 1]
            if cue.start < prev.start:
                add(cue, "error", "timecode-out-of-order",
                    f"시작 시각이 이전 자막보다 빠름 ({format_timestamp(cue.start)} < {format_timestamp(prev.start)})")
            elif cue.start < prev.end:
                add(cue, "error", "overlap",
                    f"이전 자막과 {(prev.end - cue.start) * 1000:.0f}ms 겹침")
            elif cue.start - prev.end < profile.min_gap:
                add(cue, "warning", "gap-too-small",
                    f"자막 간 간격 {(cue.start - prev.end) * 1000:.0f}ms < 최소 {profile.min_gap * 1000:.0f}ms")

    return issues


# ------------------------------------------------------------------ report

def render_report(cues: list[Cue], issues: list[Issue], profile: Profile,
                  source: str = "") -> str:
    errors = [i for i in issues if i.severity == "error"]
    warnings = [i for i in issues if i.severity == "warning"]
    lines = [
        "# 자막 접근성 QA 리포트",
        "",
        f"- 파일: `{source}`" if source else "- 파일: (stdin)",
        f"- 프로파일: `{profile.name}` — CPS ≤ {profile.cps:g}, "
        f"줄당 ≤ {profile.max_line_chars}자, 최대 {profile.max_lines}줄, "
        f"표시 {profile.min_duration:.2f}–{profile.max_duration:.0f}초",
        f"- 자막 수: {len(cues)} / 오류 {len(errors)}건 / 경고 {len(warnings)}건",
        "",
        "> 프로파일 수치는 공개된 Netflix/BBC 규격 기준입니다. "
        "납품 전 최신 공식 규격과 대조하세요. (Verify against the official "
        "delivery specification.)",
        "",
    ]
    if not issues:
        lines.append("발견된 문제가 없습니다. ✅")
    else:
        lines += ["| 자막 | 심각도 | 코드 | 내용 |", "|---|---|---|---|"]
        for issue in issues:
            mark = "❌" if issue.severity == "error" else "⚠️"
            msg = issue.message.replace("|", "\\|")
            lines.append(f"| #{issue.cue} | {mark} {issue.severity} | `{issue.code}` | {msg} |")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Subtitle accessibility QA checker for SRT/WebVTT files.")
    parser.add_argument("file", help="SRT or VTT file ('-' for stdin)")
    parser.add_argument("--profile", default="netflix-en", choices=sorted(PROFILES))
    parser.add_argument("--sdh", action="store_true",
                        help="enable SDH checks (speaker identification)")
    parser.add_argument("--format", default="md", choices=["md", "json"])
    parser.add_argument("--fail-on", default="error",
                        choices=["error", "warning", "never"])
    args = parser.parse_args(argv)

    try:
        content = sys.stdin.read() if args.file == "-" else \
            open(args.file, encoding="utf-8-sig").read()
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    try:
        cues, _fmt = parse_subtitles(content)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if not cues:
        print("error: no cues found", file=sys.stderr)
        return 2

    profile = PROFILES[args.profile]
    issues = check_cues(cues, profile, sdh=args.sdh)

    if args.format == "json":
        print(json.dumps({
            "file": args.file, "profile": profile.name, "cues": len(cues),
            "errors": sum(1 for i in issues if i.severity == "error"),
            "warnings": sum(1 for i in issues if i.severity == "warning"),
            "issues": [i.as_dict() for i in issues],
        }, ensure_ascii=False, indent=2))
    else:
        print(render_report(cues, issues, profile, args.file))

    if args.fail_on == "never":
        return 0
    severities = {"error"} if args.fail_on == "error" else {"error", "warning"}
    return 1 if any(i.severity in severities for i in issues) else 0


if __name__ == "__main__":
    raise SystemExit(main())
