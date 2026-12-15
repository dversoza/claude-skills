---
name: ig-stories
description: Save Instagram stories in original quality from the user's own signed-in Chrome into a local archive, then keep only the ones about a given event. Use when the user asks to download, save, back up or archive Instagram stories from a list of accounts or from their story tray, to check for new stories since the last run, or says "check again", "there are new ones", "save the stories from @x". Needs Claude in Chrome. Not for feed posts, reels, highlights, or accounts the user cannot see.
---

# Instagram stories archive

Saves stories the user can already see in their own Chrome. The page hands media addresses straight to a small local program; the addresses never pass through the conversation. Stories expire 24 hours after posting, so treat a request as time critical.

Never type a password or a code. If Instagram shows a login page or a security check, stop and tell the user. Each story viewed shows the user as a viewer on that account; say so once.

## Files

`scripts/walker.js` runs in the Instagram tab and records what the browser fetched. `server.py` receives the list on 127.0.0.1 and downloads the files. `build.py` turns the parts into one file per story: the original, plus an H.264 copy of each video. `triage.py` compares a batch with the archive and files the chosen stories.

## Run

Pick a work folder and an archive. The archive holds `originais/` and `videos-compativeis/`. Shell variables do not survive between Bash calls: note the work folder this prints and write the literal paths in every later command.

```bash
W=$(mktemp -d); mkdir "$W/raw"; (nohup python3 -I ~/.claude/skills/ig-stories/scripts/server.py "$W/raw" 47811 > "$W/receiver.log" 2>&1 &); sleep 1; echo "$W"; cat "$W/receiver.log"
```

The log must show `receiver pid N port 47811`. An "Address already in use" error means an older receiver still holds the port: find it with `pgrep -f server.py` or `netstat -anv -p tcp | grep '\.47811 '`, and stop it only if this session started it or the user agrees. Keep the pid; it is what you stop at the end.

Open `https://www.instagram.com/` in a new Claude in Chrome tab. Read the tray to see who has unseen stories. The list is virtualized, so collect while scrolling and keep one map across the whole scroll:

```js
const seen=new Map(); const grab=()=>document.querySelectorAll('[aria-label*="tory by"]').forEach(e=>{const m=e.getAttribute('aria-label').match(/tory by ([^,]+)(.*)$/); if(m&&!seen.has(m[1].trim())) seen.set(m[1].trim(), /not seen/i.test(m[2]));});
```

Install the walker: paste the whole of `scripts/walker.js`, then set the state and start it. A label is a letter, the run's date and hour as `MMDDHH`, and a two-digit index, for example `t12142001`. The date keeps file names unique across runs, and each account needs its own label. A label that starts with `u` uses the wider window `igwin0u`, for accounts never walked before.

```js
sessionStorage.setItem('ighelp','('+igMain.toString()+')()');
sessionStorage.setItem('igwin0','2026-12-14T19:30:00-03:00');   // time of the last run
sessionStorage.setItem('igwin0u','2026-12-13T19:30:00-03:00');  // 24 h back
sessionStorage.setItem('igwin1','2026-12-16T00:00:00-03:00');
sessionStorage.setItem('igq', JSON.stringify([['account_a','t12142001'],['new_account','u12142002']]));
sessionStorage.setItem('igres','[]'); sessionStorage.setItem('igstore3','[]'); sessionStorage.setItem('igstate','running');
const s=document.createElement('script'); s.src=URL.createObjectURL(new Blob([sessionStorage.ighelp])); document.head.appendChild(s);
```

Each account is a page load, which drops the script. Poll with batches of about twelve pairs of "wait 7 s" and this snippet. Keep a batch under two minutes or the tool call times out.

```js
if(!window.__igRunning){const s=document.createElement('script');s.src=URL.createObjectURL(new Blob([sessionStorage.ighelp]));document.head.appendChild(s)} 'left '+JSON.parse(sessionStorage.igq||'[]').length+' stored '+JSON.parse(sessionStorage.igstore3||'[]').length+' state '+sessionStorage.igstate
```

When the state is `done`, hand the list to the receiver, at most 100 stories at a time. `igsent` remembers how far the hand-over got.

```js
const st=JSON.parse(sessionStorage.igstore3); const from=Number(sessionStorage.igsent||0); const part=st.slice(from,from+100); sessionStorage.setItem('igsent', String(from+part.length)); setTimeout(()=>location.assign('http://127.0.0.1:47811/#'+encodeURIComponent(JSON.stringify(part.map(i=>({label:i.label,urls:i.urls}))))),300); 'sending '+part.length+' of '+st.length
```

Wait until `raw/summary.json` lists those labels (`jq '[.[].label]|unique|length'`). If stories remain, navigate the tab back to `https://www.instagram.com/` and run the snippet again.

Then build, compare and file:

```bash
python3 -I ~/.claude/skills/ig-stories/scripts/build.py WORK/raw WORK/built > WORK/build.log
python3 -I ~/.claude/skills/ig-stories/scripts/triage.py new WORK/built ARCHIVE
```

Read `WORK/built/sheet.jpg`, decide which numbers belong to the event, and keep them. The last folder gets a copy of only the new ones, for the user to review.

```bash
python3 -I ~/.claude/skills/ig-stories/scripts/triage.py keep WORK/built ARCHIVE REVIEW_FOLDER 1 3 5-12
```

Finish: close the tab, stop the receiver by the pid from its log, and delete the work folder. It holds other people's stories that were not kept.

## What goes wrong

A long walk can lose its tab. On walks above about 50 stories, hand over what is stored partway through; the queue survives, so clear `igtried` and re-inject after returning to instagram.com.

In `build.log`, a video with `verified` false is suspect: the player's duration matched no downloaded part, so the file may be a neighbouring account's clip. Walk that account again. `verified` null means the walker recorded no duration, so the check did not run.

`triage.py keep` copies nothing if a pick is out of range or if the archive already holds a different file under the same name. Give the account a new label and build again.

Accounts that repost each other's stories yield byte-identical files under two names. That is expected, not an error.

The receiver accepts only https addresses on Instagram's media hosts (`python3 scripts/server.py --selftest` checks this). Any web page can reach the port while it runs, so stop it when the run ends.

A photo story with music arrives as a silent 5 to 20 second video with the sound as a separate part; `build.py` joins them when the lengths differ by under 1.5 seconds.

A result string that looks like `a=1; b=2` is blocked by the browser tool as cookie data. Return JSON or plain words.

The tray shows about 120 accounts at a time and refills as stories are viewed. Read it again after a walk to find accounts that surfaced.

Do not drop an account because its handle looks like a business. Wedding vendors and guests with professional accounts were missed that way once. Ask the user which vendors took part.
