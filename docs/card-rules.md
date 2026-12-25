# Card rules

The rules for the dashboard shell and every card on it. Each card ticket adds its own rules here.

## Type

Plus Jakarta Sans for everything, with tabular figures on numbers. The font files ship inside the package under `dashboard/src/fonts/`, with their licence (SIL Open Font License). The page makes no request to any outside server.

| Style | Size / line height | Weight | Tracking |
|---|---|---|---|
| number | 34 / 0.95 | 700 | -4% |
| title | 19 / 1.1 | 700 | -1% |
| body | 15 / 21 | 400 | -0.5% |
| caption | 12 / 16 | 400 | 0 |

The number a card or tile leads with uses `.big-number`. Its unit is a `span` inside it, in muted body text. Smaller numbers keep their unit in muted caption text.

A reading outside its normal band says “↑ Above normal” or “↓ Below normal” in bold caption text. A tile puts the words under its number. A reading inside its band says nothing, and neither does a tile showing an average.

## Shell

1. From 900 px a sidebar holds Add, Today, Training, Body and Food, then coach suggestions, the recap and Settings at the bottom. Below 900 px a tab bar holds the four pages, with Add beside it. The page is at most 1440 px wide.
2. Each page opens with its large title. A pushed page has a round back button above it. Every control has a visible focus ring.
3. The page uses the appearance saved on this device. System follows the device setting. Light and Dark set a fixed theme before the page paints.
4. A place with nothing in it shows the shared empty view: an icon, a title and at most one action, centred. A page that TFS refuses to load shows its own words the same way.

## Settings

1. Settings starts with a round back button with a left chevron. The title sits beside it, vertically centred. Below 900 px the title sits under it, and the top row works as on every phone page. Groups appear in this order: You, Appearance, Apps, AI tools, Phones and About.
2. Each group has a title above one card. Rows are 44 px tall, with a label on the left and a muted value on the right. No lines separate rows; spacing alone groups them.
3. Appearance has a segmented System, Light and Dark control and a row of plate colour swatches. The goal sets the default colour, and a pick stays across goal changes. Apps and AI tool rows open the same connect sheets as the welcome. Phones gives the command to forget all pairings.
4. Apps and AI tools show a 6 px decorative dot before the muted status text, under the name. “Connected” and “Last data” use `var(--goal)`. All other states use `var(--faint)`. Hide the dot from screen readers.
5. Apps and AI tools rows are 64 px tall with a 36 px logo, the name over the state, and a chevron. Each paired phone has a row with a phone tile, device kind and any known system version and pairing date. With no pairs, Home Wi-Fi reads “None”.

## Phone

Below 700 px, cards fill one column with 16 px page margins. The goal name and date sit above the road, followed by the forecast and Today rows.

Below 900 px the top row stays on screen while the page moves under it: back on a pushed page, then the coach and Settings. Each page opens with its large title. Once that title has scrolled past the row, its name shows small in the middle of the row. The page fades out behind the top row and the tab bar. A tap on the open page's own tab scrolls to the top.

The week card is the same on Today and Training. Under its title, one line gives done of planned for each sport. Below it, seven days sit on one row, each with its weekday, date and one small mark per session in its tile look. A busy day makes the row taller, so no session is hidden. Tap a day to pick it. Today starts picked, or in any other week the first day with a session.

Under the row, each session of the picked day is a full-width tile with its name, amount and minutes. A missed one says "Missed". A done session opens its workout. Any other opens a sheet with every exercise or run part, the coach's reason and the app it can go to. A picked day with no session says "Rest" if the plan holds a rest day, "Nothing planned" from today on and "No sessions" before today.

This week with no session and no planned rest shows the shared empty view at every width, "No sessions this week", with a button that copies a message for the coach. Any other empty week reads "No sessions" and has no button. On Today with no goal the button shows once, on the first-run panel where that is on screen.

Hover details must also open on tap. Give each touch target at least 44 px in both directions. On a 320 px phone the seven days are narrower than that, and stay 82 px tall.

## Colour

| Part | Light | Dark |
|---|---|---|
| Page | `#f5f5f7` | `#0a0a0b` |
| Text | `#1c1c1e` | `#f5f5f7` |
| Muted text | `#6b6b70` | `#a2a2a9` |
| Lines | `#e5e5ea` | `#2c2c2e` |

Every card takes one goal colour from the layout's plate, orange with no plate: orange `#FF9500` light and `#FF9F0A` dark, blue `#007AFF` and `#0A84FF`, green `#34C759` and `#30D158`, purple `#AF52DE` and `#BF5AF2`. Deeper, lighter and tint shades are worked out from it, never picked by hand. Text on a goal fill is dark for orange and green and white for blue and purple.

## Surfaces

1. Two surfaces only: the page and the card.
2. No shadows on any surface.
3. A card has the card fill (`#ffffff` in light, `#1c1c1e` in dark), a 1 px line edge, a 20 px radius and 24 px padding (16 px on phones).
4. The one main card of a detail page uses `.lead-card`, which glows in the goal colour. No other card does.

## Grid

1. Cards sit in two columns with a 12 px gap, and 24 px under the plate. The week card spans both columns.
2. Cards in one row share one height.
3. No orphan tiles. Tiles on a short last row grow to fill it, so a lone tile spans the full width and no row has an empty gap.
4. While the page loads, empty cards keep their size so nothing jumps.
5. When TFS cannot be reached and the page has no data, one screen covers the app and says why. With data, the last data stays up under a muted line.
6. A card type the page does not know is skipped and logged in the console.

## Goal plate

1. The plate sits above the cards, full width, at least 42 percent of the screen height, with a 20 px radius and no shadow.
2. The background is an animated mesh gradient from `@paper-design/shaders-react`, pinned to one exact version. With reduced motion on, the gradient stands still.
3. Each goal colour is a fixed set of colours: orange `#5A1E00 #FF8A00 #C2453A`, blue `#071F4A #0A7BFF #1E8FA0`, green `#0B3324 #2FBF5A #2A8A80`, purple `#24093E #B04FE0 #5257D6`. A shade layer of the darkest colour sits over the gradient so pale text passes 4.5:1.
4. Three groups sit on the gradient with no cards and no takeaway sentence. The forecast with its range and the goal mark is at the top left. The Today rows, in the order the layout lists them, are at the top right. The timeline runs along the bottom: goal name and date together at the right above the line's end, "Week N of M" and "N days to go" below it at each end.
5. The forecast number is 96 px, 700 weight. All other text uses the type scale.
6. No forecast shows "No forecast yet". A row with no value today shows "No data". No plan items hides "Week N of M".
7. Week 1 is the week the plan starts. M is the weeks from the plan start to the goal date, rounded up.

## First-run panel

1. While no goal is saved, the panel sits where the plate goes. Once any goal exists the panel is gone.
2. It uses the plate itself in the default colour, orange: the same gradient, shade, size and white text. Its three groups fill the plate's three places.
3. Top left, where the forecast sits: "Your latest workout", the duration as the 96 px number with "min", and under it one line with the type, date and source app, such as "Run · Wed 25 Nov · Hevy". With no workouts the number is replaced by "No workouts yet" in the number style. It never shows a zero.
4. Top right, where Today sits: "Next step", one row "Set your first training goal in your AI tool", then a solid white "Copy first message" button with dark text, the one solid shape on the plate. The button copies a generic first goal message and reads "Copied. Paste it into your AI tool." for 2 seconds. The terminal message includes any goal you typed in setup. If the copy fails, the message shows as text under the button.
5. Along the bottom, where the timeline sits: one caption line per turned on app with no records, "Waiting for the first data from {app}." A phone app adds "Keep the TFS window open." Nothing shows there when no app is waiting.

## This week card

1. The card spans both columns. It shows Monday to Sunday, one column per day, today's column marked. It opens on this week, or on next week once this week has no planned session left and next week has one.
2. Two round arrows at the right of the title row, the same ones the date control uses, move one week back or forward. The title reads This week, Last week, Next week, or the dates of any other week. Back stops at the week of the first workout or planned session. Forward stops at the last week with a plan, and never before this week. The old week stays up until the new one arrives. A week that cannot load leaves the old one up with the reason under the title. The Training date control does not move this card.
3. Each session is one tile. Its height follows its time. The tile shows the session name and its amount with the sport's unit: km for run and ride, m for swim, sets for strength. Time shows only in the hover, which also opens on keyboard focus. A click opens the same workout or sheet as on a phone.
4. Tiles tell the states apart by look. A done session fills with the goal colour: strength is hatched, ride is the deep shade, swim the light shade. A planned session is grey. A planned session today is outlined in the goal colour. A missed session has a dashed outline and reads "Missed".
5. A sport with no unit, or a session with no distance or sets, shows minutes.
6. A done session counts its own distance, or every set it holds. A workout matched to a plan item shows once, on that item's tile. A workout with no plan item is its own done tile.
7. A planned session with no matched workout is missed 12 hours after its day ends. Until then, and while any enabled source is stale or a workout with no sport family arrived that day, it stays planned. A missed session still counts as planned.
8. A rest day the plan holds says "Rest", unless a session is on it. Any other day with no session is blank under its date.
9. A column on the right shows sessions done this week, like "3 of 8 sessions". Under it each sport shows done of planned with a bar, like "22 of 78 km". With no plan item that week the count is only the sessions done, and a sport with nothing planned shows only what is done, like "7.2 km", with no bar.

## Sleep card

1. The headline is the average hours asleep over the last 7 nights, like "7 h 35 min a night". With no night in the 7 it says "No data".
2. One row per night, oldest first, ending today: weekday, a bar in the goal colour and the time. Today's weekday is in the goal colour. A night belongs to the day the person wakes up.
3. A night with no data says "No data", has no bar and stays out of the average.
4. A dashed line marks the saved sleep goal, labelled like "8 h goal". With no saved goal there is no line.
5. A night with sleep stages splits its bar into deep, core, REM and awake, left to right, in shades of the goal colour with awake in grey. The bar is as long as all its stages together. A stage the source left out has no part. A night without stages keeps the plain bar.
6. Hovering or focusing a night with stages shows its date, time asleep and its deep, REM and core time.

## Trend card

1. One component draws resting heart rate, HRV, weight, VO2 max and training load: the value, a line over the shaded normal band, a dot on the latest reading, and the band edges as the only y labels. The stretch of line outside the band uses the goal colour from the layout's plate, orange with no plate.
2. The chart shows the 30 days ending today. A day with no reading is empty. Readings are joined by a line when they are 1 day apart for resting heart rate and HRV, and up to 14 days apart for weight and VO2 max. Weight and VO2 max also show a dot on each reading.
3. The band is the readiness rule: the median of the previous 42 days from the same source, plus and minus the spread, with at least 21 of those days. A day with no band draws no band and the line still shows.
4. Training load never shows load points. The line is the last 7 days over the usual week, with the band at 0.88 to 1.1. The value reads like "+16% last 7 days vs your usual". State words are Below normal, Normal and Above normal.
5. Training load has one part each for Cardio, Strength and Effort. A part shows only when its first load day is 28 or more days ago and its usual week is above 0. Cardio also needs heart rate on at least 3 in 4 of the workouts in the 35 days it looks at. Chips show only for two or more parts, in that order, and the card opens on the layout's `first` part, else Cardio, else the first part that shows. A card with no part, or a metric with no reading, is left out.
6. The hover shows the date, the day's value and the band's low and high, and opens on keyboard focus.

## Sets by muscle card

1. The headline is the number of working sets this week, like "21 sets". With none it shows the shared empty view, "No sets this week".
2. One row per muscle, most sets first: name, a bar in the goal colour scaled to the top muscle and the count. A muscle with no sets has no row.
3. Only the primary muscle of each exercise counts. Warmup sets do not count. An exercise with no muscle tag counts under "other".

## Lift progress card

1. The picker lists exercises with weight in at least one working set in the last 90 days. It ranks them by working set count and uses each exercise's template id. It opens on the saved exercise if available, then falls back to the most logged. With no eligible exercise, the card stays hidden.
2. Both views cover the same 12 weeks, from the Monday 11 weeks ago to today, with the first date on the left and "Today" on the right.
3. Heaviest shows one point per workout at its date. The state line shows the change since the first point, like "+4.5 kg since 8 Sept", and the number is the latest weight. Two workouts on the same day keep separate points.
4. Volume shows one bar per week, starting on Monday, in the goal colour. Each bar is kg lifted, the sum of working-set weight times reps. A week without sessions stays empty.
5. The title is "Lift progress". Below it the exercise picker sits on the left and the Heaviest and Volume chips on the right. Heaviest uses the trend card's line chart: hidden axes, the highest and lowest values in the right gutter, a dot on each workout and a ring on the latest. Workouts up to 14 days apart are joined by a line. Volume uses the same frame, gutter and date row.
6. Both controls change only the current view. A person can save an exercise through an approved `set_overview` proposal.
