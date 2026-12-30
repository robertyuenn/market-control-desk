# Running it every day

**Nothing here is installed.** The project never starts by itself until its owner decides so and
does the steps below.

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

## With launchd on a Mac

1. Run it by hand first, because the first load takes about two hours. Then read `output/massive/status.txt`.
2. Save the text below as `~/Library/LaunchAgents/local.market-desk.plist`. Replace `/PATH/TO` in
   all four places, and set the hours and minutes.
3. Load it: `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.market-desk.plist`
4. Try it at once: `launchctl kickstart gui/$(id -u)/local.market-desk`, then read `status.txt`.

To stop it for good: `launchctl bootout gui/$(id -u)/local.market-desk`, then delete the file.

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>local.market-desk</string>
  <key>ProgramArguments</key>
  <array>
    <string>/PATH/TO/market-control-desk/.venv/bin/python</string>
    <string>/PATH/TO/market-control-desk/run_daily.py</string>
    <string>--source</string><string>massive</string>
  </array>
  <key>StartCalendarInterval</key>
  <array>
    <dict><key>Hour</key><integer>20</integer><key>Minute</key><integer>45</integer></dict>
    <dict><key>Hour</key><integer>22</integer><key>Minute</key><integer>45</integer></dict>
    <dict><key>Hour</key><integer>6</integer><key>Minute</key><integer>45</integer></dict>
  </array>
  <key>StandardOutPath</key><string>/PATH/TO/market-control-desk/output/launchd.log</string>
  <key>StandardErrorPath</key><string>/PATH/TO/market-control-desk/output/launchd.log</string>
</dict>
</plist>
```

## Not tried yet

These steps have not been run. Two things to watch:

- macOS may stop a background job from reading a project kept in Documents. If `status.txt` does not
  change, look at `output/launchd.log` first.
- A sleeping Mac runs the job when it wakes. A Mac that is switched off does not, and waits for the
  next time.
