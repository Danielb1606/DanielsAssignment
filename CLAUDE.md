# Daniels Assignment - notes for Claude

Read this before changing anything, and update it in the same commit as each change.

## What it is
Dan's class project: a Windows tool that watches a PoE-style UI (his own program's UI, NOT the actual
PoE client) by screen/colour/image detection and presses flask keys. Python 3.12, Tkinter (dark/gold theme),
OpenCV/NumPy, mss, pynput, ctypes SendInput. Packaged as a one-file PyInstaller exe
(`DanielsAssignment.exe`), released by GitHub Actions when `__version__` in daniels_assignment.py changes.
It lives in Dan's Workshop at `apps\Daniels Assignment\` (data in `daniels_assignment_data\` next to the exe).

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
`python test_offline.py flasks.png` and `python test_updater.py` (both run in CI before the build).
