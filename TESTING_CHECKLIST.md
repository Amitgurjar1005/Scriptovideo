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
| S01 | Plain English story | Correct scenes and narration | [x] Storyboard test verified classroom scene, narrator text, and extracted actions |
| S02 | Multi-character dialogue | Correct speaker assignments | [x] Pydantic storyboard test preserved both RAVI and PRIYA speaker assignments |
| S03 | Hindi story | Correct characters and scenes | [x] Hindi test verified रवि, classroom, and pronoun-resolved go/read actions |
| S04 | Hinglish story | Both languages interpreted | [x] Hindi marker detection, mixed text preservation and actor-bound go/come actions pass |
| S05 | Marathi story | Correct language identification | [x] Marathi markers remain distinct from Hindi; classroom/home scenes and pronoun actions pass |
| S06 | Pronouns such as he, she and they | Correct character references | [x] He/she story actions resolved to Ravi/Priya in unit test |
| S07 | Screenplay directions | Correct actions | [x] INT heading and wave direction preserved in structured action |
| S08 | Poem and nursery rhyme | Correct verses and timing | [~] Two stanzas and nonzero fake-audio timeline verified; real TTS subtitle timing remains |
| S09 | Characters changing locations | Correct scene transitions | [x] Park then classroom prose produced two scenes in order |
| S10 | Ambiguous or incomplete script | Useful warnings and editable preview | [x] Browser showed the narrator warning and Edit this version copied the interpretation into the script editor |

**Metrics:** Character identification accuracy, speaker accuracy, scene detection accuracy and action recognition accuracy. Record expected and actual labels per script before calculating accuracy.

## Character consistency — 8 cases

| ID | Test | Expected result | Status |
| --- | --- | --- | --- |
| C01 | Same character across 10 scenes | Consistent appearance | [~] Same profile values checked across 10 parsed scenes; rendered-frame review remains |
| C02 | Multiple boys with different names | Visually distinguishable characters | [x] 720p preview frame shows three boys with distinct outfits and hair |
| C03 | Child and adult together | Appropriate height and proportions | [x] 720p preview frame shows child and adult character scales differentiated |
| C04 | Character changing clothes | Changes only when specified | [~] Explicit changes/reset and English/Hindi cues tested; colors persist across scenes without mutating identity; broader video review remains |
| C05 | Character disappearing and returning | Original appearance restored | [~] Shared profile identity checked across repeated scenes; rendered re-entry not reviewed |
| C06 | Character with glasses or accessories | Accessories remain consistent | [~] Glasses and hat fields survive profile creation; rendered output not reviewed |
| C07 | Seven characters in one scene | No unintended overlap or missing speakers | [x] 720p preview frame shows all seven visible with separate positions |
| C08 | Manual character customization | User selections persist | [x] Type and voice overrides persist through a second browser preview and are applied in the render plan |

**Metric:** Count unintended appearance changes per video. Target: zero.

## Animation and staging — 10 cases

| ID | Action | Expected result | Status |
| --- | --- | --- | --- |
| A01 | Walking | Smooth movement without foot sliding | [~] Staging state and rendered frame changes are verified; foot-sliding review pending |
| A02 | Running | Appropriate speed and movement | [~] Staging unit test verifies greater displacement than walking; render review pending |
| A03 | Sitting | Correct alignment with chair | [x] Staging places the character at the chair; reviewed 720p frame shows the character seated on the chair |
| A04 | Sleeping | Correct bed position and blanket coverage | [x] Reviewed 720p frame shows the character's head on the pillow and blanket covering the body |
| A05 | Waking up | Natural transition from sleeping | [x] Wake state exits sleep; reviewed 720p mid-transition frame shows the character sitting up from the bed |
| A06 | Holding a book | Book remains attached to the hand | [x] Staging state retains the book and a reviewed 720p frame shows a colored cover and pages held against the hand |
| A07 | Two characters interacting | Correct proximity and orientation | [~] CPU3D heads turn toward live actor positions; rendered approach and explicit object transfer tested; full-body orientation and exact hand contact remain limited |
| A08 | Speaking | Mouth movement synchronized with audio | [~] Real Hindi speech supplies word-timed shape hints with measured amplitude gating; phoneme-level alignment/listening review remains |
| A09 | Facial expressions | Emotion matches context | [~] CPU3D sprites for six emotions were compared; full-frame happy/surprised render integration differs as expected; full video timing/context review remains |
| A10 | Entering and exiting | Correct direction and scene continuity | [x] Reviewed 720p frames show entry from the doorway and exit moving back to the doorway before disappearing |

Review animation at normal speed and inspect individual frames wherever problems appear.

## Voice and audio — 8 cases

| ID | Test | Expected result | Status |
| --- | --- | --- | --- |
| V01 | Male and female characters | Appropriate voices | [~] Mocked voice inventory assigns male/female pools; live voice recording and listening review remain |
| V02 | Multiple characters | Distinguishable, consistent voices | [~] Reused male voice receives distinct pitch settings in a unit test; live listening review remains |
| V03 | Indian names | Acceptable pronunciation | [ ] Not run |
| V04 | Hindi and Hinglish | Natural speech | [~] Hindi translation preserves stage tags and applies speaker gender; live Hinglish TTS quality remains |
| V05 | Background music | Dialogue remains clearly audible | [ ] Not run |
| V06 | Sound effects | Synchronized with actions | [ ] Not run |
| V07 | Subtitles | Correct text and timing | [~] SRT unit check verifies speaker text and timestamp bounds; live subtitle/audio alignment review remains |
| V08 | TTS service unavailable | Controlled failure or fallback | [x] Mocked offline TTS produces a clear error with recovery guidance |

Measure subtitle timing errors, audio clipping, successful voice generation and pronunciation quality.

## Background generation — 6 cases

| ID | Test | Expected result | Status |
| --- | --- | --- | --- |
| B01 | Classroom, home, office and park | Correct environment | [~] Drawn classroom and park render at requested size; home and office scene review remains |
| B02 | Returning to a previous location | Consistent background | [ ] Not run |
| B03 | Day and night scenes | Appropriate lighting | [ ] Not run |
| B04 | AI service unavailable | Built-in background fallback | [x] Mocked AI failure returns the built-in classroom background at the requested size |
| B05 | Characters interacting with furniture | Correct positions relative to objects | [ ] Not run |
| B06 | Different video aspect ratios | No unintended cropping | [~] Built-in park renders at landscape and vertical sizes; AI crop composition still needs visual review |

## Video rendering and performance — 8 cases

| ID | Test | Status |
| --- | --- | --- |
| R01 | 30-second video at 720p | [x] Three cold and three warm renders completed at 31.96 seconds; medians recorded in the benchmark table below |
| R02 | 1-minute video at 1080p | [x] Three cold and three warm renders completed at 64.42 seconds; medians recorded below |
| R03 | 5-minute cartoon | [ ] Not run |
| R04 | 10-minute cartoon | [ ] Not run |
| R05 | Vertical video for Shorts | [x] Three cold and three warm 1080×1920 renders completed at 64.42 seconds; medians recorded below |
| R06 | Square slides video | [ ] Not run |
| R07 | Multiple submitted rendering jobs | [~] Queue capacity and unique output behavior have unit coverage; concurrent real renders not run |
| R08 | Re-render after changing one scene | [ ] Not run |

For each render, record total rendering time, peak RAM, CPU and GPU utilization where available, file size, output duration and resolution, audio/video synchronization, and outcome. Run each benchmark three times, report the median, and distinguish cold-cache from warm-cache runs.

### Benchmark run record

| Case | Cache | Run | Time | Peak RAM | CPU/GPU | Size | Duration/resolution | Sync | Outcome | Notes |
| --- | --- | ---: | ---: | ---: | --- | ---: | --- | --- | --- | --- |
| P01 | cold | 1 | 18.47 s | 574.1 MB | 19.08 s CPU | 1,120,670 B | 31.96 s / 1280×720 | 8.3 ms | Passed | Live TTS, built-in park, SRT |
| P01 | cold | 2 | 56.71 s | 572.3 MB | 18.65 s CPU | 1,118,829 B | 31.96 s / 1280×720 | 8.3 ms | Passed | Live TTS/network variance |
| P01 | cold | 3 | 13.47 s | 583.1 MB | 18.15 s CPU | 1,118,663 B | 31.96 s / 1280×720 | 8.3 ms | Passed | Live TTS, built-in park, SRT |
| P01 | warm | 1 | 7.86 s | 555.8 MB | 17.91 s CPU | 1,120,232 B | 31.96 s / 1280×720 | 8.3 ms | Passed | Isolated cache primed before runs |
| P01 | warm | 2 | 8.45 s | 553.9 MB | 18.09 s CPU | 1,120,232 B | 31.96 s / 1280×720 | 8.3 ms | Passed | Isolated cache primed before runs |
| P01 | warm | 3 | 8.08 s | 574.6 MB | 18.05 s CPU | 1,120,232 B | 31.96 s / 1280×720 | 8.3 ms | Passed | Isolated cache primed before runs |
| P02 | cold | 1 | 61.88 s | 1,217.8 MB | 66.13 s CPU | 2,104,683 B | 64.42 s / 1920×1080 | 4.7 ms | Passed | Live TTS, classroom drawing, SRT |
| P02 | cold | 2 | 35.60 s | 1,172.3 MB | 66.34 s CPU | 2,112,325 B | 64.42 s / 1920×1080 | 4.7 ms | Passed | Live TTS/network variance |
| P02 | cold | 3 | 42.64 s | 1,225.6 MB | 66.28 s CPU | 2,108,435 B | 64.42 s / 1920×1080 | 4.7 ms | Passed | Live TTS, classroom drawing, SRT |
| P02 | warm | 1 | 22.35 s | 1,183.4 MB | 65.43 s CPU | 2,108,941 B | 64.42 s / 1920×1080 | 4.7 ms | Passed | Cache primed before measured runs |
| P02 | warm | 2 | 19.61 s | 1,155.6 MB | 64.55 s CPU | 2,108,941 B | 64.42 s / 1920×1080 | 4.7 ms | Passed | Cache primed before measured runs |
| P02 | warm | 3 | 20.04 s | 1,138.2 MB | 65.98 s CPU | 2,108,941 B | 64.42 s / 1920×1080 | 4.7 ms | Passed | Cache primed before measured runs |
| P05 | cold | 1 | 34.77 s | 1,236.1 MB | 70.04 s CPU | 2,311,189 B | 64.42 s / 1080×1920 | 4.7 ms | Passed | Vertical, live TTS, SRT |
| P05 | cold | 2 | 34.35 s | 1,227.0 MB | 70.94 s CPU | 2,308,254 B | 64.42 s / 1080×1920 | 4.7 ms | Passed | Vertical, live TTS, SRT |
| P05 | cold | 3 | 32.79 s | 1,178.2 MB | 68.37 s CPU | 2,307,511 B | 64.42 s / 1080×1920 | 4.7 ms | Passed | Vertical, live TTS, SRT |
| P05 | warm | 1 | 23.13 s | 1,199.6 MB | 67.77 s CPU | 2,311,941 B | 64.42 s / 1080×1920 | 4.7 ms | Passed | Cache primed before measured runs |
| P05 | warm | 2 | 24.26 s | 1,178.4 MB | 70.30 s CPU | 2,311,941 B | 64.42 s / 1080×1920 | 4.7 ms | Passed | Cache primed before measured runs |
| P05 | warm | 3 | 27.09 s | 1,250.3 MB | 71.58 s CPU | 2,311,941 B | 64.42 s / 1080×1920 | 4.7 ms | Passed | Cache primed before measured runs |

P01 medians: cold render 18.47 s and 574.1 MB peak RSS; warm render 8.08 s and 555.8 MB peak RSS. Warm runs were 56.2% faster than cold runs on this machine. TTS network variance made cold runs range from 13.47 to 56.71 s; this is not a main-vs-gpt-work comparison.
P02 medians: cold render 42.64 s and 1,217.8 MB peak RSS; warm render 20.04 s and 1,155.6 MB peak RSS. Warm runs were 53.0% faster than cold runs. Both cases completed with SRT output and audio/video duration differences below 10 ms.
P05 medians: cold render 34.35 s and 1,227.0 MB peak RSS; warm render 24.26 s and 1,199.6 MB peak RSS. Warm runs were 29.3% faster than cold runs. All three formats completed with SRT and audio/video duration differences below 10 ms.

Phase 7 synthetic renderer lookup check: 2,500 same-scene segments and 2,500 lookup times, three runs. Median segment lookup time fell from 0.3932 s before indexing to 0.001658 s after indexing (about 237× for this isolated lookup). This is not an end-to-end render speedup measurement.

## Reliability and recovery — 8 cases

| ID | Scenario | Expected result | Status |
| --- | --- | --- | --- |
| F01 | Internet disconnects during generation | Clear error and recovery | [ ] Not run |
| F02 | FFmpeg is missing | Startup diagnostics identify it | [x] Verified diagnostics reported missing FFmpeg and FFprobe with both removed from `PATH` |
| F03 | Application crashes during rendering | No corrupt video published | [~] Unit checks cover failed-render cleanup; no process-crash render run |
| F04 | User cancels rendering | Workers and subprocesses stop | [x] Browser cancellation during frame 24 of a 768-frame render reached `Cancelled`; no new MP4/SRT was published |
| F05 | Two videos submitted with identical names | Unique output files | [x] Unique output names verified with a mocked renderer in `test_app_jobs.py` |
| F06 | Application restarts during rendering | Job marked interrupted or recoverable | [x] SQLite startup recovery verified with a persisted running-job fixture in `test_app_jobs.py` |
| F07 | Invalid or empty script | Useful validation message | [x] Empty script POST returned HTTP 400 with `Script is empty` |
| F08 | Corrupted uploaded image or audio | Safe rejection | [x] Invalid image bytes and failed FFprobe audio results are rejected; audio temp file cleanup is verified |

### Expanded reliability suite

These 15 additional scenarios come from the attached benchmark plan and do not change the 64-case core count.

| ID | Scenario | Expected behavior | Status |
| --- | --- | --- | --- |
| R01 | Submit two videos with the same name simultaneously | Both get unique filenames | [~] Unique names tested sequentially with a mocked renderer |
| R02 | Submit five rendering jobs | Queue handles load without crashing | [~] Queue is bounded; real five-job endpoint test pending |
| R03 | Cancel an active render | Resources release safely | [~] Cancellation path unit tested; live FFmpeg cancel pending |
| R04 | Restart during rendering | Job is recovered or marked interrupted | [x] Persisted running job becomes an interrupted error |
| R05 | Disconnect internet during TTS | Clear error or supported fallback | [ ] Not run |
| R06 | AI background service unavailable | Built-in background is used | [ ] Not run |
| R07 | FFmpeg failure | Error reported and partial output removed | [~] Failed renderer boundary tested; live FFmpeg failure pending |
| R08 | Empty script | Proper validation message | [x] HTTP 400 with `Script is empty` |
| R09 | Invalid image upload | File is rejected safely | [x] Corrupt image and audio checks reject input |
| R10 | Translation quota exceeded | Clear recovery behavior | [ ] Not run |
| R11 | Insufficient disk space | Controlled failure | [ ] Not run |
| R12 | Generate/delete repeated videos | No uncontrolled resource accumulation | [ ] Not run |
| R13 | Two jobs write translation cache | Cache remains valid | [x] 32 concurrent cache saves leave valid JSON |
| R14 | Reload browser during rendering | Job progress remains accessible | [x] Browser reload restored stage/progress and the Cancel control from the saved job ID using an isolated running-job fixture |
| R15 | Request nonexistent subtitle | Appropriate response | [x] Missing subtitle request returned HTTP 404 |

**Target:** All 15 pass before Phase 9 release readiness.

### Additional performance scenarios

| ID | Resolution | Duration/scenario | Status |
| --- | --- | --- | --- |
| P01 | 720p | 30 seconds | [x] Three cold and three warm runs; measured duration 31.96 seconds |
| P02 | 1080p | 60 seconds | [x] Three cold and three warm runs; measured duration 64.42 seconds |
| P03 | 720p | 5 minutes | [ ] Not run |
| P04 | 1080p | 10 minutes | [ ] Not run |
| P05 | Vertical 1080p | 60 seconds | [x] Three cold and three warm runs; measured duration 64.42 seconds |
| P06 | 720p | Repeat render with cached assets | [x] P01 warm-cache matrix completed three runs |

Run each three times, report medians, and separate cold from warm cache. Proposed targets from the plan: cold render time down 20–30%, repeated render time down 40–60%, peak RAM down 20–30%, and no visual quality regression.

## Interface and compatibility — 6 cases

The attachment supplied the category count but no six individual interface cases. These proposed cases reflect the current UI and Phase 2 compatibility requirements.

| ID | Test | Expected result | Status |
| --- | --- | --- | --- |
| I01 | Preview a storyboard with warnings | Preview displays the first frame, cast and useful notes | [x] Browser preview displayed the frame, cast and understood script |
| I02 | Edit the understood script | Edit action copies the interpreted script into the editable input | [x] Browser action copied the interpreted script back to the input |
| I03 | Change character type or voice, then preview again | User selections remain selected | [x] Browser kept Ravi's `boy` type and `en-IN-Prabhat` voice after preview |
| I04 | Monitor and cancel a render from the UI | Progress updates and cancellation finishes without a partial library item | [x] Browser cancelled at frame 24 of a live 720p render; Cancel disappeared and the library count stayed unchanged |
| I05 | Upload valid and corrupted media | Valid media is accepted; corrupted media shows a useful rejection | [x] Browser accepted a valid PNG and displayed a clear error for invalid PNG bytes |
| I06 | Install and start on Windows and Linux | Both platforms install dependencies, find FFmpeg and render a smoke video | [~] Linux installer/diagnostics pass; Windows and render smoke tests remain |

## Evidence recorded so far

- Python syntax check passed for `app.py`, `cartoon.py`, `script2video.py`, `translate.py` and `diagnostics.py`.
- Inline JavaScript syntax check passed with Node.js.
- `./install.sh` installed the hash-pinned lock into `.venv` and diagnostics passed.
- `./.venv/bin/python -W error::ResourceWarning -m unittest discover -s tests -v`: 46 tests passed after Phase 5 audio and translation work; 50 after Phase 6 backgrounds; 53 after Phase 7 optimization and Phase 8 UI changes; 55 after the latest Phase 9 playback/action fixes. The app job tests mock the renderer boundary and do not count as real video-quality evidence.
- The storyboard unit tests cover structured named dialogue and scene warnings; S02 has unit-level evidence, but the script-understanding category remains incomplete.
- `POST /cartoon/preview` returned HTTP 200 with one structured storyboard scene for a two-speaker script.
- The same preview endpoint returned three characters and the Bedroom → Classroom → Bedroom sequence for the S14 fixture; the mother and teacher actions resolve to Priya, Ravi and Mr. Sharma as expected.
- Browser checks verified storyboard preview, Edit this version, and retained cast type/voice selections after a second preview.
- Character profile unit tests cover 10-scene identity, distinct boys, child/adult model heights, accessories, and type/voice overrides; visual consistency still needs rendered-frame review.
- Animation staging unit tests verify walking movement/leg cycles, faster running, chair alignment and sleep/wake state; remaining visual review is tracked per case in the checklist.
- Additional staging checks cover held-book state, character-to-character approach, hidden exit state and distinct layout positions for seven cast members.
- A 720p built-in-drawing preview with seven characters showed distinct child/adult scale, three visually distinct boys, and all seven characters visible without overlap.
- Browser check for an ambiguous story displayed the no-speaker warning and copied the understood version back into the editable script field.
- App HTTP smoke checks returned 200 for `/` and `/videos`; an empty `/generate` request returned HTTP 400 with `Script is empty`.
- `bash -n install.sh run.sh` passed.
- `diagnostics.py` reported missing FFmpeg and FFprobe when `PATH` was masked; it found both normally. No video render benchmark has been run yet.
- Phase 5 tests cover concurrent and corrupt TTS cache recovery, male/female voice assignment, distinct pitch settings for reused voices, subtitle timing, offline TTS errors, and translation preservation of cast/stage metadata and Hindi speaker gender.
- Phase 6 tests cover atomic AI background cache writes, corrupt cache recovery, built-in fallback when AI is unavailable, and landscape/vertical built-in output sizes.
- Phase 8 browser check reloaded the page with a saved render ID and restored the in-progress stage, progress and Cancel control from `/status/` using an isolated test server.
- Phase 8 inline JavaScript passed `node --check` after the job-resume changes.
- Browser release checks accepted a valid uploaded image, rejected corrupt image bytes with a clear message, and returned HTTP 404 for a nonexistent SRT.
- Live UI cancellation check stopped a 720p render during frame encoding at frame 24/768; job state became cancelled, the cancel control disappeared, and no output was published.
- Phase 9 Linux smoke render completed a real 5.5-second 720p MP4 with live `edge-tts`, built-in drawing, FFmpeg and SRT output in 4.42 seconds; FFprobe reported 1280×720 video, audio/video duration difference about 16 ms, and 205,526-byte output. One smoke run does not satisfy the repeated performance benchmark plan.
- The P01 and P02 benchmarks each completed three cold and three warm runs with valid MP4/SRT output and sub-10 ms audio/video duration deltas; detailed per-run results and medians are recorded above.
- Phase 9 release checks: `pip check`, Python compileall, `bash -n install.sh run.sh`, and dependency diagnostics passed. HTTP smoke returned 200 for `/`, `/videos`, and `/cartoon/preview`.
- Phase 9 playback check: the library Play button now starts the selected MP4; browser verification showed playback advancing with `muted=false` and volume 1. FFprobe found a 44.1 kHz AAC track; decoded audio measured mean volume -18.3 dBFS and peak -2.3 dBFS.
- Audio diagnosis: a decoded first dialogue segment from the MP4 had an RMS envelope correlation of 1.000 with its cached TTS waveform. The track contains TTS, although the user's audible output remains unconfirmed on their device.
- Spoken action regression: `walk around ... and wave` now retains both walk and wave tags. A reviewed 720p render shows a lateral walking step with the wave; unit coverage verifies the walk tag changes the rendered frame.
- CPU3D visual pass: profile-specific hair, clothing silhouettes/details, irises and resting/open mouth variants are covered by deterministic sprite tests. Emotion sprites now change eye shape, brows and mouth for happy, sad, angry, surprised, thinking and laughing; a 320×180 CPU3D full-frame smoke comparison confirmed happy and surprised dialogue render differently. Full rendered-video emotion/context review remains open.
- Reviewed 720p frames for chair sitting, sleeping, waking, book holding, character approach and entry/exit; the A07 front-facing orientation limitation remains recorded.

## Test environment record

| Date | OS | Python | FFmpeg | FFprobe | Dependencies | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| 2026-12-20 | Linux x86_64 | 3.14.4 | 8.0.1 | 8.0.1 | edge-tts 7.4.2, Pillow 13.0.0, NumPy 2.5.5 | Lock install, unit suite and app HTTP smoke checks passed; render benchmarks pending |
| 2026-12-21 | Linux x86_64 | 3.14.4 | 8.0.1 | 8.0.1 | edge-tts 7.4.2, Pillow 13.0.0, NumPy 2.5.5 | 55 tests passed; P01, P02 and P05 cold/warm matrices completed; P03/P04 and Windows remain |

## Comparative baseline: S14 context story

The standard S14 fixture is [S14_context.txt](./tests/fixtures/scripts/S14_context.txt). The baseline was run from the detached `main` worktree at commit `9909d8c`, and the improved result from `gpt-work`, using the same Python 3.14.4 environment and input. This is a parser/storyboard comparison; no video render was benchmarked.

| Measure | Expected | `main` baseline | `gpt-work` after current changes |
| --- | --- | --- | --- |
| Character inventory | Ravi (boy), Priya (woman), Mr. Sharma (teacher) | Three names; Ravi boy, Priya woman, Mr. Sharma man | Three names with boy, woman and teacher types |
| Relationships | Priya is Ravi's mother; Mr. Sharma is Ravi's teacher | Relationship links not exposed in a structured result | Both `mother_of=RAVI` and `teacher_of=RAVI` retained |
| Scene sequence | Bedroom, classroom, bedroom | Four scenes, including an extra bedroom preamble scene | Three scenes in the expected order |
| First preview frame | Ravi asleep in bedroom; Priya wakes him | Shows all three cast members in the bedroom, including Mr. Sharma | Shows Ravi asleep with Priya at the bedside; Mr. Sharma is absent |
| Mother entering | Priya enters | Assigned to Ravi | Assigned to Priya |
| Mother walking to Ravi | Priya walks to Ravi | Assigned Ravi walking to Mr. Sharma | Assigned Priya walking to Ravi |
| Teacher writing | Mr. Sharma writes on board | Assigned to Mr. Sharma | Assigned to Mr. Sharma |
| Named dialogue | Priya and Ravi and Mr. Sharma retain their lines | Correct | Correct |

This single script shows concrete parser improvements, but it is not enough to calculate the proposed category accuracy targets. Expand the annotated corpus before reporting percentages.
