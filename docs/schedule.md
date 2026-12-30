# Running it every day

**One daily job is installed, on the owner's computer only.** The owner approved it, and it was
installed on 30 December 2026. A fresh copy of this project never starts by itself: `demo.sh` and the
programs here install nothing.

## What is installed

| Part | How |
|---|---|
| Which copy runs | A separate live copy, outside the Documents folder, with its own `.venv`, data and `.env`. The development folder is never run by the job |
| Which version | One fixed commit, checked out by its number. A new version is tested first and then moved there by hand |
| Job | launchd, label `local.market-desk`, every day of the week |
| Command | `caffeinate -i` in front of `run_daily.py --source massive`, so that the Mac does not fall asleep in the middle of a run |
| Times | 20:45, 23:45 and 06:45 in New York. In New York's summer time these become 21:45, 00:45 and 07:45, because the computer's own clock does not change. All are after 20:15 and before the next open at 09:30 |
| First run by launchd | Ended with exit code 0 and green |

The two copies share one key and so one limit of 5 calls a minute. Do not run `--source massive` in the
development folder within 15 minutes of those times. **Only the live copy keeps the official count.**
Each copy has its own database, so a second one would keep a second count.

## When

Run it at 20:30 New York time or later. Massive writes that a day opens to the free plan at 20:15.
That was right on the one evening it was watched, 29 December 2026: refused at 20:14, open at 20:15
with all 105 companies.

An earlier run does no harm: it says NOT READY YET, turns amber and leaves the day for the next run.
It asks again until the next market open, at 9:30 New York time. After that a day still missing is
red. So start it a few times: a run that has nothing left to do changes nothing and takes a few
minutes at most. The earliest time is `ready_time` in [settings.toml](../config/settings.toml).

If the computer was off, the next run catches up. Those days are marked "caught up". A day counts as
"on schedule" only if it was done before the next market open.

launchd uses the computer's own clock. Outside the US, choose a time that is late enough both in
summer and in winter, because New York changes its clocks.

## How to install it on another Mac

1. Make a separate copy, not in Documents, Desktop or Downloads, where macOS may stop a background job
   from reading files: `git clone <this folder> market-control-desk-live`. Give it its own `.venv` and
   `.env`.
2. Run it by hand first, because the first load takes about two hours. Then read `output/massive/status.txt`.
3. Save the text below as `~/Library/LaunchAgents/local.market-desk.plist`. Replace `/PATH/TO` in
   all five places, and set the hours and minutes by the computer's own clock.
4. Load it: `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.market-desk.plist`
5. Try it at once: `launchctl kickstart gui/$(id -u)/local.market-desk`, then read `status.txt`.

To stop it for good: `launchctl bootout gui/$(id -u)/local.market-desk`, then delete the file.

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>local.market-desk</string>
  <key>ProgramArguments</key>
  <array>
    <string>/usr/bin/caffeinate</string><string>-i</string>
    <string>/PATH/TO/market-control-desk-live/.venv/bin/python</string>
    <string>/PATH/TO/market-control-desk-live/run_daily.py</string>
    <string>--source</string><string>massive</string>
  </array>
  <key>WorkingDirectory</key><string>/PATH/TO/market-control-desk-live</string>
  <key>StartCalendarInterval</key>
  <array>
    <dict><key>Hour</key><integer>20</integer><key>Minute</key><integer>45</integer></dict>
    <dict><key>Hour</key><integer>23</integer><key>Minute</key><integer>45</integer></dict>
    <dict><key>Hour</key><integer>6</integer><key>Minute</key><integer>45</integer></dict>
  </array>
  <key>ProcessType</key><string>Background</string>
  <key>StandardOutPath</key><string>/PATH/TO/market-control-desk-live/output/launchd.log</string>
  <key>StandardErrorPath</key><string>/PATH/TO/market-control-desk-live/output/launchd.log</string>
</dict>
</plist>
```

## Not tried yet

- Only one run started by launchd has been seen. A run over a weekend, a holiday or a change of the
  clocks has not.
- `caffeinate -i` keeps the Mac awake during a run. It does not wake it. A sleeping Mac runs the job
  when it wakes. A Mac that is switched off does not, and waits for the next time.
