# Arena Workspace

A Windows app for making animated vertical shorts from a script, in one window: script, assets, animation, production, export. Claude sits on the left in every section and does the work in Blender and Premiere Pro. Big movements come from Google Flow videos through motion capture.

It was built for the 3RD ARENA GAMES series, and runs on the author's own setup.

<p>
<img src="library/arena_a_hero.png" width="190" alt="The Arena, the stadium of the series">
<img src="library/roddy_a_full.png" width="130" alt="Roddy, the challenger">
<img src="library/gandy_a_full.png" width="190" alt="Gandy, the champion with the hammer">
<img src="library/announcer_a_full.png" width="130" alt="The Announcer">
</p>

## What it needs
- Windows, and Python with `python -m pip install aiohttp pywin32 mcp pymupdf`
- [Claude Code](https://claude.com/claude-code), signed in with your own account
- Blender 5.2 (another place or version: set the `BLENDER` environment variable to its `blender.exe`)
- FFmpeg on the PATH
- Premiere Pro with an MCP bridge, for the Production and Export sections
- **The `anim-maker` skill** in `~/.claude/skills/anim-maker`. It holds the starter project every new film is made from, and it is **not part of this repository**, so without it you can read the code but not make a film.

Put this folder inside a folder for your series; each film becomes a folder next to it.

# How to use it

One window for the whole series: script, assets, animation, production, export. Claude sits on the left in every section. It works with your own Claude Code login and follows the `anim-maker` skill.

**Start:** double-click `start.pyw`. Closing the window stops everything after half a minute, unless a render is still running.

Each film is a folder next to this one. New film: click the film name at the top left.

## The five sections
1. **Script.** Press **Attach script PDF** (or drop the PDF on the window), paste the script in the chat, or write on the right. Claude puts the script on the right word for word. If the PDF also has notes on characters, camera, music or export, they are kept and shown in those sections. Scanned and handwritten pages are read from the picture. Up to 60 pages, no password. Every version is kept under "Compare with an earlier version". Lock it when it is final: after that neither you nor Claude can change it until you unlock it.
2. **Assets.** "Make assets from the script" gives characters and location. Switch between **Characters** and **Locations** at the top. Pick a version, lock it, or ask for changes. The finished Arena characters and the stadium are at the bottom of their page, ready to use.
3. **Animation.**
   - Right: the generated clips. Click one and it opens in the real Blender in the middle.
   - Drag the gold handles: hands, feet, head, chest, hips, whole body. In Free view you can also move the camera. "Whole shot" or "this moment" decides how long your change lasts. "Undo edit" takes back the last one.
   - After a change the clip is drawn again by itself.
   - Below: the words, mocap and your changes on one time line. Drag mocap to move it, drag its right edge to cut it.
   - Chat: "use the jump take when he says stop, arms only". Claude knows which shot, second and change you have selected.
4. **Production.** Add voices, effects and music. Claude times them when you ask. **Ready for production** draws what is missing in final quality, puts the shots in script order with the sound, opens Premiere and lays out the timeline. Press it again later and you get a new edit number; your hand work on the old one stays.
5. **Export.** Tell Claude what you want (size, loudness, file limit, versions) or fill in the form, then press Export. Finished videos land in the film's `exports` folder with a check report.

## Mocap: from a Google Flow video to a character
The Mocap button uses [RGB MoCap by toyxyz](https://github.com/toyxyz/toyxyz_RGBMocap) in `D:\RGBMoCap`. It needs one setup of about 25 GB (**Set up mocap**; you answer the licence questions). NVIDIA says its movement model may be used commercially. Until it is ready only **Import BVH** works.

This is the normal way every film here gets its big movements; new films start with it.

1. **Plan moves from the script** (Mocap panel). Claude lists the big movements and writes a Flow prompt for each.
2. Make the clip. Either **Copy prompt**, **Open Flow in Brave**, download it and press **Add video** at that move; or tell Claude "make the spin kick in Flow". Claude then works in your Brave, shows an Allow card for its clicks, and asks once per film before it spends Flow credits, for the whole list. The Google account for Flow is in Settings.
3. Claude cuts the video to the useful seconds, mirrors it if the wrong arm or leg was used, and tracks it. The body in the video is tracked and the movement goes onto the planned character at the planned second. If the shot is not animated yet, press **Put on character** later.
4. Move it on the time line, or tell Claude what to change. **Use another video** replaces a move and keeps its place. Moves that video cannot do (thrown by a hit, falling limp) are marked "animated by hand".

Good videos: one person, whole body with shoes in view, camera standing still, plain clothes, normal speed, 60 seconds at most. Faces and fingers do not come from the video. A graphics card with 4 GB is just enough; close Premiere and Blender if it runs out of memory.

## Good to know
- **What Claude may do without asking:** read and change files inside the open film, and run that film's own scripts. Anything else shows an Allow card in the chat. "Always" is remembered for that film only.
- Chat uses your Claude plan's usage, like Claude Code does.
- Premiere must have its bridge on: Window > Extensions > MCP Bridge.
- The workspace answers only to its own window on this PC. Nothing is put on the internet.
- "Death Hammer vs Reverse" was made before this workspace and has another folder layout, so it is not in the film list. Its characters are.

## If something is stuck
- A red message at the top right has "Details" and "Ask Claude to fix it".
- No window: look in `.run\server.log`. Blender problems: `.run\blender.log`.

## Folder
`engine/` the program, `web/` the window, `brain/guide.md` what Claude is told (change it to change how Claude works here), `library/` the Arena cast pictures, `ws.py` Claude's own buttons, `settings.json` your settings.
