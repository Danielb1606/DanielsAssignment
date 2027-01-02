# Daniels Macro Recorder - notes for Claude

Read this before changing anything, and update it in the same commit as each change.

## What it is
Dan's macro program (was "Daniels Assignment", his class project, renamed in 2.0.0). General keyboard/mouse
macros + recording, plus a Flasks page specialised for flask automation on a PoE-style UI (screen/colour/image
detection -> key presses). It's a general macro tool, not cheating software: only raise it if a request is
itself about getting past anti-cheat/detection. Python 3.12, Tkinter, OpenCV/NumPy, mss, pynput, ctypes.
One-file PyInstaller exe `DanielsMacroRecorder.exe`, released by GitHub Actions (repo
`Danielb1606/DanielsMacroRecorder`, old name DanielsAssignment redirects) when `__version__` in
daniels_assignment.py changes. Each release also carries a copy named `DanielsAssignment.exe` so 1.x
self-updaters (which look for that asset name) can update to 2.x. Python module/file names kept
(daniels_assignment.py, daniels_assignment_data\) so settings carry over. In Dan's Workshop it's the
`daniels-assignment` tile at `apps\Daniels Macro Recorder\` (the hub renames the old folder + exe).

## Layout + themes (2.0.0, Dan picked layout "A")
- Sidebar pages: Flasks, Macros, Watches (= triggers, own Start/Stop since 2.1.0), Activity (log), Settings. Footer status line.
  Profile + Program window bar above every page. Last page remembered (settings.last_page).
- 5 themes in themes.py (graphite = default, neon, arcane, ember, terminal); chosen on Settings, saved as
  settings.theme; the app rebuilds itself (`app.restart` -> launch() loop). gui.apply_theme fills the colour
  /font globals (BG, PANEL, GOLD, ... FONT_FAMILY, MONO) that every widget uses.
- **Dan's rule: every change must work in ALL themes.** Never write literal colours or font names in the UI -
  add a name to every theme in themes.py (test_macros.py checks all themes define every name). Pictures drawn
  with cv2 use `hex_bgr(<theme name>)`. Text on GREEN/ORANGE/RED = ON_COLOUR (dark in every theme).
  Tall dialogs scroll (ScrollBody) with their buttons fixed at the bottom; ask_text = themed name prompt.

## Macros (2.0.0) - macros.py (engine, no Tk) + macro_ui.py (pages/dialogs)
- Stored per profile in config "macros" (PROFILE_KEYS). A macro: id, name, on, start {type, key, block,
  only_in_window, repress}, steps.
- Starts: none (Run now only), press (run once), toggle (loop until pressed again), hold (repeat while held),
  sequence (press steps / hold steps repeated / release steps). Pressed again while running: restart
  (default) / stop / ignore / queue.
- Steps: key (tap / down / up, hold range), click (button, tap/down/up, double), move, scroll (v/h), wait
  (min-max random), text (VkKeyScanW scan codes, Unicode fallback), repeat (count or forever), if (cond ->
  then / else), wait_until (cond, timeout, then 'if it gives up' steps, optionally stop), run (another macro,
  depth guard 12), stop.
- Picture search (2.2.0): check kind "image" = "Picture anywhere in area": `pic` (PNG in
  profile_dir()/macro_pictures/, `save_picture`), search `box`, `similarity` (default 85 % alike), `shape_only`
  (greyscale), `sizes` (also 90-110 % sizes). `find_picture` = cv2 TM_CCOEFF_NORMED, best spot anywhere in the box,
  so near-identical pictures still score high (test: brighter + changed pixels + noise = 95 %). Sets the found spot
  (FOUND_KINDS) for 'Where a colour / picture was found'. Flat-colour grabs are refused (picture_detail < 3).
- Start type "when" = "When a check becomes true (automatic)" (2.2.0): start.cond (any check kind), every_ms
  (250), rearm (default on: starts again only after the check was false), only_in_window. MacroManager.auto_check
  runs on its own thread (start_auto, 50 ms ticks, idle unless such a macro exists); the run gets the check's found
  spot. No hotkey (NO_KEY_STARTS = none, when). Respects Macros ON/OFF.
- Mouse positions per step: game window / screen / relative / found spot (last 'colour anywhere' / picture match) /
  where the mouse is.
- Colour checks: pixel, area colour % (op + value), colour anywhere (min pixels; sets the found spot),
  picture anywhere (see below), an existing watch/globe reading. HSV matching for real colours, RGB tolerance for greys. NOT option.
  Colours picked from the screen (ScreenPick), typed as hex, or Live pick (hotkey_pick grabs under the mouse).
- **All output = SendInput hardware scan codes** (Dan: other input types didn't press in the window).
  Mouse via SendInput ABSOLUTE|VIRTUALDESK. Held keys/buttons are released when a macro stops.
- Hotkeys: RegisterHotKey when the macro blocks the key (the game doesn't get it); low-level hook only for
  pass-through keys and mouse buttons (Mouse 3/4/5), installed only while needed.
- Own input tag (2.0.1): every SendInput from this app (flask KeySender + macros WinOutput) carries
  dwExtraInfo = core.OWN_INPUT; the hook ignores exactly those. Input from OTHER programs (Steam Input,
  controller mappers, remote desktop, Claude's computer use) counts like Dan's own keyboard/mouse - that's how
  Claude tested the recorder and mouse hotkeys on Dan's PC. Never go back to ignoring all "injected" input.
- Screen picks for "whole screen" use the MAIN monitor only (Dan has an ultrawide + a second monitor; the
  whole virtual desktop made the picture too small to pick pixels) and hide this app first. The picker window
  is as big as the screen allows. Dialogs open centred over the app (`center_over`).
- Safety: hotkey_panic stops every macro and releases everything. Macros do NOT follow F8/window-in-front/
  town mode; per-macro "only when the game window is in front" (default off). Macros ON/OFF switch.
- Recorder (hotkey_record or ● Record): keys, clicks, scroll on; mouse path off by default (Settings).
  Minimises the app and puts the game in front; clicks on the app itself aren't recorded; releases whose
  press came before recording are dropped. events_to_steps merges taps/clicks/scroll, keeps waits.
- New hotkeys never take a key the user already uses - hotkeys, flask keys, watch keys, macro keys
  (get_settings picks a spare; never plain F12, Windows reserves it). The App saves the picked keys once on
  first start so they never move later. hotkey_clash refuses keys a flask/watch presses.
- Engine rules (from the 2.0.0 test round - keep them):
  - Taps/clicks always send their up, even when stopped mid-way (try/finally); every run ends with
    release_held(), however it ended. Recordings that end with a key down get its release added.
  - MacroManager.stop never joins from hotkey/hook threads (a slow hook callback gets the hook removed by
    Windows); only stop_all waits briefly. stop_all blocks new starts while it runs.
  - Every loop pass takes >= 10 ms (`_pace`), repeated log lines once per run (`say_once`) - no 100% CPU.
  - "Run another macro (don't wait)" carries a chain: a macro is never re-started by one it started.
  - Runs use a deep copy of the macro and remember their own mode (editing while running is safe).
  - A macro that presses its own start key goes through the hook (RegisterHotKey would eat its presses).
  - 'Only when the game is in front' decides starting only; stopping always works.
  - Watch/globe readers are re-read after any save_config (core.SAVE_REV).
  - timeBeginPeriod(1) so waits are exact on Windows; relative moves are done as exact absolute moves.
- Pausing hotkeys (typing a key into a dialog): `app.pause_hotkeys(on)`; the stop-all key keeps working.
  Key capture always un-pauses (dialog closed, page changed, 15 s timeout).
- `app.reload_cfg()` whenever the config is re-read: the Macros page edits lists inside self.cfg.
- The App's `_tick` always reschedules itself, even after an error.
- Hotkey registration retries (HOTKEY_RETRIES x HOTKEY_RETRY_S, ~30 s) before saying a key is taken: after a
  self-update the old copy still holds every hotkey for a moment (2.0.1 came up with NO working hotkeys).

## Watches run on their own (2.1.0 / 2.1.1, Dan's choice)
- Each watch (= trigger) is started / stopped INDIVIDUALLY on its card (▶ Start / ■ Stop, green outline while
  running) - Dan: "just like how I can turn some flasks off". Stored per watch as `running` (remembered: started
  watches carry on when the app reopens, `_sync_watches` 1.5 s after start). The old `enabled` flag stays True
  (the editor's Enabled row is gone). New / old watches start STOPPED.
- One engine runs them (`gui.WatchEngine`): a FlaskReader on `core.watch_only_cfg(cfg)` with just the running
  watches + a FlaskController with every slot "off". `App._sync_watches()` runs it exactly while >= 1 watch is
  started, and restarts it on any change (start/stop, edit, calibrate, profile, window, settings).
- Bar above the cards: status ("RUNNING: Life, Mana · waiting: town mode") + "■ Stop all".
  `hotkey_watches` (default NONE - Dan: new things get no hotkey unless he sets one) pauses / resumes them all
  (`watches_suspended`, not saved).
- The flask engine (Start / F7) no longer runs watches (triggers=[]); Flask Start needs a flask set up. Flask
  Test mode still shows watch readings ("would press").
- What holds them is Dan's choice (Settings page -> Watches): `watch_follow_pause` (F8, and the program looking
  dimmed) and `watch_follow_town` (town mode), both default on; `triggers_need_belt` still applies. Implemented
  as `FlaskController(external_hold=...)` -> `App._watch_hold()`; F8 also pauses running watches when the
  flasks aren't running (`app.paused_all`).
- The Settings page scrolls (ScrollBody with max_h=0 = fill mode).

## Globe only (2.3.0)
- Per flask, with a globe link: "Only press when the globe is low" (`globe.only` -> slot_opts globe_only) skips the
  role's own rule (life/mana 'when full', quicksilver rotation, utility upkeep): only the globe presses it. With
  'press again after' = the flask's duration it isn't pressed again until that time has passed (Dan's mana setup:
  below 50%, again after the flask's duration, checks_per_second 5).

## Import / export (2.3.0) - setup_io.py
- Settings page -> Import / export. Export = the profile as JSON text (settings, flasks' roles/delays/globe numbers/
  while-running, watches' keys/numbers/running, macros). Import = paste -> Check (apply_setup on a COPY: lists every
  change + notes, refuses unknown keys / bad values with a plain message, nothing applied) -> Import (backup
  `before_import_<time>.json` in the profile folder, save, reload everything). Calibration (boxes, colours, pictures)
  never travels. Watches and macros are matched by name; new ones are added (watches stopped + uncalibrated).
  Chat code fences around the JSON are accepted. Format documented at the top of setup_io.py - Claude writes
  setups for Dan in this format. Keep apply_setup in step with any new setting / field.

## Profiles (1.10.0, Dan picked "option C")
- Each profile = a complete setup: window_title/size/origin, bar_rgb, slots (boxes, roles, delays, globe links,
  timer strips) and triggers, in `daniels_assignment_data/profiles/<pN>/profile.json` + its pictures.
  Shared in config.json: settings (hotkeys, timing, Advanced), compact_pos, tested, `profiles` [{id,name}],
  `active_profile`, `last_for_window` {title: id}. `load_config()` merges shared + active profile;
  `save_config()` splits them again. `profile_dir()` = active profile folder (all ref/edits paths use it).
- Auto-pick (`pick_profile`): exact window title beats "title contains" (PoE1 "Path of Exile" is inside
  "Path of Exile 2"), then longer title, then the active profile, then the last one used for that window.
  The app re-picks when a matching window opens/closes (checked every ~3 s while idle) and at Start/Test;
  a profile picked by hand is kept while its own window is open. WindowLocator.find prefers an exact title.
- Profile bar at the top: list + ⋯ menu (new empty, new copy, rename, delete - asks first, never the last one).
- Migration of the old single setup: everything -> p1 (named after its window); items whose box doesn't fit
  p1's window_size (calibrated in a bigger window) -> p2 "Other window (bigger)" with their pictures; the old
  flat pictures are kept in `before_profiles/`. A one-time note explains it.
- Trigger/globe calibration stores the profile's window_size if it has none yet.

## Behaviour (Dan's requirements)
- Each slot has a role (click the flask's name on its card): Life / Mana (use when FULL, Instilling Orb style),
  Quicksilver (quicksilvers take turns, one running at a time), Utility (use when FULL and its timer strip
  shows under `refresh_below`% left, default 10, judged against the longest the strip has been), Not used.
  Stored as `kind` / `refresh_below` per slot in config.json. Dan's current belt: 1 life, 2 mana,
  3 utility, 4-5 quicksilver. Town mode only counts quicksilver failures.
- Hard rule (Dan): a flask whose timer strip still shows >= its `refresh_below`% (default 10%) is NEVER pressed,
  by any rule (globe link, use-when-full, utility) - `_still_running`; also blocked for ~1.5 s after a press
  until its strip appears. Only works for flasks with a timer strip box (quicksilver/utility).
  Per flask Dan can override it: Settings for flask N -> While it's running -> "Can be used even while it's
  running" (`use_while_running`); the ~1.5 s after-press guard still applies (no double presses).
- Dan's rule: EVERYTHING should be customizable. Every internal number lives in ADVANCED (Settings -> Advanced…,
  saved in settings, applied via apply_advanced on get_settings). Add new tunables there, never as fixed constants.
- Globe repeats: first press waits the flask's random delay; each next press is queued at the moment the previous
  one fires, exactly a random 'press again after' min-max later (again_ms / again_max_ms), skipped if the globe
  recovered. So 0.2 s really means 0.2 s.
- Globe 'press again after' is the real minimum gap for globe presses (no verify wait, no main cooldown); the
  1.5 s after-press guard only applies to strip flasks in 'wait' mode. Real gap = setting + check spacing
  (1/checks_per_second) + the flask's random delay.
- A globe-linked flask is pressed when its normal rule fires (life/mana: when full) OR the globe is low.
- Per flask (name menu → Settings for flask N…): own press delay range (`delay_min_ms`/`delay_max_ms`,
  else the main 150-300 ms), and an optional globe link (`globe`: box + colour like a trigger, `below` %
  chosen by Dan, `again_ms` repeat while still low, ref image `globeN_reference.png`). A linked flask is
  pressed when its normal rule says so OR the globe is below `below`% (Dan's choice: full OR globe low).
- Every check takes ONE screenshot of the rectangle covering all areas (flasks, strips, triggers, globes),
  4 checks/s by default; presses fire at their exact scheduled time between checks.
- 4 checks/s; random 150-300 ms delay before a press (professor's requirement); key hold random 20-90 ms;
  keys sent as hardware scan codes (SendInput), pynput fallback.
- Calibration GUI: draw boxes, click the liquid colour, Similarity slider (default 55), shape/box modes,
  auto-find flasks 4/5 and reuse of the previous calibration; review screen with Fix buttons.
- Town mode: only quicksilver failures count (>=2 distinct quicksilvers); waits quietly for a loading
  screen; manual flask use or F9 also ends it. Pause detection by dimmed screen.
- Town mode by hand (1.9.5): F9 / the "Town mode" button (shown while running) turns it ON and OFF.
  Turned on by hand (`town_manual`) it stays on - no loading screen, probe or manual flask use ends it - until
  turned off by hand. `fails_for_town` 0 = never turns on by itself.
- Automatic town mode switch (1.9.6): setting `auto_town` (default on). "Auto town mode" tick box next to the
  Start/Pause buttons changes it live (saved straight away), also in Settings -> Timing and town mode.
  Off = town mode only by hand.
- Hold reasons (1.9.4): `hold_reason` says why nothing is pressed (town mode, F8, belt not seen, program dimmed);
  logged once, and a low trigger's card shows it ("LOW 37% · town mode (F9)").
- Window size (1.9.11): boxes that don't fit inside config window_size (calibrated at another resolution, e.g. PoE2
  at 2560x1440 vs PoE1 at 2560x1080) are skipped by FlaskReader (`outside` list, logged at Start); empty crops
  never crash (was "OpenCV resize !ssize.empty()" error box).
- Hold log (1.9.10): each kind of hold is logged once (key, e.g. "belt"), the same kind at most every 30 s; the belt
  line reads "Flasks waiting (triggers still work): ..." unless triggers_need_belt.
- Painted-only areas (1.9.9): if no colour was clicked (liquid_points empty, area made with Paint/Box in), the
  colours come from the painted pixels (`seeds_from_area`, dark->bright seeds) and painted rim/glass that doesn't
  match is left out. Before, such a trigger read 0% forever (Dan's Life trigger).
- Triggers work on their own (1.9.8): uncalibrated flasks are skipped (blank reading, `calibrated=False`, never
  pressed by their own rules, ignored by the belt check). Start/Test need at least one flask OR one trigger set up.
- Belt check only counts calibrated flasks whose role isn't "Not used" (1.10.1); a Not used card shows NOT USED.
- Belt check (1.9.7): fewer than `belt_min_flasks` (Advanced, default 3) flasks recognised = belt hidden -> flasks
  wait, but TRIGGERS KEEP PRESSING (Dan's life/mana triggers stopped at 0-4% because the belt wasn't seen).
  Setting `triggers_need_belt` (default off) makes triggers wait too. Hold log names unrecognised flasks + match %.
- Globe-linked presses ignore the flask's own reading (full/empty/visible) and never count as failed presses (1.9.3).
- Triggers: press a key when a colour disappears (default Q, fire below 20%, re-arm above 50%,
  repeat every random 200-600 ms), all editable.
- Hotkeys F7/F8/F9 by default, changeable, with modifiers. Start button green, Stop red.
- Self-update: rename-swap of the running exe with handshake + rollback (updater.py).
- Report a problem button zips logs/config for Claude.

- Colour picking: a click seeds only from nearby pixels that match the clicked one (`_seed`); a magnifier
  (`Loupe`) shows the exact pixel. Optional hand fixes (`HandFix`): Paint in/out (brush 1-3 px, click and hold)
  and Box in/out, stored per area as `<key>_edits.png` (0 none, 1 add, 2 remove; key slotN / triggerN / globeN),
  applied on top of the colour pick by `apply_edits`, ignored if the area's size changes. Painted-out pixels show
  dark red. FULL = top 15% of the (fixed) liquid area still >= 60% matching, so decorations must be kept out of it.

## Icons
- Red flask (Dan's pick). Taskbar sizes (<=48 px) are the flask alone with a thin dark outline, no dark tile,
  so it fills the taskbar slot; larger sizes keep the tile. Dan's rule: the taskbar icon must match the app's
  picture in Dan's Workshop (assets/app_daniels-assignment.png there).

## Timer strip only (1.11.0)
- Per flask (name menu -> "Track by timer strip only…"): `strip_only`, `bar_box`, `strip_bgr` (clicked strip colour).
  No flask picture: `StripModel` reads just the strip (active/remaining vs longest seen); SlotReading.strip_only.
  Not counted by the belt check, presses not verified by picture. `_still_running` applies to strip-only flasks
  whatever their role. Pressed by a colour/globe link, or as Utility (kept running: pressed when the strip is
  under refresh_below, no FULL needed). Card shows STRIP ONLY / RUNNING n% / READY.

## Card pictures (1.10.2)
- Idle: cards show what's in each flask box NOW (`grab_slot_pictures`, one small grab of the boxes' area, every
  ~1.5 s, only while this window is visible). Window not open -> the saved calibration picture, labelled
  "saved picture". No picture -> a labelled empty tile ("not calibrated" / "outside the window - recalibrate"),
  never black or an old picture. Running/test: live crops; flasks without one get the labelled tile.

## Performance
- Hotkeys use Windows RegisterHotKey (WinHotkeyListener, own message-loop thread) - no global keyboard hook,
  so other keystrokes never pass through the app (the pynput hook could add input lag to the client).
  Registered keys are taken by the app (the client no longer receives F7/F8/F9). pynput only as fallback.
- Flask/trigger previews redraw only while the window is visible; ~every 2 s when another program is in front.

## Working with Dan
- Before bigger changes, show suggestions/examples to pick between. Small fixes: just do them, mention after.
- Speed: push and reply without waiting for the build; screenshots only for new screens.
- Never delete whole repos.

## Checks
`python test_macros.py` (macro engine, recorder, themes) also runs in CI.
`python test_offline.py flasks.png` and `python test_updater.py` (both run in CI before the build).
