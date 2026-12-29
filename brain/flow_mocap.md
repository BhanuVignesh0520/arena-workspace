# Google Flow video -> mocap -> character

This is the standard way to make big body movements in every film here. Proven on Ep 2 (2026-12-16): 14 moves filmed and tracked in one day, 12 used in the film, 2 replaced by hand animation.

The path: plan the moves -> one Flow clip per move -> `ws.py mocap` tracks the body (RGB MoCap, GEM-X) -> a take -> placed on the character through the shot's layers file. Video to movement works here; do not tell the person it does not exist. If `status` says the engine is not set up, the person presses "Set up mocap" in the Mocap panel once.

## 1. Plan: `workspace/moves.json`
Write it from the locked script before any clip is made. Only moves that need real weight: running, falling, getting up, kicks, swings, stumbles, a walk with an injury. Small things (a look, a raised finger, talking) are quicker and better by hand in `clips.py`. One entry = one character, one move:
`[{"id": "roddy_spin_kick", "name": "Spin kick", "who": "roddy_a", "shot": "spin_kick", "at": 1.2, "in": 0.6, "out": 2.4, "speed": 1, "parts": "all", "place": "here", "turn": 0, "prompt": "...", "note": "TIME SLOWS: slowed down in the edit, film it at normal speed"}]`
- `id`: lower case, digits, `_`. It becomes the take's name. Filming a move again replaces the take and keeps its place.
- `who`: the character's name inside the shot (see `layers.py`). `at`: second in the shot. `in`/`out`: the used piece of the take. `speed`: 2 = twice as fast. Leave `in`, `out`, `speed` out until the clip exists.
- `shot` must be a name from `SHOTS` in `film.py`. Whenever you rename, split or remove a shot, correct `moves.json` in the same step, or the take cannot be placed.
- A shot with a planned move: build the set, camera, face and the rest of the acting, and leave the big body movement to the take. Do not animate that move by hand unless the person asks.
- `"hand": true`: this move is animated in `clips.py`, not filmed. Say why in `note`. The window then stops asking for a video.
- Two people in contact = two entries with the same `at`, filmed apart. Contact (grabbing, hammer in the hand, hit) is finished with nudges or in `clips.py`.

The window lists these with a Copy prompt button and a place for the video, so the person can also make the clips alone.

## 2. The Flow prompt
The person gave this format; use it for every move. The first paragraph and the last paragraph stay word for word. Change only the view, the direction and the timed beats.
```
Single continuous shot, no scene cuts, real-time speed. Static camera on a tripod,
side view, waist height, wide enough to keep the whole body and feet in frame.
One adult martial artist in fitted dark clothing, barefoot, in an empty, brightly
lit studio with a plain light grey wall and a matte floor. He moves left to right.

[0-2s] He takes two quick running steps.
[2-3s] He plants his left foot, bends the left knee, and pushes off the floor,
driving his right knee up toward his chest.
[3-4s] At the top of the jump, he turns his hips sideways and extends the right
leg straight, heel first. The left leg stays tucked under him. Arms guard the chest.
[4-5s] He pulls the right leg back while falling in a natural arc.
[5-6s] He lands on both feet, knees bending deeply to absorb the impact,
then regains balance.

Realistic body weight and gravity. Exactly two arms and two legs, clearly
separated. No slow motion, no floating, no camera movement. No music.
```
- Beats are the important part: one physical action per beat, 1-2 seconds each, in order. Name the foot, knee, hip, arm; where the weight goes; how the landing absorbs it.
- Fill 8 seconds: the last beat is "He stands still" (or lies still), otherwise Flow invents a second move in the time left.
- Never describe the film's character or costume; the rig supplies those.
- View: side for running, jumping, falling; front or three-quarter for swings, blocks and sideways hits, so no arm is hidden.
- "Left" and "right" are the performer's own; check them in the finished clip. A clip with the wrong side is mirrored with `flip=1` when it is tracked; do not pay for a new one.
- Weapon: say "one strong adult man" and "one heavy long-handled sledgehammer. Both hands grip the handle the whole time and never let go", and end with "One swing only. No spinning or twirling". "Martial artist" with a "light staff" gave a one-handed kung-fu twirl. The real prop comes from the shot.
- Use 16:9.

## 3. Making the clips in Flow
Flow runs in the person's **Brave** browser through the Claude in Chrome tools (ToolSearch `claude-in-chrome`). Brave may call itself Chrome; that is normal. Never use another browser. Account: {FLOW}. Check the account button before anything else; if another one is active, stop and ask the person to switch. Never sign in yourself.
- Clips cost credits. Read the price Flow shows (8 s text to video was 10 in December 2026), then ask ONCE per film with AskUserQuestion: the whole list of moves, the credits for it and room for one retry each. After the yes, work through the list without asking per clip: generate, check, retry once with a better prompt, track, place. Ask again only when the agreed credits are used up. Never buy credits.
- Order: the one hardest or most important move first, through to the finished take in Blender. Make the others only when that one works.
- Exact steps and helpers for Flow's page: `{ENGINE}/brain/flow_page.md`. Use video from text, 8 seconds, one result.
- "Unusual activity", a robot check or a login page: stop and tell the person.
- Download the clip with Flow's own download button. `status` lists the download folders; take the newest mp4.
If the browser tools are missing or refused, tell the person: Mocap panel, Copy prompt, Open Flow, then Add video.

## 4. Capture
`python "{ENGINE}/ws.py" mocap "<video>" <move id> from=1.2 to=4.5 flip=1` (the last three only when needed) with a video from the browser's download folder or the film folder. One plain command, long timeout; it takes minutes. It copies the video into the film, tracks it, makes the take and places it when the shot exists in `CLIPS`.
1. First look at a few frames of the video. Cut-off feet, a second person, a moving camera or a limb that melts: do not capture it, improve the prompt and ask again about the credits.
   Then cut the fastest second at 12 frames a second (`ffmpeg -ss .. -t 1 -vf "fps=12,scale=400:-2,tile=6x2"`) and follow ONE leg and ONE arm through it. Flow sometimes turns the right leg into the left during a spin; the take then hops to the other foot in mid-air. Such a clip is useless, also when every single picture looks fine.
   Always give `from` and `to`: only the useful 2-5 seconds. That takes 2-5 minutes; a full 8 seconds takes about 15. `in` and `out` later count from the start of the cut piece.
2. After it, look at `workspace/mocap/<id>/sheet.png` (two pictures a second) to find the second where the move really starts and ends; set `in`, `out`, `speed` and `at` in the shot's layers file so the key moment lands on the script's word or effect. A Flow clip never has the script's timing by itself.
3. `look <shot>`, then check feet (sliding, sinking), facing (`turn`) and arms going through the body. Fix small errors with nudges, use `parts` when only the arms or legs are good.
The face, eyes, mouth and fingers do not come from the video: keep `speak`, `blinks` and hand poses in the shot. "TIME SLOWS" in the script is `speed`, never a slow-motion clip.

## 5. Learned on Ep 2 (14 takes, 2026-12-16)
- Do not track and render at the same time.
- Flow cannot do "thrown back by a hit" or "collapses limp": it makes a dive. Two tries failed for both. Plan those with `"hand": true` from the start.
- Things the take must not overrule (hammer in both hands, a limp arm, curling fingers) go in `c.post = lambda c: ...` in the shot: it runs after the take and before the bones are solved.
- `"fade": 0` (set by itself when the take fills the shot) when the take already runs at the shot's first frame, otherwise he snaps out of the standing pose. `"place": "stay"` for moves on the spot.
- Look at every shot with `render.py <shot> step=8 out=look1` and `grid.py` before the full render: most faults are framing, not motion.
- Voices first for talking shots: measure the words, put them in `SAY`, then render those shots last.
