# subtitle-qa — Subtitle Accessibility QA Checker

Zero-dependency Python tool that checks SRT/WebVTT subtitles against
delivery profiles before you submit: reading speed (CPS), line length
and count, display duration, gaps between cues, speaker identification
(SDH), sound-effect notation `[music]`, timecode order/overlap, and
empty cues. Markdown or JSON report, CI-friendly exit codes.

```bash
python3 subtitle_qa.py episode01.srt --profile netflix-en --sdh
python3 subtitle_qa.py episode01.ko.srt --profile netflix-ko
python3 subtitle_qa.py episode01.vtt --format json --fail-on warning
```

Profiles: `netflix-en` (20 CPS, 42 chars/line), `netflix-en-children`
(17 CPS), `netflix-ko` (12 CPS, 16 chars/line), `bbc`, `generic`.
Minimum duration 5/6 s, maximum 7 s, minimum gap ~2 frames.

> Profile values follow publicly known Netflix/BBC delivery criteria.
> They change over time and vary by language and content type — always
> verify against the current official specification before delivery.
> 프로파일 수치는 공개 자료 기준이며, 납품 전 최신 공식 규격과
> 대조가 필요합니다.

Exit codes: `0` clean, `1` issues at/above `--fail-on` level,
`2` usage/parse error.

Paid Pro (auto-fix: cue splitting, duration extension, gap adjustment,
diff report, multilingual profiles, delivery checklist) is available
separately — see the Gumroad listing.

**[Get Subtitle Accessibility QA Pro on Gumroad ($19)](https://fwanyo.gumroad.com/l/mlxnxr)**

---

## 한국어

SRT/WebVTT 자막을 납품 전에 검사하는 의존성 없는 Python 도구입니다.
읽기 속도(CPS), 줄 길이·줄 수, 표시 시간, 자막 간 간격, 화자 구분
(SDH), 청각 정보 표기 `[음악]`, 타임코드 역전·겹침, 빈 자막을
검사해 마크다운/JSON 리포트를 출력합니다. 종료 코드로 CI 연동이
가능합니다.

긴 자막 분할·표시 시간 연장·간격 조정 같은 자동 교정과 diff
리포트, 다국어 프로파일, 납품 체크리스트는 유료 Pro에서 제공합니다.

## License

MIT
