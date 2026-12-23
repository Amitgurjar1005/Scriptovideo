# Script to Video — Project Notes

The dated sections below include historical behavior. See section 15 and the
[verification checklist](TESTING_CHECKLIST.md) for the latest implementation and its remaining limits.

A local app that turns a written script into an MP4 video with voices.
Location: `~/script2video` · Runs on this computer · Opens in the browser at http://localhost:8765

---

## 1. How to start it

| Command | What it does |
|---|---|
| `script2video` | Start the app in the background and open it in the browser |
| `script2video stop` | Stop the app |
| `script2video restart` | Stop and start again (use after changing code) |
| `script2video status` | Is it running? |
| `script2video open` | Open the page in the browser |
| `script2video logs` | Watch the app log (Ctrl+C to leave) |
| `script2video cartoon story.txt` | Make a cartoon video without the browser |
| `script2video cartoon story.txt --hindi` | …in Hindi (translates if the script is English) |
| `script2video cartoon story.txt --drawn` | …with built-in drawings instead of AI backgrounds |
| `script2video cartoon story.txt --vertical` | …in 9:16 for Reels / Shorts |
| `script2video slides notes.txt` | Make a slides video (narrator + captions) |
| `script2video help` | Show all commands |

The command lives in `~/script2video/bin/script2video` and is linked into `~/.local/bin`.
The first run installs everything it needs into `~/script2video/.venv` by itself.
Finished videos are saved in `~/script2video/output/`.

---

## 2. Two kinds of video (tabs in the app)

### Cartoon video (main feature)
Paste a normal script or story; the app makes an animated cartoon from it.

**Steps in the app**
1. Paste the script (English or Hindi).
2. Choose **Video language** (Same as script / English / Hindi), **Background** (AI picture / Built-in drawing) and **Format** (720p, 1080p, Vertical 9:16).
3. **Preview**: shows one frame and *What the app understood*. **Edit this version** lets you correct it.
4. **Create cartoon**: progress is shown on the right; the video plays there and can be downloaded.

### Slides video
One narrator voice, one slide per sentence, captions, optional pictures (**Add image** button).
Choose any of 300+ voices / languages, speed, format, light or dark theme.

---

## 3. What the cartoon does

### Understands a plain script (`understand.py`)
No special format needed. It reads:
- Stories with quotes — `"Hello," said Ravi.` / `Minu asked, "Why?"` / `she said` (finds who "she" is)
- Dialogue — `Ravi: Hello!` / `Ravi - Hello!` / `**Ravi:** Hello!` (markdown is cleaned)
- Screenplays — `RAVI` on its own line, speech below; `(smiling)` directions
- Scene headings — `Scene 2: At the park`, `INT. OFFICE - DAY`, `## Home`
- AI-written script sections — `CHARACTERS:` list, `Visual:`, `Narrator:` / `Voiceover:`, `Moral:`;
  skips `Music:`, `SFX:`, `On-screen text:`, `Duration:`

It works out by itself:
| What | How it decides |
|---|---|
| **Characters** (man, woman, boy, girl, grandpa, grandma, officer, teacher, doctor, shopkeeper, guard, dog, cat) | Cast list descriptions ("Chintu (8) – their son"), titles (Mr, Mrs, Officer, Dadi, Papa…), how others address them ("ma'am", "Papa"), he/she in the story, common Indian & English names, Hindi words (पापा, दीदी, दादी…) |
| **Scenes / places** | Scene headings, Visual notes, story sentences ("they went to the park"), English and Hindi place words |
| **Feelings** — happy, sad, angry, surprised, think, laugh | Words in the line ("sorry" → sad, "wow" → surprised, "haha" → laugh, "hmm" → think), directions like *(smiles)* |
| **Actions** — wave, jump, point | "hello/bye/namaste" → wave, "yay/hurray" → jump, "look at/over there" → point |

You can override anything with optional lines: `character: RAVI, man, shirt=green`, `scene: park | description`,
`(happy)` `(wave)` inside a line, `voice=…`, `pitch=…`.

### Animation (`cartoon.py`)
- 7 built-in 2D characters, drawn in code; clothes, skin and hair colours can be changed.
- Mouths move with the real voice (lip sync from the audio loudness), eyes blink, listeners look at the speaker.
- Expressions change the eyebrows, eyes and mouth; actions animate the arms or the whole body.
- Speech bubbles above the speaker; narrator lines appear as a caption at the top.
- Title card at the start, "The End" at the finish, fades between scenes.
- Only the characters who speak in a scene appear in it (`scene: home, RAVI, MINU` adds silent ones).

### Voices
- Microsoft neural voices through `edge-tts` (free, online, needs internet).
- Voices are picked by language and gender automatically; children, grandparents and characters sharing a
  voice get different pitch / speed so they sound different.
- Indian English and Hindi each have only one male voice, so male characters share it at different pitches.

### Hindi / English (`translate.py`)
- If the script language and the video language differ, the spoken lines and the title are translated;
  names, scenes and (feelings) stay as they are.
- Uses MyMemory (free, about 5000 characters a day without an account). Google's free endpoint is blocked
  from this network. Translations are cached in `.cache/translations.json`.

### Backgrounds that follow the script (`scenery.py`)
**AI picture (default, free, online):** each scene's description from the script (heading, Visual notes,
narration) plus objects it mentions becomes a request like
*"flat 2D cartoon background … no people … A busy city street outside an office building, morning …"*
sent to Pollinations.ai. Pictures are cached in `.cache/bg/`; a drawing is used if the AI fails.
- Free limit: 1 picture every 45 seconds per network — the app waits automatically, while the voices record.
- The free pictures carry a small "pollinations.ai" logo.
- Optional: set `POLLINATIONS_KEY` before starting to avoid waiting.

**Built-in drawing (free, offline, instant):** 16 places — park, street, parking, city, office, home,
classroom, night, hospital, shop, kitchen, restaurant, village, beach, forest, bus stop — plus objects the
script mentions: dog, cat, car, bicycle, ball, bench, tree, flowers, balloon, kite.

---

## 4. Files

| File | Purpose |
|---|---|
| `bin/script2video` | The start/stop command |
| `app.py` | The local web app (page + API) |
| `cartoon.py` | Cartoon engine: characters, animation, voices, timeline, video encoding |
| `understand.py` | Reads a plain script/story and turns it into the cartoon format |
| `translate.py` | Hindi ⇄ English translation with cache |
| `scenery.py` | AI backgrounds, extra drawn places, objects |
| `script2video.py` | Slides video engine (+ shared helpers: fonts, text wrapping, voice list) |
| `examples/` | Sample scripts — `demo_story.txt` is the demo |
| `output/` | Finished videos |
| `.cache/` | Saved translations and AI backgrounds |
| `logs/app.log` | App log when started with the command |

---

## 5. What is sent over the internet
| Service | What is sent | When |
|---|---|---|
| Microsoft (edge-tts) | Every spoken line | Always (voices) |
| MyMemory / Google | Spoken lines and title | Only when the video language differs from the script |
| Pollinations.ai | Scene descriptions | Only with Background = AI picture |

Use *Built-in drawing* and a script already in the video language to send only the voice lines.

---

## 6. Limits
- The script reader guesses from words — check **Preview → What the app understood** before rendering.
- The cartoon can only show the 7 character types; things like animals or vehicles appear only as small
  objects (drawn mode) or inside the AI background.
- Free services have limits: translation ~5000 characters/day, AI backgrounds 1 per 45 seconds.
- Rendering time: about 30–60 s per minute of video, plus ~45 s per AI background.

---

## 7. Added on 2026-12-19

### Poems and nursery rhymes
- Detected by itself (short rhyming lines), or choose **Read it as → Poem** / `--poem` / `style: poem`.
- Each verse is recorded as one flowing voice (slower, gentle), cut into lines with the voice's word timings.
- On screen: the verse as written; words light up one by one as they are said, the newest word bounces.
- Soft poem music, music notes floating on the beat, two small characters dancing to the beat
  (a dog or cat if the poem names one, else two children), rainbow dissolve between verses, pastel colours,
  slow camera zoom/pan. A star/moon poem gets a night sky.

### Music and sound effects (`audio_fx.py`, made in code: free, offline, no copyright)
- Moods: calm, happy, sad, playful, adventure, mystery, poem. **Auto** picks one from the words of the story.
- Music gets quieter automatically while someone speaks. Your own mp3/wav can be used instead.
- 22 sound effects: knock, door, horn, car, bell, phone, laugh, applause, whistle, footsteps, rain, thunder,
  birds, dog, cat, pop, whoosh, ding, splash, clock, wind, crowd. Lines like `SFX: a car horn honks` or
  `(door knocking)` in the script become the sound (English and Hindi words).

### Animation (`effects.py`, `edu.py`, `cartoon.py`)
Everything is chosen from the words of the scene - nothing is added at random.
- Characters: walk in the first time they appear, breathe, eyes wander, listeners nod, new actions
  (dance) (clap) (walk) (nod) (shake), emotion effects: sparkles (happy), tears (sad), anger mark (angry),
  "!" (surprised), thought bubble (think), "Ha ha!" (laugh), music notes (dance).
- New characters: teacher, doctor, shopkeeper, guard, dog, cat (talking animals with wagging tails);
  options `glasses=yes`, `hat=red`.
- Background: birds (birds/fly/sky), butterflies and blooming flowers (flowers/garden), falling leaves (wind,
  autumn), rain + rain sound, snow, bubbles, fireflies, twinkling stars (night), sun rising/setting
  (morning/evening), flowing water (river/sea/lake), drifting clouds.
- Teaching pictures: numbers pop up one by one with dots to count ("one, two, three"), "A for Apple" letters
  bounce in next to the picture, ~30 objects pop up when named (apple, ball, star, sun, cow, duck ...),
  animals show their sound ("the cow says moo" → cow + "Moo!" bubble), keywords are highlighted in
  captions, an arrow points when the line says "look / this is / here is".
- Camera: slow drift, gentle zoom onto the person speaking, Ken Burns zoom/pan for poems.
- Transitions: fade and circle (iris) wipe; poems use a soft white dissolve with a rainbow.
- **Animation** setting: Full (default), Gentle (calmer camera), Simple (the original look).
- If an effect ever fails, it is skipped and the video still renders.

### Other features
- **Subtitles**: a `.srt` file is saved next to every cartoon MP4 (download in the app).
- **Logo, intro, outro**: logo in the corner + intro/outro cards read by the narrator (remembered in the app).
- **Cast table** after Preview: change any character's type or voice.
- **More languages**: Marathi, Bengali, Gujarati, Tamil, Telugu, Kannada, Malayalam, Urdu (+ English, Hindi).
- **Progress bar** with time left; **Video library** with search, play, download, subtitles, load script,
  rename and delete (each video keeps its script in a `.json` next to it).
- **Templates** (offline) and **Write with AI** - uses Pollinations.ai's *free* text service (no account,
  1 reply every 45 s); if that service is down, a template with your topic is used instead.
  No paid API is used anywhere.
- **Faster**: frames are drawn on several CPU cores; voices are saved in `.cache/tts/` so a re-render after
  a small edit only records the changed lines; the voice list is saved so a short network drop doesn't stop a video.
- **AI backgrounds without the "pollinations.ai" logo** (a thin edge is trimmed).
- **Batch**: `script2video batch FOLDER` makes a video from every .txt in a folder.

### New files
| File | Purpose |
|---|---|
| `audio_fx.py` | Music moods, sound effects, mixing (music ducks under voices) |
| `effects.py` | Background animation, emotion effects, transitions, camera, poem text panel |
| `edu.py` | Numbers, letters, objects, animal sounds, keyword highlight, arrows |
| `templates.py` | Offline starting scripts |
| `writer.py` | Free AI writer (Pollinations), falls back to templates |

Backups of the files before these changes: `.backup/before-features/`.

## 8. 3D cartoon look (2026-12-19) - on for every video
- **AI backgrounds** are made in a 3D animated-movie style by default (still free Pollinations.ai). Other styles:
  storybook painting, flat 2D (app "Background" box, or `--storybook` / `--flat`).
  The prompt asks for an *empty place*: people and animals in the description are left out, because our own
  characters stand in front of the picture. Descriptions in Hindi/other languages are translated to English first.
- **Built-in drawings** and **all characters** get 3D shading (`effects.toon3d`): every part between the outlines
  is lit from the top-left (shine, soft darker edges), black outlines become dark shades of the colour,
  plus a soft shadow under each character's feet and warm film lighting on drawn backgrounds (`effects.light_scene`).
- Animation level **Simple** turns the 3D shading off (the original flat look).
- Busy free service (HTTP 5xx) is retried before falling back to the drawing.
- Backup before this change: `.backup/before-3d/`.


## 9. Fixes after the "Golu and the Haunted School" video (2026-12-19)
- **Scene places**: a `Background:` line now decides the place (its first place word wins: "An Indian town ...
  walking towards school" → city). Playground/garden → park; entrance/gate/outside → street; fort/palace/किला → village.
- **Title**: a long first line (up to 14 words) followed directly by `Story Type:` / `Main Characters` / `Scene 1:` is the title.
- **Not spoken any more**: `Story Type:`, `Category:`, `Episode:`, `Hashtags:`, `Keywords:` ... lines; emojis (they showed as □).
- **Group speakers** (`All Characters:`, `Everyone:`, `Both:`, `Kids:` ...) are read by the narrator.
- **Cast list**: `Principal:` matches `Principal Sharma (45 years)`; a kid's gender comes from the name when the
  description has no he/she ("Raju (12 years) – Golu's best friend" → boy); a teacher called "Sir" is a man.
- **New character: ghost** (`character: BABLU, ghost` or "ghost/bhoot/भूत" in the cast list): floating white sheet,
  big eyes, little arms, see-through.
- **Same-type characters look different**: 2nd, 3rd ... boy/man/girl/woman get other shirt, trousers, hair and skin colours.
- **Translation**: MyMemory's machine translation is preferred over its "translation memory" (which gave wrong
  sentences); `?` and `!` at the end are kept; Hindi "I" sentences (मैं ...) get the speaker's gender
  (रहा/रही हूँ, खाता/खाती हूँ, जाऊँगा/जाऊँगी). Cache keys start with `mt2|`; old entries are used only when the
  daily limit is reached.
- Backup before these changes: `.backup/before-bugfix-golu/`.

## 10. A unique look for every character (2026-12-19)
Every person gets their own look, picked from their name, so it stays the same in every scene and every video:
- **Hair**: boys/men short, spiky, side-swept, curly, quiff, buzz cut, balding; girls/women pigtails, ponytail,
  two plaits, bob, curly long, long, bun.
- **Face**: eyes (round, big, small, sleepy, dot), nose (dot, button, long, wide), resting smile (smile, grin,
  smirk), face shape (round, oval, wide), eyebrow thickness, ear size, eyelashes for girls/women.
- **Body**: build (slim, normal, chubby), height (±6%), shoe colour.
- **Clothes**: shirt, T-shirt with a print, stripes, kurta, jacket, hoodie, shorts; dress, frock, top + skirt,
  kurti with dupatta; uniforms stay for officer, guard, doctor; teacher keeps the saree.
- **Extras**: freckles, mustache, beard, earrings, bindi, school bag, headband, hair bows in an accent colour.
- In one video no two boys/men (or girls/women) share the same hair style and outfit.
- Choose it yourself in the script: `character: RAVI, man, hairstyle=curly, outfit=kurta, eyes=big, nose=long,
  build=chubby, mustache=yes, beard=no, accent=yellow` (any you leave out are picked automatically).
- Backup before this change: `.backup/before-unique-looks/`.

## 11. Fixes after checking the Golu video frame by frame (2026-12-19)
- **Numbers** pop up / get highlighted only in counting lines ("one, two, three", "एक, दो, तीन", "count ...") -
  not in "चार दोस्तों और एक भूत" or "बस पाँच मिनट".
- **Hindi words that also mean something else** no longer draw objects: बस (just ≠ bus; needs "स्कूल बस",
  "बस में/से/स्टॉप"), गायब ≠ गाय (cow), बेकार ≠ कार, दिलचस्प ≠ दिल, तारीख ≠ तारा.
- **Falling leaves** need autumn / falling leaves / storm / पतझड़ / आँधी, and only fall outdoors (not for "हवा में").
- **Who is in a scene**: characters named in the narration join it ("Pinky starts laughing"); "Everyone ...",
  "the friends", "सब लोग" keep the group from the scene before. Up to 7 on screen; everyone who speaks always comes first.
- **Hindi "?" spacing** in bubbles/captions ("क्या? !" → "क्या!?"); subtitles keep the exact text.

## 12. Characters match the background (2026-12-19)
- **Same light**: each scene's light is read from its background picture (`effects.scene_light`): colour cast,
  brightness, the colour of its brightest part and the side the light comes from. Characters (and poem dancers)
  get that colour and brightness, a thin rim of light on the lit side, slightly softer colours and a touch of
  the picture's haze (`effects.grade_sprite`, cached per pose and scene). A dark scene now darkens the characters too.
- **Grounded**: stronger shadow under the feet with a darker contact spot, in the ground's colour, falling away from the light.
- **Room to stand**: AI pictures ask for a large empty floor in the front third with furniture further back;
  indoor places (classroom, office, home, hospital, shop, kitchen, restaurant) describe furniture at the back.
  New prompts mean each scene's AI picture is made once again (then cached).
- Animation level **Simple** keeps the original flat look (no light matching).
- Backup before this change: `.backup/before-sync/`.

## 13. Characters live in the scene - staging (2026-12-19)
New module `staging.py`: a small 2.5D stage per scene, driven only by what the script says (any story, any names).
- **Actions read from the script** (`understand._add_stage`): narration and stage directions such as
  "X is sleeping", "his mother enters the room and walks towards his bed", "she wakes him up", "sits on the sofa",
  "stands up and walks to the blackboard", "writes on the board", "is running in the garden",
  "walks through the village", "holds a cup of tea". he/she/him/her are worked out from the cast;
  "I'm awake" from a sleeper wakes them up. They become lines like `stage: GOLU sleep bed`,
  `stage: MOTHER walkto GOLU` - you can also write these yourself (sleep, lie, wake, sit, stand, enter, exit,
  walkto, bend, run, walk, write, hold, plant, water + a target: bed, door, chair, desk, board, sofa, bench, plant,
  a name, or an item cup/book/phone/ball/bag/flower/pillow/glass/letter/plate/umbrella). Stage lines are never translated.
- **Set pieces drawn by the app** (bed with pillow and blanket, door that opens, chair, desk, blackboard with
  chalk writing, sofa, bench), shaded and lit like the rest. On the drawn classroom / living room / park the
  app's board / sofa / bench sits exactly over the picture's own one. AI pictures are asked to leave those out.
- **Depth**: z 0 (front) .. 1 (back wall): further back = smaller and higher; everything (people and the parts of
  props) is drawn back-to-front, so the blanket covers the sleeper and the bed's front covers legs.
- **Group perspective**: when staging is active, characters are placed on a shallow arc: the middle of a group
  stands slightly closer to camera and people at the sides recede. The same base depth is kept when their action
  starts, so scale and ground height follow the scene instead of popping to a flat row.
- **CPU motion refinements**: staged walks and runs follow arc-length-mapped centripetal Catmull-Rom segments;
  drawn reaching and
  holding arms use a two-bone FABRIK solve in character-local 2D coordinates; animal tails use a cached, damped
  Verlet spring so frame rendering stays deterministic even when requested out of order.
- **Seed planting**: Hindi and English dialogue verbs can stage a character planting or watering a seed; a CPU-drawn
  soil patch, watering drops, and growing seedling follow those actions. Group wording such as “दोनों” and first
  person plural planting/watering cues stage both recent participants; gestures are assigned to the spoken sentence
  that contains the action word, and characters keep separate sides of a shared plant. Explicit stage lines are
  deduplicated.
- **Experimental mesh style**: `character_style="cpu3d"` (API/CLI/UI) renders human characters as reusable low-poly
  ellipsoid/capsule meshes and dogs/cats as rounded creature meshes with a CPU triangle rasterizer, z-buffer, and
  toon Lambert light ramp. Human hair silhouettes, expressive brows, shirt details, and action-arm FABRIK poses are
  supported. Unnamed pets mentioned in a story become persistent animal cast members; pickup actions attach them to
  the carrier and the carry state follows them across later scenes. Hand and finger geometry is rendered on CPU.
  CPU3D mode forces built-in, location-grounded backgrounds and suppresses animal stickers when the matching sprite
  is on stage. The drawn park also uses shaded tree canopies, a lit bench, grass strokes, and smaller flower clusters.
  It is deterministic
  and opt-in; vector remains the default while geometry, performance, and appearance are evaluated. This is a
  volumetric prototype and does not yet provide film-quality models or textures.
- **Real poses**: sitting (bent legs, hands on lap), lying (head on the pillow, legs under the blanket, closed eyes,
  floating "z Z z"), sitting up in bed, bending over to someone with a reaching arm, writing at the board,
  running (bigger steps, leaning forward), holding things. The upper body bends at the hips.
- A scene that opens with someone sleeping happens in a **bedroom** (new place, drawn and AI); a scene that opens
  with someone sitting starts with them already seated. Someone woken by another person wakes only after that
  person has walked over and bent down.
- "near the road" / "beside the shop" no longer moves the story to a new place.
- Scripted actions use the 2.5D stage; all scenes also use the same CPU-only shallow group perspective.
  Turn action staging off: `S2V_NO_STAGING=1`.
- Limits: most action verbs are understood from English wording; Hindi planting and watering are supported;
  front-facing 2D characters (no turning around / 3D); one bed / board / sofa per scene.
- Copy of the files after this change: `.backup/after-staging/` (cartoon.py from just before it:
  `.backup/before-sync/cartoon_after_sync.py`).

## 14. Fixes after the "Golu and the Haunted School" video (2026-12-19)
- **"Characters: Golu, Raju, Pinky" under a scene** = who is in that scene (was wrongly read as a description
  of the first name, which made Golu an adult). "All six characters" / "All characters" / "Everyone" work too.
- **"Everyone laughs"** brings in the group from the scene before only if they are the main group (seen in 2+
  scenes) or it is the same place - Mom at home no longer follows the kids to school.
- **Type from what a character says about themselves**: "I am a friendly ghost" -> ghost (also dog, cat, doctor,
  police officer, guard, shopkeeper, teacher; Hindi "मैं एक भूत हूँ").
- A character with only a name, whose scenes are full of kids, is a kid too (school friends).
- More girls' names (Pinky, Dolly, Guddi, Munni, Sweety, Chinki, ...).
- "Outside the haunted school" / "old school building, broken windows" is outdoors, not a classroom; moonlight = night.
- **Dark scenes** ("dark classroom", "dark corridor", "moonlight", "spooky", "flashlight") ask the AI for a dark,
  night-time picture (no more "sunny daylight" in the prompt); characters then get darker by the light matching.
- No "Zzz" while a sleeping character is talking.

## 15. CPU character continuity and editor (2026-12-23)

- Explicit character options survive story preparation; previously the cast-list parser discarded them.
- CPU3D supports profile-driven face/outfit details, hats, properly closed blinking eyes,
  actual head yaw, and camera-centered perspective shared by meshes and facial details.
- Expressions transition over 250 ms using seekable timeline state. TTS word boundaries
  guide inexpensive English/Hindi spelling-based mouth shapes, gated by the audio envelope.
  This is an approximation, not a phoneme model.
- Pose caching includes the complete visual profile. Compositing a carried pet no longer
  mutates the reusable actor sprite. Generic animal mentions reuse declared named pets.
- `wear` changes a costume without changing identity; `wear reset` restores it. Simple
  affirmative clothing-change narration is recognized in English and Hindi.
- Held items use shared recognizable drawings in both render styles. Ownership persists
  across scenes, `give NAME` transfers an item to an empty-handed recipient, and released
  pets become visible again. Passing poses are stylized; exact finger-to-object contact is not guaranteed.
- Preview provides visual appearance controls. Loading a saved cartoon restores cast,
  rendering, music and branding settings rather than just the script and basic options.
- New modules: [wardrobe.py](wardrobe.py), [speech_motion.py](speech_motion.py),
  [held_props.py](held_props.py). Linux/Windows deterministic CI is configured; Windows
  results are not yet available locally.
- The original nine-phase plan is **not fully complete**. Remaining work includes broader
  gait/collision validation, precise phoneme alignment, offline TTS evaluation, selective scene
  rendering/checkpoints, the full project/storyboard editing workflow, long-video benchmarks,
  and Windows end-to-end validation. Current evidence is tracked separately from implementation.
