# Scriptovideo verification checklist

This is the tracked acceptance checklist for quality, intelligence, performance and reliability. A category is complete only after every case in that category has passing evidence. A mocked unit test can verify application logic, but does not count as an end-to-end video-quality result.

**Current status: 0/8 categories verified (0%).** There are 64 planned core cases. Case statuses below distinguish unit evidence from real render evidence.

## Status key

- `[ ] Not run` — no evidence recorded.
- `[~] Partial` — some behavior was checked, but the expected result needs broader or end-to-end verification.
- `[x] Verified` — the expected result was checked and evidence is recorded below.

## Script understanding — 10 cases

| ID | Test | Expected result | Status |
| --- | --- | --- | --- |
| S01 | Plain English story | Correct scenes and narration | [ ] Not run |
| S02 | Multi-character dialogue | Correct speaker assignments | [x] Pydantic storyboard test preserved both RAVI and PRIYA speaker assignments |
| S03 | Hindi story | Correct characters and scenes | [ ] Not run |
| S04 | Hinglish story | Both languages interpreted | [ ] Not run |
| S05 | Marathi story | Correct language identification | [ ] Not run |
| S06 | Pronouns such as he, she and they | Correct character references | [ ] Not run |
| S07 | Screenplay directions | Correct actions | [ ] Not run |
| S08 | Poem and nursery rhyme | Correct verses and timing | [ ] Not run |
| S09 | Characters changing locations | Correct scene transitions | [ ] Not run |
| S10 | Ambiguous or incomplete script | Useful warnings and editable preview | [ ] Not run |

**Metrics:** Character identification accuracy, speaker accuracy, scene detection accuracy and action recognition accuracy. Record expected and actual labels per script before calculating accuracy.

## Character consistency — 8 cases

| ID | Test | Expected result | Status |
| --- | --- | --- | --- |
| C01 | Same character across 10 scenes | Consistent appearance | [ ] Not run |
| C02 | Multiple boys with different names | Visually distinguishable characters | [ ] Not run |
| C03 | Child and adult together | Appropriate height and proportions | [ ] Not run |
| C04 | Character changing clothes | Changes only when specified | [ ] Not run |
| C05 | Character disappearing and returning | Original appearance restored | [ ] Not run |
| C06 | Character with glasses or accessories | Accessories remain consistent | [ ] Not run |
| C07 | Seven characters in one scene | No unintended overlap or missing speakers | [ ] Not run |
| C08 | Manual character customization | User selections persist | [ ] Not run |

**Metric:** Count unintended appearance changes per video. Target: zero.

## Animation and staging — 10 cases

| ID | Action | Expected result | Status |
| --- | --- | --- | --- |
| A01 | Walking | Smooth movement without foot sliding | [ ] Not run |
| A02 | Running | Appropriate speed and movement | [ ] Not run |
| A03 | Sitting | Correct alignment with chair | [ ] Not run |
| A04 | Sleeping | Correct bed position and blanket coverage | [ ] Not run |
| A05 | Waking up | Natural transition from sleeping | [ ] Not run |
| A06 | Holding a book | Book remains attached to the hand | [ ] Not run |
| A07 | Two characters interacting | Correct proximity and orientation | [ ] Not run |
| A08 | Speaking | Mouth movement synchronized with audio | [ ] Not run |
| A09 | Facial expressions | Emotion matches context | [ ] Not run |
| A10 | Entering and exiting | Correct direction and scene continuity | [ ] Not run |

Review animation at normal speed and inspect individual frames wherever problems appear.

## Voice and audio — 8 cases

| ID | Test | Expected result | Status |
| --- | --- | --- | --- |
| V01 | Male and female characters | Appropriate voices | [ ] Not run |
| V02 | Multiple characters | Distinguishable, consistent voices | [ ] Not run |
| V03 | Indian names | Acceptable pronunciation | [ ] Not run |
| V04 | Hindi and Hinglish | Natural speech | [ ] Not run |
| V05 | Background music | Dialogue remains clearly audible | [ ] Not run |
| V06 | Sound effects | Synchronized with actions | [ ] Not run |
| V07 | Subtitles | Correct text and timing | [ ] Not run |
| V08 | TTS service unavailable | Controlled failure or fallback | [ ] Not run |

Measure subtitle timing errors, audio clipping, successful voice generation and pronunciation quality.

## Background generation — 6 cases

| ID | Test | Expected result | Status |
| --- | --- | --- | --- |
| B01 | Classroom, home, office and park | Correct environment | [ ] Not run |
| B02 | Returning to a previous location | Consistent background | [ ] Not run |
| B03 | Day and night scenes | Appropriate lighting | [ ] Not run |
| B04 | AI service unavailable | Built-in background fallback | [ ] Not run |
| B05 | Characters interacting with furniture | Correct positions relative to objects | [ ] Not run |
| B06 | Different video aspect ratios | No unintended cropping | [ ] Not run |

## Video rendering and performance — 8 cases

| ID | Test | Status |
| --- | --- | --- |
| R01 | 30-second video at 720p | [ ] Not run |
| R02 | 1-minute video at 1080p | [ ] Not run |
| R03 | 5-minute cartoon | [ ] Not run |
| R04 | 10-minute cartoon | [ ] Not run |
| R05 | Vertical video for Shorts | [ ] Not run |
| R06 | Square slides video | [ ] Not run |
| R07 | Multiple submitted rendering jobs | [~] Queue capacity and unique output behavior have unit coverage; concurrent real renders not run |
| R08 | Re-render after changing one scene | [ ] Not run |

For each render, record total rendering time, peak RAM, CPU and GPU utilization where available, file size, output duration and resolution, audio/video synchronization, and outcome. Run each benchmark three times, report the median, and distinguish cold-cache from warm-cache runs.

### Benchmark run record

| Case | Cache | Run | Time | Peak RAM | CPU/GPU | Size | Duration/resolution | Sync | Outcome | Notes |
| --- | --- | ---: | ---: | ---: | --- | ---: | --- | --- | --- | --- |
|  |  | 1 |  |  |  |  |  |  |  |  |

## Reliability and recovery — 8 cases

| ID | Scenario | Expected result | Status |
| --- | --- | --- | --- |
| F01 | Internet disconnects during generation | Clear error and recovery | [ ] Not run |
| F02 | FFmpeg is missing | Startup diagnostics identify it | [x] Verified diagnostics reported missing FFmpeg and FFprobe with both removed from `PATH` |
| F03 | Application crashes during rendering | No corrupt video published | [~] Unit checks cover failed-render cleanup; no process-crash render run |
| F04 | User cancels rendering | Workers and subprocesses stop | [~] Cancellation and cleanup logic have mocked unit coverage; real FFmpeg cancellation not run |
| F05 | Two videos submitted with identical names | Unique output files | [x] Unique output names verified with a mocked renderer in `test_app_jobs.py` |
| F06 | Application restarts during rendering | Job marked interrupted or recoverable | [x] SQLite startup recovery verified with a persisted running-job fixture in `test_app_jobs.py` |
| F07 | Invalid or empty script | Useful validation message | [x] Empty script POST returned HTTP 400 with `Script is empty` |
| F08 | Not included in the pasted checklist | Definition needed | [ ] Not specified |

## Interface and compatibility — 6 cases

The pasted checklist ended before these six test definitions. Add the exact cases and expected results before running or marking this category complete.

| ID | Test | Expected result | Status |
| --- | --- | --- | --- |
| I01 | Definition pending | Pending | [ ] Not specified |
| I02 | Definition pending | Pending | [ ] Not specified |
| I03 | Definition pending | Pending | [ ] Not specified |
| I04 | Definition pending | Pending | [ ] Not specified |
| I05 | Definition pending | Pending | [ ] Not specified |
| I06 | Definition pending | Pending | [ ] Not specified |

## Evidence recorded so far

- Python syntax check passed for `app.py`, `cartoon.py`, `script2video.py`, `translate.py` and `diagnostics.py`.
- Inline JavaScript syntax check passed with Node.js.
- `./install.sh` installed the hash-pinned lock into `.venv` and diagnostics passed.
- `./.venv/bin/python -m unittest discover -s tests -v`: 9 tests passed. The app job tests mock the renderer boundary and do not count as real video-quality evidence.
- The storyboard unit tests cover structured named dialogue and scene warnings; S02 has unit-level evidence, but the script-understanding category remains incomplete.
- `POST /cartoon/preview` returned HTTP 200 with one structured storyboard scene for a two-speaker script.
- App HTTP smoke checks returned 200 for `/` and `/videos`; an empty `/generate` request returned HTTP 400 with `Script is empty`.
- `bash -n install.sh run.sh` passed.
- `diagnostics.py` reported missing FFmpeg and FFprobe when `PATH` was masked; it found both normally. No video render benchmark has been run yet.

## Test environment record

| Date | OS | Python | FFmpeg | FFprobe | Dependencies | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| 2026-12-20 | Linux x86_64 | 3.14.4 | 8.0.1 | 8.0.1 | edge-tts 7.4.2, Pillow 13.0.0, NumPy 2.5.5 | Lock install, unit suite and app HTTP smoke checks passed; render benchmarks pending |
