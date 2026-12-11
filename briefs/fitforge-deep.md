# Deep All-Screen Audit Brief: FitForge

Read `AGENT_BRIEF.md` first for tools, screenshot discipline, accessibility checks, and the final `report.md` + `findings.json` format.
Follow this deep checklist systematically in order so you test **every FitForge screen and mechanic** without getting stalled on any single control.

## Pacing & Anti-Stall Rules
- Spend at most **2–4 actions per screen section** so you complete the entire checklist within ~45 actions (`results/<persona>/01.png` onward).
- If any tap or network step stalls twice, record it as a finding with its screenshot number and immediately move on to the next checklist section (using **Explore without signing in** if sign-up blocks, or switching tabs via bottom navigation).
- Personas in **guest / fast mode** (`malik`, `felipe`, `carlos`, `mei`) should verify Welcome reachability, tap **Explore without signing in**, and test Profile afterward; all other personas should run **Get Started -> Create Account -> 4-step Onboarding**.

## Ordered All-Screen Checklist

### Screen 1–2: Welcome, Registration & 4-Step Onboarding
1. On **Welcome**, inspect layout (no clipped "Context-Aware AI Coach" card). Scroll if needed on small/large-font screens to confirm **Get Started** and **Explore without signing in** are visible and `>= 48 dp` in `screen.py`.
2. In **Create Account** (for full sign-up personas), type your persona name (verify keyboard autocorrect does **not** corrupt names like `"Grace"` -> `"Grave"`), use a unique email (`<persona>_deep@example.com` if `success+<persona>@simulator.amazonses.com` is already taken), check legal terms/privacy link visibility, and complete all **4 Onboarding steps** (*Body Metrics* incl. Target Weight, *Primary Fitness Goal*, *Weekly Activeness*, *Preferences & Plan*).

### Screen 3: Home Dashboard (`Today`)
1. Verify Calorie / Macro ring labels, Steps card, Hydration card, Body Weight card, and active **5-Day Hybrid Split** hero card render without mid-word truncation at your persona's font scale.
2. Tap the **Edit step count** pencil icon, save a step count, tap **+250 ml** and **-250 ml** hydration buttons, and verify live updates.

### Screen 4–5: Train Hub, Split Planner & Active Workout (`Train`)
1. Open **My Split**, verify a split day's header (e.g. `Wed · Legs & Core`) matches its listed exercises, then tap **Start Day Workout** (or **Start Workout** from `Today`) and confirm the active split header & vertical exercise list match (no mismatched Chest exercises when Legs & Core is selected).
2. Scroll to the bottom of the exercise list and verify the final exercise row clears the floating bottom dock.
3. Start an exercise, tap **Log Set** immediately on the **first tap** with default values (without changing steppers or starting the timer first), confirm **Logged Sets (1)** increments immediately without UI layout shift, test the rest timer **+30** / play button briefly, then complete or close the workout.

### Screen 6–8: Eat Tab, 230-Item Catalog & Food Macro Scanner (`Eat`)
1. Verify the bottom tabs cleanly scroll above the dock, search an Indian dish (e.g. `paneer`, `roti`, or `idli`), and open **Scan Barcode**.
2. In **Barcode Scan**, enter `999888777666` (or `8901063010123`) manually -> inspect either the fetched product or the `Not Found` quick-save form -> save & log (and verify re-looking up the saved barcode returns a cached hit cleanly).
3. Switch to **Snap Meal**, enter a meal hint (e.g. `roti, dal, paneer`), tap **Analyze Meal**, verify Indian household portion chips (**1 katori**, **1 roti**, **100 g**, **1 whole egg**) appear and standalone plain curd is **not** suggested, then tap **Log All Items** and confirm the meal diary updates.

### Screen 9–11: Progress, AI Coach & Profile / Legal
1. Open **Train -> Progress**, inspect the Volume / Overload charts and log a quick **+ Weigh-In** body weight entry.
2. Open **Coach**, send a quick prompt (e.g. via a prompt chip), and verify the AI Coach response renders cleanly above the composer.
3. Tap the **Profile & Settings** gear icon from `Today`, check **Body & Nutrition Targets**, open **Privacy Policy & Terms of Use**, and confirm **Delete Account & All Data** button is present (do not finalize deletion unless testing deletion explicitly, or verify confirmation dialog appears and cancel).

### Resilience Check
- Switch away from the app (`KEYCODE_HOME`) or toggle back and relaunch (`am start` / app icon), then confirm previously logged steps/hydration/meals/workout sets persist cleanly via SQLite and local storage.

## Final Report Requirements
Write both `results/<persona>/report.md` and `results/<persona>/findings.json` using the Write tool:
- Include a **Screen Coverage** line inside `report.md` listing which sections (`1-2`, `3`, `4-5`, `6-8`, `9-11`, `Resilience`) you tested.
- List every layout clipping, autocorrect issue, unresponsive control, touch target `< 48 dp` (checking `screen.py` output), or functional bug with exact screenshot numbers and severities (`blocker` / `major` / `minor` / `cosmetic`), plus a score `/10`.
