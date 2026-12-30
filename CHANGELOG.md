# Changelog

Versions follow Python's PEP 440. Each release starts with "Breaking changes". Each breaking change says what to use instead. Changes to `coach_v1` views and the ask TFS tool come first.

## 0.1.3, 2026-12-30

TFS now checks each morning if today's plan still fits, and sends the notifications you choose to your phone. Today, Training and Body also show recovery time, last night against your own normal, sleep needed tonight, personal records and VO2 max for your age. Report bugs on GitHub Issues.

### Added

- A morning check. Once a day TFS looks at last night's sleep, HRV and resting heart rate, yesterday's session, missed sessions and your training load, without using AI. When something stands out, it asks Claude Code for a plan change and keeps it as a coach suggestion. Your plan changes only when you tap.
- A morning message on your phone. Turn on Allow notifications in Settings from the TFS app on your Home Screen, opened through Tailscale. Tap the message to see the numbers and change or keep the plan. The text is encrypted for your phone before it goes through the phone maker's push service.
- Notifications when a new workout syncs and when an app stops syncing. Settings has a switch for each kind, and TFS asks once on a phone that can show them.
- Names for your devices. Tap a device in Settings to rename it.
- An Overnight card on Today. It places last night's sleep, HRV, resting heart rate, breathing rate, blood oxygen and wrist temperature beside your own normal band.
- A Recovery time card on Today, with how far cardio and strength have recovered and when each is ready.
- How much sleep you need tonight, on the Sleep page and the Sleep tile.
- Personal records on the Training page, for your most trained lifts and your runs.
- VO2 max for your age and sex. Add your birth year in Settings to see it.
- Tailscale setup in the browser. Pair a phone walks through each step and shows the code after the last one.
- Arrows on the week card move one week back or forward.
- When TFS runs with no window, it starts again after a crash. After 5 crashes in 10 minutes it stays off and writes why in `keep-running.log`.

### Changed

- The morning check also reads breathing rate, blood oxygen and wrist temperature.
- A missed session now goes into the morning check, so its suggestion comes the next morning.
- A suggested strength change shows its working sets.

### Fixed

- The resting heart rate, HRV, weight and VO2 max tiles stopped before today, and Sets by muscle could miss sets, once a person had a long history. They now show the newest days.

### Known gaps

- Notifications need Tailscale, TFS on your Home Screen and a computer that is on. The new workout and connection messages have not been tried on a real phone.
- The morning check asks only Claude Code for a plan change.
- Tailscale setup in the browser has not been tried against a real approval page.
- Importing an Apple Health export has not been tried with a real multi GB file.
- Polar and Withings have not been tried with a real account.

## 0.1.2, 2026-12-25

TFS now has a dashboard with Today, Training, Body and Food pages, a welcome screen that plans your first week, coach suggestions you review and save, food logging, lab reports, a phone app that moves with your finger, and Polar and Withings. Report bugs on GitHub Issues.

### Added

- New `coach_v1` views. `coach_v1_workout_minutes` gives one row per minute of a workout with its heart rate, speed, altitude, power and cadence. `coach_v1_meals`, `coach_v1_meal_items` and `coach_v1_food_days` hold confirmed meals and daily food totals. `coach_v1_lab_results` holds confirmed lab results. `coach_v1_pending_proposals` lists open coach suggestions.
- When a planned session this week is missed, TFS waits for your workout apps to sync, then asks your AI tool in the background for a fix and keeps it as a coach suggestion. Background questions get read-only access.
- A welcome screen for new people, in calm optional steps. You give your first name and town, say what you are training for in your own words, and connect your apps and AI tool. TFS waits for app data, then asks your AI tool for a first week, which may also set your goal. You check the week and Save it.
- Coach suggestions open from a button next to Settings. Each change shows its sport, its name and the old value struck through. Tap a change for its distance, time and the apps it sends to. Swipe a change left, or click Drop on a computer, to drop it after a confirm. Save applies only the changes left. Dropping the last change dismisses the suggestion, with Undo for 5 seconds. A forecast for a saved goal shows its new range with the old one struck through. A suggestion for a day that has passed says so.
- The dashboard greets you by first name above the plate. It shows sunrise and sunset, worked out on your computer. When you switch weather on, it adds the current temperature from Open-Meteo, asked at most once an hour.
- Settings has a You group for your first name, town and the weather switch. TFS looks up your town through Open-Meteo only when you ask, and keeps a coarse position rounded to a tenth of a degree.
- Polar connector. Connect your own Polar AccessLink client in setup to import workouts, sleep and stages, nightly HRV, steps, active energy, weight and VO2 max every hour.
- Withings connector. Connect your own Withings app in setup to import weight, body fat, lean mass, height, sleep and stages, steps, active energy and workouts every hour.
- Connect apps and AI tools from the dashboard on your computer. Settings lists connected ones first, with each company's own logo.
- Pair a phone app from the dashboard. TFS publishes its automation page and shows a code to scan.
- The installer asks where to set up. Press Enter to set up in your browser, or type `t` to set up in the terminal. Without a terminal to ask in, it picks the browser. `python -m tfs setup --browser` starts TFS with phone access on, asks Windows once for the firewall rule and opens the welcome.
- Pair a phone in Settings shows a one-time code that lets a phone open the dashboard on home Wi-Fi. With Tailscale Serve set up, it shows the TFS address as text and as a code instead, because the Tailscale login already lets your own phone in. `POST /api/phones/pair` backs it.
- The first-week plan from the welcome can include a forecast for its new goal, saved with the goal and week.
- Log food from a photo or a sentence. Your AI tool estimates each food. Fix portions, then Confirm. On days with confirmed meals, TFS meals replace imported food totals.
- A Food page with today's calories and macros, each meal, glucose when present, a 7 day grid and a 30 day line. Today gets a Food card when there is recent food data.
- Upload a lab report as a PDF or photo. Your AI tool reads every marker as printed. Check each row, fix what is wrong, and Save. Results show under Body, Blood, Labs.
- A Labs page that leads with the markers outside their printed range and how far out each one is. Every marker is listed A to Z with search, and opens its results over time against the printed range.
- Appearance in Settings shows your own goal plate at the top, live. Theme is a System, Light and Dark switch, and Plate colour is a row of four swatches.
- A planned strength session opens a sheet with its day, its size, the synced Hevy routines and its last send. Send queues the same approved delivery a coach suggestion would.
- A planned session opens as one card: its size in big numbers, then each step or exercise. A run shows its shape, with only the hard parts in your plate colour. A lift lists every set with its weight and reps, and marks warm-up, drop and failure sets. A finished workout does the same.
- Disconnect an app from Settings. TFS forgets its secrets, turns the source off and drops sends that have not started. Imported records and sessions already in the app stay, and the plan can still change. Polar also removes TFS from your account.
- Settings has an Automatic updates switch and a Forget all phones button, on the computer's own screen only. A phone on Tailscale cannot reach them, or connect and disconnect apps. `POST /api/settings/auto-update` and `POST /api/phones/forget` back them.
- Weather and town name credits are link rows in About.
- The dashboard has four pages: Today, Training, Body and Food. A sidebar holds them on a computer and a tab bar on a phone. On a phone, Today shows your week, then compact tiles for sleep, food and trends.
- A "+" button opens Log a meal and Lab report. Pushed pages such as Labs and Settings have a round back button, and Escape goes to the same place.
- The Body page shows every stored body metric as a tile. Each opens a chart with a This period card: the period before, the change, the lowest and highest day and weekday bars. Night vitals show your normal as a band. Hover, tap or focus a reading to see its date and value.
- Food, Body and Training share one date control at the top right. Today shows the latest readings. Other periods, such as the last 30 days or custom dates, show each metric's average and fill Training's cards with that period.
- A Sleep page draws each night from bedtime to wake, with stages, awakenings, heart rate while asleep, and the spread of your bedtimes and wake times. Heart rate has a day view in 10 minute averages with workouts shaded.
- Training shows training load, weekly running distance for 12 weeks and your recent workouts. Search your exercises beside the lift chart. Before any workout syncs, Training shows which apps it waits on.
- Each recent workout opens its own page: totals, heart rate zones, recovery, weather, pace, heart rate, climb, cadence, power, running form, the route and km splits. A lift with no heart rate uses the watch readings taken during it.
- TFS reads second by second workout readings from Polar and Garmin FIT files and from Health Auto Export workouts. Health exports add running power, stride length, vertical oscillation and ground contact time.
- Health Auto Export adds resting energy, distance, flights climbed, exercise and stand time, daylight, walking speed, step length, breathing rate, blood oxygen, wrist temperature and breathing disturbances. New automations send every stretch of a night with its stage.
- A full screen 2026 recap opens from the sidebar: your year's totals as a story, each compared with something everyone knows.
- The weather line shows the current UV index.
- A toast draws its check as it arrives. Your first meal and a week with every session done get confetti. The dashboard notes what synced since your last visit.
- Settings marks an app that has stopped sending data with a red dot.
- Apple Health imports respiratory rate, blood oxygen, wrist temperature and breathing disturbances.
- Log a meal opens on your recent meals. Tap + to log one again. A photo sets the time it was taken. Swipe a food row left to remove it.
- New routes: `GET /api/body` and `GET /api/training`, both with optional `start` and `end`, plus `GET /api/body/{metric}`, `GET /api/body/sleep_asleep/night`, `GET /api/body/heart_rate/day`, `GET /api/training/workouts/{id}`, `GET /api/training/recap`, `GET /api/food/recent` and `POST /api/food/meals/{id}/again`. `POST /api/proposals/{id}/save` takes an optional `drop` list of change numbers.
- On a phone, This week shows the done and planned amount for each sport, then seven days with a mark for every session. Tap a day to see its sessions. A done session opens its workout. A planned one shows every exercise or run part, why your coach picked it, and Send to Hevy. On Today it takes the place of the session and week tiles.
- The dashboard on a phone moves with your finger. The tab bar's highlight follows it, buttons grow under it, and sheets pull down and close with a throw. Pages slide in, and a swipe right goes back to where you were. A tab you have opened comes back at once with its last numbers. They stay in memory only. With Reduce Motion on, things change at once.
- Your coach can plan rest days. Only a planned rest day says Rest, and a day with no plan stays blank. A rest day is never missed and counts in no total.
- When a phone cannot reach TFS, the Home Screen app and Safari show a full screen page with the TFS icon in your plate colour and Try again, in place of the browser's error. It says Can’t reach your TFS, with a Tailscale download link, when Tailscale is off or the computer is asleep. It says TFS isn’t running when the computer answers but TFS is stopped. It works after one visit to the Tailscale address. It does not run on the computer's own screen or on home Wi-Fi.
- The Home Screen app opens Today, Training, Body and Food from the last data when your computer is off, with the time of the last sync under the title. It needs the Tailscale address and one visit with the computer on. You can read but not change anything. The phone keeps at most 40 answers, each for at most 7 days. The Labs page, your profile, uploads, settings and keys are never kept, but Today's short lab summary is. A phone you remove erases its copy the next time it reaches your computer. A browser tab keeps no data.
- Apple Health export in Settings and Welcome takes the export file, on the computer or straight from your iPhone, so you no longer need `tfs import`. It shows how much is copied, then the month it is reading, newest first. Once the file is copied you can close TFS and the import finishes on the computer. `POST /api/apps/{name}/import` backs it.
- An open dashboard that loses TFS shows the same full screen when a page has nothing to show, in place of “Load failed”. A page that already has data keeps it, with one line that says it is the last data TFS sent. It loads again by itself when you come back to the app or the connection returns. The computer's own screen only ever says TFS isn’t running. A meal, photo or lab report that does not send stays there, ready to send again.
- The first time TFS opens in a phone browser, a sheet recommends adding it to the Home Screen, with the steps for Safari or Chrome. It never shows on a computer or once TFS runs from its icon. The Add to Home Screen row in Settings stays.
- Settings lists each device that opened TFS through Tailscale, with its system and when TFS last saw it. On the computer, Remove takes a device off the list and stops it from opening TFS, even while it is on Tailscale. It sees a This device was removed page. Only the computer's own screen can remove a device, through `POST /api/devices/{node_id}/remove`.
- Settings has a switch to start TFS when you sign in to your computer. It is off until you turn it on, and TFS then runs with no window. `tfs stop` stops TFS.
- What's new opens once after an update, over Today. A small release has one page with Done. A big one has pages with Continue and a progress bar. Someone who skipped versions sees only the newest notes. A new install starts with them read. Reading them on the computer or a phone marks them read on both. `GET` and `POST /api/profile/whats-new` back it.
- A connected app in Settings opens to its logo, the time of its last data and what it sends, with the last day of each.
- Each session in a plan can carry its own coach note, marked with the coach's star.
- Browser sign-in works with providers that grant one long-lived token without a refresh token, and with providers that wrap token replies in their own status.

### Changed

- The ask TFS tool lists only open coach suggestions. Saved and dismissed ones drop out.
- The Health Auto Export metrics automation sends one summary a minute and keeps sleep stage by stage, so a long history export stays small and nights still show awakenings.
- An Apple Health export imports newest month first. Your recent days show on the dashboard first, and setup opens it on them while older years keep importing.
- Every button that waits on the server shows a spinner and says what it is doing.
- Settings sits in two columns that stack on their own. On a phone the groups keep their order.
- When your details do not load, You keeps its rows, says Not loaded and offers Load again.
- Training shows the week card too.
- Welcome, meal and lab errors use the notice card.
- Floating controls use a glass look. Cards and the plate stay solid. Without blur support, or with Reduce Transparency on, controls are solid.
- Every sheet has a toolbar with close on the left and confirm on the right, and a large title. Sheets use the page colour with white cards. The page behind stays still, and on a phone the keyboard pushes the sheet up.
- Today's week card moves to next week once this week has no sessions left.
- Dashboard changes need a write header sent from the dashboard's own address. Other pages get a refusal and nothing runs.
- Phones use one TFS address. When Tailscale Serve is set up, the phone setup page, its Health Auto Export automations and the start banner use the Tailscale address only, at home and away. Home Wi-Fi is used only without Tailscale. The automations are called TFS metrics and TFS workouts. To move older automations, run setup, tick Health Auto Export, add both automations again, then delete the older TFS automations in Health Auto Export.
- Setup recommends adding TFS to your phone's home screen, with the steps for iPhone and Android.
- Importing a year of history is about 4.6 times faster.
- With no forecast yet, the plate's big number is the days left to your goal. Week tiles and totals show whole minutes.
- A past session TFS cannot confirm reads Unconfirmed, never Planned.
- Drop, meal delete, Disconnect and lab report delete ask first in one shared confirm.
- Controls, tiles and rows share one press and hover motion. Hover tints show only with a mouse or trackpad. Tooltips use the reverse of the page colours. The first page of a visit brings its cards in one by one. Reduced motion skips all of it.
- The plate's moving colours start from a new look each visit.
- Pairing a phone says when the Windows firewall would block it, instead of showing a code that cannot work.
- When a delivery, schedule or fetch fails, the log names the error class. It still leaves out the message, so tokens and paths stay out of the log.
- On a phone, sheets, buttons, alerts, switches and the tab bar use iOS 27 sizes. The page name shows small in the top row once the large title scrolls away, and a tap on the open tab goes back to the top.
- A finished workout's heart rate and pace read against your earlier workouts with the same name, with your normal range drawn on the graph. Time asleep, walking speed and step length read against normal too.
- The calorie average leaves out today, which is not over yet.
- A card with no data shows empty tiles and a button to connect an app. A week with no sessions shows a message to copy for your coach, on a computer too.

### Fixed

- A workout that two apps recorded shows once when both started within 10 seconds, even if one app kept running after you finished.
- An automatic update that finds setup running tries again ten minutes later, instead of waiting for the next day's check.
- When an app's reader changes, its data stays on screen during the reread, and only rows that changed are written.

### Known gaps

- On Mac and Linux, starting TFS at sign-in was checked by running its sign-in entry, not by restarting the computer.
- Tailscale setup is terminal only.
- Importing an Apple Health export has not been tried with a real multi GB file.
- Reading photos and PDFs needs an AI tool that can read files. Screens say so when the connected one cannot.
- Older lab results are drawn against the latest printed range.
- Polar and Withings have not been tried with a real account. Polar shows only workouts uploaded after you connect, up to 30 days back.

## 0.1.1, 2026-12-03

TFS now updates itself, connects to WHOOP, Oura, COROS and Ultrahuman Ring directly, and reads food and blood glucose totals. Report bugs on GitHub Issues.

### Breaking changes

- Over Tailscale, only your own Tailscale login can open the dashboard and send pushes (#310). Other people on your tailnet now get a refusal. Each person runs their own TFS instead.
- Automatic updates are on. To keep updating by hand, run `python -m tfs update --auto off`.

### Added

- TFS updates itself (#364). It checks for a stable release at start and every 24 hours, verifies its SHA-256 and installs it. While TFS runs, it installs only when no AI tool is using TFS on Windows. If the new version does not start within 2 minutes, TFS reinstalls the previous one, restores the database backup it made before the update, skips that release and says so once in the terminal and the dashboard. Settings shows whether automatic updates are on. Pre-releases still update by hand.
- Shared browser sign-in for connectors. TFS opens the browser, checks the reply on its own address and refreshes tokens before they expire. A rejected refresh turns the source off and shows the command to reconnect.
- WHOOP connector. Connect your own WHOOP app in setup to import sleep, sleep stages, HRV, resting heart rate and workouts every hour.
- Oura connector. Connect your own Oura app in setup to import sleep and stages, heart rate, HRV, steps, active energy, profile weight and workouts every hour.
- COROS connector. Sign in to COROS in setup to read workouts, laps, sleep, HRV, resting heart rate and steps every hour.
- Ultrahuman Ring connector. Connect with a personal API token in setup to read sleep totals and stages, nightly HRV, resting heart rate, heart rate samples and steps.
- Daily totals for food energy, protein, carbohydrates and fat, plus average blood glucose, from new and saved exports.

### Changed

- The README is shorter, with pictures of each feature.

### Fixed

- A workout recorded by a watch with many laps keeps all its lifting sets (#311). Lift progress, sets by muscle, strength load and the Overview set count use the same rule.
- `python -m tfs update` tells you to finish or exit setup first, instead of timing out while setup waits for a phone scan (#332). Automatic updates wait until setup ends.
- Two upgrades that overlap no longer write to the same backup file (#331).

### Known gaps

- Updating from 0.1.0 is manual one last time: run `python -m tfs update`. From 0.1.1 on, TFS updates itself.
- WHOOP, Oura, COROS and Ultrahuman Ring have not been tried with a real account. The COROS workout ID and time format are unverified.
- An automatic update that finds a release while setup runs waits until the next day's check.
- Home Wi-Fi traffic is not encrypted. Use Tailscale for encrypted phone viewing.

## 0.1.0, 2026-12-03

The public beta. It ships the 0.1.0rc1 release candidate unchanged. The notes below list everything since 0.1.0a3.

## 0.1.0rc1, 2026-12-03

The first release candidate of 0.1.0, the public beta. It adds a Settings page, dashboard viewing on your phone over home Wi-Fi by scanning a QR code, a guided setup that imports your Apple Health history before the dashboard opens, a rewritten coach skill, Hevy sends and a Garmin connector. Report bugs on GitHub Issues.

### Breaking changes

- TFS runs as `python -m tfs` from its own Python environment. Install Python 3.12 or newer from python.org first. Windows Smart App Control blocks the unsigned `tfs.exe` launcher, and the python.org interpreter is signed. To migrate from 0.1.0a3 or earlier, stop TFS, close your AI tools and rerun the installer. Your training data stays where it is. The wheel is named `training-for-something-engine`, so older updaters leave it alone.

### Added

- Install through your AI tool. The README has a one-paragraph prompt to paste into Claude Code, the Code tab in Claude Desktop or the Codex app. It installs TFS and opens setup in its own window, or tells you which app to use if it cannot run commands.
- Setup guides your first Health Auto Export import (#344). The phone page walks through health metrics, then workouts, and the manual export of your full history. Setup confirms each upload and waits until TFS has imported the history before it opens the dashboard. A file with a few unreadable rows still opens it.
- The coach skill reads your goals, limits, plan and source coverage before it advises. Its weekly review counts every session once, whether imported, reported in chat or marked done. New guides cover building a plan, one clear recommendation, a hard week, checking research before citing it, and how to write every reply.
- Settings page. A gear in the bottom right corner opens it. It lists each app and AI tool with its logo and live status, one row per paired phone, the TFS version, and a System, Light or Dark switch. The page changes no data.
- View the dashboard on your phone over home Wi-Fi. Scan a QR code once and that phone stays paired. The home Wi-Fi listener serves the dashboard only to paired phones and shows other devices a scan page. TFS stores only hashes of codes and tokens. `python -m tfs phones forget` removes every paired phone. Push routes keep their bearer token.
- `python -m tfs start` prints a QR code of the phone dashboard link. Setup offers private phone viewing through Tailscale, keeps any routes you already use, and shows Health Auto Export automations for both home Wi-Fi and Tailscale by QR code. A reading that arrives through both routes counts once.
- The Overview reads on a phone in one column. The week keeps all seven days in one row, and tapping a day opens its sessions.
- Garmin connector. It reads activities, sleep, HRV, resting heart rate, steps, weight and VO2 max with a Garmin Connect Personal API key.
- Approved strength sessions are sent to Hevy (#185). `add_session` and `change_session` take `send_into` to send a session into a Hevy routine you pick, and the preview shows its title in `send_into_titles`. `coach_v1_app_targets` lists your Hevy routines after each sync, and `coach_v1_plan_items` has `send_into_json`. An update keeps the routine's title and folder. Removing a session sent into a routine you picked leaves the routine as it is. The approved job pins the routine version you reviewed, so a later Hevy edit stops the send with a conflict. At the free routine limit, you can pick an existing routine instead.
- Setup adds TFS to 9 supported AI tools. It checks each tool's server list first, so a rerun shows TFS connected and adds nothing.
- Setup runs in a guided order. It starts TFS once before apps, so pushes land while it runs. It runs one real Hevy sync after you save the key and reports how many records it stored. It asks for your goal once, then waits for the first reading, names what arrived and ends with the phone pairing QR code and an optional away-from-home Tailscale step. Setup prints the next step under the start banner.
- Setup picks apps and AI tools from arrow-key checklists. Connected apps start ticked with their last data, and the rest say what they need. Found AI tools start ticked. Yes or no questions use arrow keys, and a spinner names each step that takes time.
- Setup includes your goal in the message to paste into your AI tool. Type it once. Setup asks for no date or target and saves no goal itself.
- On Windows, setup asks for admin approval to add or repair its own firewall rule, TFS home Wi-Fi, for TCP 47824 on private networks and the local subnet. It changes no other rules. If Windows blocks Python on home networks, setup skips the admin prompt and the Wi-Fi codes and offers Tailscale. `python -m tfs start` says which case applies.
- `python -m tfs update` installs the newest release after checking its SHA-256, then starts TFS again if it was running (#287). On Windows it stops its own helpers and continues while your AI tools stay open. If it stopped a helper, it asks you to restart your AI tools. An AI tool left open on Mac or Linux asks you to restart it. A helper that will not stop leaves TFS unchanged and names its AI tool.
- `python -m tfs start` checks GitHub for a newer release at start and every 24 hours. The terminal says "TFS {version} is ready. Run python -m tfs update." once per version, and the dashboard shows it with a copy button. Set `TFS_NO_UPDATE_CHECK=1` to turn the check off.
- Before an update changes your database, TFS saves a copy in the `backups` folder of the data folder and keeps the 2 newest (#288). `python -m tfs start` prints the path.
- The dashboard opens on your latest workout before you set a goal, with a first-run panel that shows the next step and a copy button (#286).
- Sets by muscle card. It counts working sets per week from the muscle tag on each Hevy exercise and skips warmups. `coach_v1_sets_by_muscle` shows the same counts to your AI tool.
- Lift progress card. It picks your most logged weighted exercise and charts heaviest weight and weekly volume, with an exercise picker.
- TFS keeps sleep stages, deep, core, REM and awake. The sleep card splits each night's bar into them, with the times on hover.
- Lean body mass, waist, BMI and height come in from Apple Health and Health Auto Export, with their unit and source. Length units convert to cm.
- `python -m tfs start` fetches each enabled source every hour.

### Changed

- The medical note appears once per conversation, when a question touches injury, illness, medicine or a clinician's targets, instead of on every health answer. Emergency guidance is unchanged.
- Overview cards share the goal plate's colour and one type scale. The week card shows done, planned, today and missed sessions as distinct tiles. A planned session counts as missed 12 hours after its day ends, when every enabled source is in contact and no workout arrived that day. The sources view has `last_contact_at` for that check.
- The Overview has no sidebar. Content is centred, at most 1440 px wide.
- A full Apple Health export imports in about 4 minutes on a hard drive (#318). It took about 79 minutes before. A large first import needs about 2.5 GB of free disk space while it runs.
- Reprocessing after a reader change rereads only files still on disk. Records from files that are gone stay, and their dates are rebuilt.
- The web server limits each request to 15 minutes, answers 503 past 20 requests in progress, and cancels requests still running 10 seconds into a stop (#69).
- Dark mode raises the faintest text to 4.5:1 contrast.
- The Windows install command saves the script as a file before it runs. A rerun waits for AI tools that use TFS to close. The command downloads to a unique temp file, runs it only if the download worked and removes only that file.

### Fixed

- Windows setup keeps offering the home Wi-Fi QR code when a Python firewall block only covers another port, protocol or network (#25).
- Expired pairing and setup links show a page that explains what to do, and a Wi-Fi check page confirms your phone reached TFS.
- The phone push URL that setup prints no longer gets a 421 on Windows and Linux. The server accepts the computer's own IP addresses (#275).
- Rerunning the Windows install line while an AI tool runs `python -m tfs mcp` no longer leaves every `tfs` command broken.
- A conflicting `tfs` MCP entry is named in setup, and its contents are not printed.
- Garmin setup skips empty pages and no longer turns the source off.
- Setup turns the Hevy source off when its first fetch fails.
- A Save takes under 1 second while a full export imports, also on a hard drive (#35).
- The update backup step never prunes the backup it just made, and names each backup from its own schema version (#291).

## 0.1.0a3, 2026-11-24

The third alpha of 0.1.0. It adds guided setup and a one-line installer. Expect bugs and breaking changes before 0.1.0.

### Added

- One-line install for Mac, Linux and Windows. It installs uv if you do not have it, installs the newest TFS release, then runs `tfs setup`. Run the same line again to update.
- `tfs setup` connects TFS to Claude Code and Codex, then walks you through each app you pick. For Apple Health export you drag the file onto the window. For Hevy you paste your API key. For Health Auto Export you scan one QR code, and your phone opens a page with a button for each automation.
- `tfs start` turns on the home Wi-Fi listener when an app that sends from your phone is connected, so you no longer need `--home-wifi`.

## 0.1.0a2, 2026-11-24

The second alpha of 0.1.0. It adds the dashboard and the morning scores. Expect bugs and breaking changes before 0.1.0.

### Added

- Dashboard: `tfs start` serves the Overview on this computer. It shows your goal plate, this week's sessions, the last 7 nights of sleep, and trend cards for resting heart rate, HRV, weight, VO2 max and training load against your own normal range. Your AI tool saves the layout, so changing it needs no rebuild.
- Scores: readiness, and training load per day from strength, cardio and effort. Effort load reads workout effort from Health Auto Export.
- Day facts for HRV, body fat and VO2 max.
- Your AI tool can save a forecast for each goal, and goals take any type, such as a mountain climb.
- A 60 second scheduler. The morning rules it will run come next (#211, #212).

### Breaking changes

- The `preview_undo` and `undo` tools are gone. To take back a saved change, approve a new change that does the opposite, such as `remove_session` for an added session or `move_session` back to the old date.
- The `report_delivery_deleted` action is gone. When a removed session cannot be deleted in an app, TFS gives the person a task to delete it there and forgets the link. TFS does not check the app. The `resolved_by_version` and `resolution` columns are gone from `coach_v1_deliveries`. Read `manual_action=delete` for the open task.

### Changed

- Install with `uv tool install <wheel URL>`, using the command on the release page. The wheel includes the built dashboard, so you need no Node and no git. It puts `tfs` on PATH with no virtual environment to activate. CI builds each release wheel and attaches it to the release. Contributors run `uv sync`, and `uv.lock` pins every version.

### Known gaps

- Sending plans to Hevy is built but turned off until it passes a check on a real account (#185).
- Effort load does not yet read the Apple Health export (#208).
- Not yet checked on real devices: a full Apple Health export (#26), Health Auto Export through Tailscale Serve with the phone locked (#24), a phone reaching the computer by name on Windows and Linux (#25), the plugin in Claude Code and Codex (#27), a yes in the AI tool's permission prompt saving a change (#28), and background AI runs on a Mac (#30).
- The home Wi-Fi listener has no limit on total request time or requests in progress (#69).

## 0.1.0a1, 2026-11-19

The first alpha of 0.1.0, the first public version. Expect bugs and breaking changes before 0.1.0.

### Breaking changes

- The ask TFS tool runs on the official MCP Python SDK. The tool schemas are generated, so their JSON layout differs. Tool names, arguments and results do not change. A failed call returns plain text that starts with `Error executing tool`, where it returned a JSON object with an `error` key.
- App keys moved to a `.env` file in the data folder. Run `tfs connect` again for each app.

### Added

- Your data in: import an Apple Health export, receive Health Auto Export pushes from your phone and fetch Hevy workouts. A workout recorded by two apps counts once. Daily steps, energy, sleep, resting heart rate and weight count each moment once.
- Commands: `tfs start`, `tfs connect`, `tfs import`, `tfs sync`, `tfs status` and `tfs mcp`.
- A crash during an import, push or sync loses nothing and stores nothing twice. Rebuilding from saved files gives the same data as live imports.
- Ask your coach: the TFS plugin for Claude Code and the TFS skill for Codex. Your AI tool reads workouts, sets, laps, daily totals, goals and plans through the local ask TFS tool and a read-only SQL reader.
- Plans: save goals, training limits and planned sessions from your AI chat, with a preview before each save and undo after. Imported workouts are matched to planned sessions.
- Design documents: the HLD, the code map and the plan items, proposal actions and metrics specs.

### Known gaps

- Sending plans to Hevy is built but turned off until it passes a check on a real account (#185).
- Not yet checked on real devices: a full Apple Health export (#26), Health Auto Export through Tailscale Serve with the phone locked (#24), a phone reaching the computer by name on Windows and Linux (#25), the plugin in Claude Code and Codex (#27), and a yes in the AI tool's permission prompt saving a change (#28).
- The home Wi-Fi listener has no limit on total request time or requests in progress (#69).
