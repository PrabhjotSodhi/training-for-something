<div align="center">

<img src="docs/images/banner.webp" alt="Training For Something: the coach for your goal" width="880">

**A free, open source coach for your goal.**

It runs on your computer, reads your health and training apps,<br>
and answers your questions through the AI tool you already use.

[![tests](https://github.com/PrabhjotSodhi/training-for-something/actions/workflows/tests.yml/badge.svg)](https://github.com/PrabhjotSodhi/training-for-something/actions/workflows/tests.yml)
[![License: AGPL v3](https://img.shields.io/badge/license-AGPL--3.0-blue)](LICENSE)
[![Release](https://img.shields.io/github/v/release/PrabhjotSodhi/training-for-something)](https://github.com/PrabhjotSodhi/training-for-something/releases)

<sub><a href="#install">Install</a> · <a href="#features">Features</a> · <a href="#how-it-works">How it works</a> · <a href="#works-with">Works with</a> · <a href="#questions">Questions</a> · <a href="#developers">Developers</a></sub>

</div>

https://github.com/user-attachments/assets/9bbd6ee7-d8c6-45a7-b10e-2f0720eb0b26

<a name="install"></a>
<br>
<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/headings/install-dark.png"><img src="docs/images/headings/install.png" alt="How to install TFS" width="390"></picture></p>

<p align="center">Paste this prompt into Claude Code, the Code tab in Claude Desktop, or the Codex app.<br>Your AI installs TFS and opens setup in its own window.</p>

```text
Install Training For Something (TFS) on this computer from https://github.com/PrabhjotSodhi/training-for-something. If you cannot run commands here, tell me to use Claude Code, the Code tab in Claude Desktop, or the Codex app instead. Check for Python 3.12 or newer and ask me before installing it from python.org. Then follow the README's Install section and open a new terminal window that runs the installer, so I can answer the setup questions there myself. Explain any step when I ask, and never ask me to paste an API key into this chat.
```

<details>
<summary><b>Install it yourself</b></summary>

1. Install Python 3.12 or newer from [python.org](https://www.python.org/downloads/) and one of the AI tools below.
2. Run the installer. It creates a dedicated Python environment and starts setup.

Mac and Linux:

```sh
curl -fsSL https://raw.githubusercontent.com/PrabhjotSodhi/training-for-something/main/install.sh | sh
```

Windows, in PowerShell:

```powershell
$f = "$env:TEMP\tfs-install-$(Get-Random).ps1"; curl.exe -fsSLo $f https://raw.githubusercontent.com/PrabhjotSodhi/training-for-something/main/install.ps1; if ($?) { powershell -ExecutionPolicy ByPass -File $f }; Remove-Item $f -ErrorAction Ignore
```

At the end, the installer asks where to set up. Press Enter to set up in your browser: TFS starts and opens a welcome that connects your AI tools and apps, then builds your first week. Type `t` to set up in the terminal instead. It walks you through each app. For Health Auto Export, keep your phone and computer on the same home Wi-Fi and scan the setup code once. Terminal setup waits until your history is imported, then opens the dashboard.

To migrate from 0.1.0a3 or earlier, stop TFS, close your AI tools and rerun the same installer. It keeps your training data.

</details>

<a name="features"></a>
<br>
<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/headings/features-dark.png"><img src="docs/images/headings/features.png" alt="Features" width="210"></picture></p>

<p align="center">Your goal, your week and your recovery in one place,<br>with a coach you talk to in the AI tool you already use.</p>

<table>
<tr>
<td width="50%" valign="top"><img src="docs/images/feature-goal.webp" alt="The goal plate with a forecast range of 0:48 to 0:50"><br><b>Know where you stand</b><br>See your forecast for your goal and your week at a glance.</td>
<td width="50%" valign="top"><img src="docs/images/feature-ask.webp" alt="A question about long runs answered with the person's own numbers"><br><b>Ask anything</b><br>Answers come from your own data and the research.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/images/feature-approve.webp" alt="A prompt asking to save one added easy run, with Yes and No"><br><b>A plan that updates</b><br>Fall behind and your coach suggests a change. Nothing saves until you say yes.</td>
<td width="50%" valign="top"><img src="docs/images/feature-hevy.webp" alt="An upper body routine marked as sent to Hevy"><br><b>Your plan in Hevy</b><br>Today's strength session waits for you in Hevy.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/images/feature-effort.webp" alt="Effort up 12 percent this week against the normal"><br><b>Know how hard your week was</b><br>Your workout ratings against your own normal.</td>
<td width="50%" valign="top"><img src="docs/images/feature-once.webp" alt="One easy run from Apple Health and Health Auto Export records"><br><b>Every workout counts once</b><br>The same run from two apps shows up one time.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/images/feature-food.webp" alt="A 640 kcal lunch split into protein, carbs and fat"><br><b>Log food from a photo</b><br>Your AI tool reads the photo. You check the portions and confirm.</td>
<td width="50%" valign="top"><img src="docs/images/feature-sleep.webp" alt="A night of 7 hours 32 minutes drawn by sleep stage"><br><b>See every night</b><br>Bedtime to wake, with each stage and each time you woke up.</td>
</tr>
</table>

<a name="how-it-works"></a>
<br>
<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/headings/how-it-works-dark.png"><img src="docs/images/headings/how-it-works.png" alt="How it works" width="290"></picture></p>

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/how-it-works-dark.webp"><img src="docs/images/how-it-works.webp" alt="Your health and training apps send data to TFS on your computer. TFS collects it, stores it on your disk, counts each workout once and works out your scores. You see the result on your dashboard, on your phone through Tailscale, and in your AI tool, which asks before it changes your plan. Approved lifting sessions go back to Hevy." width="880"></picture></p>

<p align="center">TFS works while your computer is on and awake.</p>

<a name="works-with"></a>
<br>
<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/headings/works-with-dark.png"><img src="docs/images/headings/works-with.png" alt="Works with your apps" width="430"></picture></p>

<table align="center">
<tr><th></th><th>Tested</th><th>Should work</th></tr>
<tr>
<td><b>AI tools</b></td>
<td valign="top"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/logos/claude-dark.svg"><img src="docs/images/logos/claude.svg" width="16" height="16"></picture> Claude Code<br><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/logos/openai-dark.svg"><img src="docs/images/logos/openai.svg" width="16" height="16"></picture> Codex</td>
<td valign="top"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/logos/cursor-dark.svg"><img src="docs/images/logos/cursor.svg" width="16" height="16"></picture> Cursor<br><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/logos/opencode-dark.svg"><img src="docs/images/logos/opencode.svg" width="16" height="16"></picture> OpenCode<br><img src="docs/images/logos/grok.svg" width="16" height="16"> Grok Build<br><img src="docs/images/logos/antigravity.svg" width="16" height="16"> Google Antigravity CLI<br><img src="docs/images/logos/kiro.svg" width="16" height="16"> Kiro CLI<br><img src="docs/images/logos/pi.svg" width="16" height="16"> Pi<br><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/logos/meta-dark.svg"><img src="docs/images/logos/meta.svg" width="16" height="16"></picture> Meta Muse Code</td>
</tr>
<tr>
<td><b>Apps</b></td>
<td valign="top">Apple Health<br><img src="docs/images/logos/healthautoexport.png" width="16" height="16"> Health Auto Export (Premium)<br><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/logos/hevy-dark.svg"><img src="docs/images/logos/hevy.svg" width="16" height="16"></picture> Hevy (Pro)<br><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/logos/garmin-delta-dark.svg"><img src="docs/images/logos/garmin-delta.svg" width="16" height="16"></picture> Garmin</td>
<td valign="top">Ultrahuman Ring, with a personal API token<br>WHOOP, with your own WHOOP app<br>Oura, with your own Oura app<br>COROS, with browser sign-in<br>Polar, with your own Polar app<br>Withings, with your own Withings app<br><br>Anything that writes to Apple Health, through Health Auto Export: Fitbit, Oura, WHOOP, Polar, Withings, COROS, Strava, Eight Sleep and more</td>
</tr>
<tr>
<td><b>Computers</b></td>
<td valign="top">Windows, macOS</td>
<td valign="top">Linux</td>
</tr>
</table>

<p align="center"><sub>Using one marked "should work"? Try it and <a href="https://github.com/PrabhjotSodhi/training-for-something/issues/new">open an issue</a> to tell us how it went.</sub></p>

<a name="data"></a>
<br>
<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/headings/data-dark.png"><img src="docs/images/headings/data.png" alt="Your data stays on your computer" width="670"></picture></p>

- **Runs on your computer.** Your data goes only to the apps you connect and the AI tool you choose. If you turn weather on, TFS sends your town's rounded location to Open-Meteo. If you turn the morning message on, it goes through your phone maker's push service, encrypted so only your phone can read it.
- **Changes need your yes.** Your coach shows each change and the reason. Nothing saves until you approve it.
- **Free and open source.** Read every line, or change it.

<a name="next"></a>
<br>
<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/headings/next-dark.png"><img src="docs/images/headings/next.png" alt="Coming next" width="250"></picture></p>

- A dashboard look for each goal
- Android phones through Health Connect
- Your plan sent to Garmin

<a name="questions"></a>
<br>
<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/headings/questions-dark.png"><img src="docs/images/headings/questions.png" alt="Questions" width="230"></picture></p>

<details>
<summary><b>What does it cost?</b></summary>

TFS is free. It runs on the AI tool you already pay for, like Claude Code or Codex. Some apps need their paid plan: Health Auto Export Premium to send data from your iPhone, and Hevy Pro for a Hevy API key.

</details>

<details>
<summary><b>Do I need an iPhone?</b></summary>

For Apple Health, yes. Garmin and Hevy connect without a phone, so they work with any phone.

</details>

<details>
<summary><b>How do plan changes work?</b></summary>

Ask for a change, like "Limit my sessions to 45 minutes and add an easy run tomorrow." TFS shows the exact changes and the reason for each. Nothing saves until you approve it in your AI tool's permission prompt.

Your coach also leaves suggestions in the dashboard, for example after a bad night or a missed session. Drop the changes you do not want, then press Save.

Approved strength sessions go to Hevy, into a routine you pick or a new one.

Keep the `save` tool set to ask for permission. An always allow setting skips that prompt.

</details>

<details>
<summary><b>How do I open TFS again or update it?</b></summary>

Setup opens the dashboard and keeps running in that terminal. After you stop it with Ctrl+C, open a new terminal, select the TFS environment, and run `python -m tfs start --open`. TFS updates itself. To turn that off, run `python -m tfs update --auto off`.

To have TFS always running, open Settings and turn on Start TFS when I sign in. It then runs with no window. Stop it with `python -m tfs stop`.

- PowerShell: `$env:Path = "$env:LOCALAPPDATA\TFS-Python\Scripts;$env:Path"`
- macOS or Linux: `. "$HOME/.tfs-python/bin/activate"`

</details>

<details>
<summary><b>How do I view TFS on my phone?</b></summary>

On your home Wi-Fi, scan the pairing code from Pair a phone in Settings, or from terminal setup. On Windows, setup asks for admin approval when it needs to add or repair its own firewall rule. Home Wi-Fi traffic is not encrypted, so add Tailscale with `python -m tfs setup` to view TFS away from home with encrypted traffic. Over Tailscale you can also add TFS to your Home Screen, where the last data it loaded stays open while your computer is off. Remove a phone in Settings, or run `python -m tfs phones forget` to remove them all.

</details>

<details>
<summary><b>How do I bring in my Apple Health history?</b></summary>

In the Health app on your iPhone, tap your picture, then Export All Health Data. Open Settings in TFS, choose Apple Health export and pick the zip file. TFS imports it in the background.

</details>

<details>
<summary><b>Can I go back to an older version?</b></summary>

Before an update changes your database, TFS saves a copy in the `backups` folder of the TFS data folder and keeps the 2 newest. To go back:

1. Stop TFS with Ctrl+C, and close your AI tools.
2. Select the TFS environment and install the older release's wheel with `uv pip install --python python <wheel URL>`.
3. In the data folder, move `tfs.db`, `tfs.db-wal` and `tfs.db-shm` into a new folder. A leftover `tfs.db-wal` can undo the restore.
4. Copy the backup you want into the data folder and name it `tfs.db`.

Data saved after the update is lost.

</details>

<a name="developers"></a>
<br>
<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/headings/developers-dark.png"><img src="docs/images/headings/developers.png" alt="For developers" width="310"></picture></p>

Plain code stores your data, counts each workout once and builds daily totals. Your AI tool reads those numbers through the local TFS tool. Read the [high level design](docs/HLD.md), the [code map](docs/code-map.md) and the [specs](docs/specs/).

<details>
<summary><b>Run from source</b></summary>

```sh
uv sync
npm --prefix dashboard ci
npm --prefix dashboard run build
uv run python -m tfs setup
```

</details>

Work is planned as GitHub issues, grouped by milestone. Read [AGENTS.md](AGENTS.md) before you open a pull request.

TFS is free software under the [GNU Affero General Public License v3.0 or later](LICENSE). If you share a changed version, or run one as a service for others, you must publish your source code under the same license. The license gives no right to use the Training For Something name or logo.

<br>

<p align="center"><sub>Demo with sample data · Music edited from <a href="https://onsound.eu/">Ascend (fast version) by Alex-Productions</a> via <a href="https://www.free-stock-music.com">Free Stock Music</a> (<a href="https://creativecommons.org/licenses/by/3.0/">CC BY 3.0</a>) · Footage from Mixkit, Pexels and <a href="https://coverr.co/">Coverr</a></sub></p>

<p align="center"><sub>Not medical advice. TFS gives no diagnoses or doses and never changes a clinician's targets. In an emergency, call your local emergency number.</sub></p>
