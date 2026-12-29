# Google Flow from Brave (Claude in Chrome), proven on V06 (2026-11-25)

Account: the one named in flow_mocap.md. The /u/N index shifts, so check the account button rather than assume it.

Costs:
- Images: Nano Banana Pro, 9:16, x4 = **0 credits**.
- Video: Veo 3.1 Lite, Frames, 8 s, x1 = **5 credits**.

## When screenshots time out
The Brave renderer often refuses `Page.captureScreenshot` (30 s timeout). Everything below works **without screenshots**, using JS + `find` refs + CDP clicks.
- If a native file dialog ever opens, the tab freezes. Close the tab (`tabs_close_mcp`), open a fresh one and navigate back to the project.
- Don't click Flow's own "Upload" menu item: it opens a native file dialog.

## New project
1. Navigate to `https://flow.google.com/u/1/`.
2. Click "New project" (centre of the screen, ~(768,660)).
3. Rename: triple-click the title, type the name, press Return.

## Uploading files (paste trick, the only reliable way)
```js
// 1) inject a hidden file input once
let i=document.getElementById('__inj'); if(!i){ i=document.createElement('input'); i.type='file'; i.multiple=true; i.id='__inj';
 i.style.cssText='position:fixed;top:0;left:0;width:10px;height:10px;opacity:0.01;z-index:99999'; document.body.appendChild(i);} 'ok'
```
2. `find` "file input", then `file_upload` with the absolute paths (up to about 9 files / 10 MB per call).
3. Paste them into the prompt box. They upload **and** become ingredients:
```js
window.__sleep=(ms)=>new Promise(r=>setTimeout(r,ms));
window.__paste=async()=>{ const f=document.getElementById('__inj').files; const dt=new DataTransfer(); for(const x of f) dt.items.add(x);
 const t=document.querySelector('[aria-label="What do you want to create?"]'); t.focus();
 t.dispatchEvent(new ClipboardEvent('paste',{clipboardData:dt,bubbles:true,cancelable:true})); await __sleep(5000);
 return [...document.querySelectorAll('img')].filter(i=>/Ingredient/.test(i.alt)).length; };
await __paste()
```
Uploads can take 5–15 s; recheck the ingredient count.

## Ingredients by name (image mode)
```js
window.__setInput=(el,v)=>{const p=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set; p.call(el,v); el.dispatchEvent(new Event('input',{bubbles:true}));};
window.__addIng=async(name)=>{ document.querySelector('[aria-label="Add ingredients to the prompt box"]').click(); await __sleep(900);
 const s=[...document.querySelectorAll('input')].find(i=>/Search assets/i.test(i.placeholder||'')); if(!s) return 'no search'; __setInput(s,name); await __sleep(1500);
 const opts=[...document.querySelectorAll('[role=option],li,[role=listitem],button')].filter(e=>e.innerText&&e.innerText.trim().startsWith(name));
 if(!opts.length) return 'no option'; opts[0].click(); await __sleep(800);
 const add=[...document.querySelectorAll('button')].find(b=>/Add to prompt/.test(b.innerText)); if(add && add.offsetParent){add.click(); await __sleep(600);} return 'ok'; };
```
- Search by the uploaded **file name**.
- Generated images are named by Flow's own titles, so re-upload a chosen still under a clear name (e.g. `G6_med.jpg`) when you need it as an ingredient or start frame.
- Ingredients clear after each generation.
- Press Escape after adding them to close the picker.

## Typing the prompt and generating
Do this in one `browser_batch`:
1. Focus the box with JS: `const t=document.querySelector('[aria-label="What do you want to create?"]'); t.focus(); t.click();`
2. `computer.type` the prompt.
3. Check `innerText.length` > 0.
4. `computer.left_click` on the **ref** of `button "Start generation"` (get it with `find`). A JS `.click()` on that button does nothing.
5. Progress shows as `NN%` in `document.body.innerText`. Wait until there is no `%`.

## Mode settings
1. Click the `Settings trigger` ref, then pick radios by text:
```js
const R=(t)=>[...document.querySelectorAll('[role=radio]')].find(e=>e.offsetParent&&e.innerText.trim().endsWith(t));
R('Video').click(); /*then*/ R('Frames').click(); [...document.querySelectorAll('[role=radio]')].find(e=>e.innerText.trim()==='x1').click();
```
2. Check that the trigger text reads "Video · 720p · 8s … x1" and the box says "will use 5 credits".
3. Image mode is `R('Image')` + x4.

## Start frame (video, Frames mode)
**Reload the project page first** if the Start/End slots are pre-filled; their cancel icons don't respond to clicks.
```js
window.__pb=()=>{let p=document.querySelector('[aria-label="Settings trigger"]'); for(let k=0;k<5;k++) p=p.parentElement; return p;};
window.__setStart=async(name)=>{ const s=[...__pb().querySelectorAll('button')].find(b=>b.innerText.trim()==='Start'); if(!s) return 'no start btn'; s.click(); await __sleep(1000);
 const inp=[...document.querySelectorAll('input')].find(i=>i.offsetParent&&i.getAttribute('aria-label')!=='Search'&&i.type!=='file'); __setInput(inp,name); await __sleep(1500);
 const opt=[...document.querySelectorAll('button,[role=option],li')].filter(e=>e.offsetParent&&e.innerText&&e.innerText.trim().startsWith(name)); opt[0].click(); await __sleep(900);
 const add=[...document.querySelectorAll('button')].find(b=>b.offsetParent&&/Add to prompt/.test(b.innerText)); if(add){add.click(); await __sleep(700);} return __pb().innerText.slice(0,30); };
```
The prompt box text starting with "cancel swap_horiz End" means the start frame is set.
- Space submissions about 10 s apart (sleep inside the JS) to stay clear of "We noticed some unusual activity".
- If that bot check appears, **stop**: don't push past it.
- After submitting, read the tile list:
```js
[...document.querySelectorAll('[role=group]')].filter(g=>g.offsetParent).slice(0,20).map(g=>(g.getAttribute('aria-label')||'').slice(0,40)+' :: '+g.innerText.replace(/\n/g,' ').slice(0,90))
```
- "Failed / Audio generation failed": reword the audio line. Don't ask for "no voice"; ask for ambience or a short line instead.
- "Prominent people" is a false flag: reword, e.g. "the hairstylist in the start frame, an everyday salon owner".

## Downloading
```js
// image tiles (newest first): index k
window.__dlTile=async(idx,q)=>{ const t=[...document.querySelectorAll('img')].filter(i=>/Tile/.test(i.alt))[idx]; const r=t.getBoundingClientRect();
 t.dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true,clientX:r.x+r.width/2,clientY:r.y+r.height/2,button:2})); await __sleep(600);
 const mi=()=>[...document.querySelectorAll('[role=menuitem]')]; mi().find(e=>/Download/.test(e.textContent)).click(); await __sleep(700);
 const o=mi().find(e=>q.test(e.textContent)); o.click(); return o.textContent.trim(); };
// for(k=0..3) await __dlTile(k,/1K/)  -> then: bash scripts/get_stills.sh PROJECT m_a m_b m_c m_d
// video tiles by Flow's title (role=group aria-label)
window.__dlGroup=async(label)=>{ const g=[...document.querySelectorAll('[role=group]')].find(g=>(g.getAttribute('aria-label')||'').startsWith(label)&&!/Failed|%/.test(g.innerText));
 g.scrollIntoView({block:'center'}); await __sleep(400); const v=g.querySelector('video,img')||g; const r=v.getBoundingClientRect();
 v.dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true,clientX:r.x+r.width/2,clientY:r.y+r.height/2,button:2})); await __sleep(700);
 const mi=()=>[...document.querySelectorAll('[role=menuitem]')]; mi().find(e=>/Download/.test(e.textContent)).click(); await __sleep(700);
 mi().find(e=>/1080p/.test(e.textContent)).click(); return 'ok'; };
```
**One video at a time:** run `await __dlGroup('<title>')`, then `bash scripts/get_clip.sh PROJECT C1`. That waits for the 1080p upscale and moves the file. Then do the next clip.

## Prompt patterns that worked
- **Sophia talking clip:**
  > Sophia, the woman in the start frame - keep her face, hair, <outfit> and the <set> exactly as in the start frame, identity locked. <shot + performance>. Static camera. Female voice, mid-30s, warm, clear and confident, neutral West-Coast American accent, crisp and well-paced, no long pauses. She says exactly, word for word: "<LINE>" Audio: only her voice and soft room tone, no music. No subtitles, no captions, no text anywhere in the frame.
- **B-roll:**
  > Keep <subject/set> exactly as in the start frame. <one simple action>. Static camera / gentle push-in, cinematic, photorealistic. Audio: <ambience>. No subtitles, no readable text.
- **Start-frame stills (image mode):** ingredients are the face reference + a **face-free crop** of the outfit reference + a passing room still.
  - For a close-up: "Straight zoom-in of the image of …, now a chest-up close-up".
  - For a two-person shot, describe the second person fully (age, hair, clothes) so they come out clearly different.
