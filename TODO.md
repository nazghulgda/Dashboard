# TODO

## First runs on macOS and Linux

The setup and build scripts for Apple Silicon and Linux haven't been run yet, and neither have drag and drop of files, the tray icon or reminders on those systems. Check:

- `setup_macos.sh`, `build_macos.sh` on an Apple Silicon Mac: the `.app` starts, has its icon, keeps data in `~/Library/Application Support/n-dashboard`;
- `setup_lin.sh`, `build_lin.sh`, `install_lin.sh` (and `--uninstall`) on Linux: menu entry, icon, `StartupWMClass` matching the window;
- dropping files and folders onto the Links and Attachments panels on both systems;
- fonts and the look of both themes, since they were only checked on Windows;
- the tray icon on Linux: it shows up and its menu works (desktops without a tray, such as plain GNOME, need an extension), and "Start when I log in" starts the app hidden in the tray;
- reminders on macOS, where there's no tray: they should go off while the window is open and right after the app starts.

## Bundle identifier for signing on macOS

`build_macos.sh` doesn't set `--osx-bundle-identifier`. Add your own identifier there before signing the macOS build.

## Dependencies in kanban templates

Checkpoints of a task can wait for other checkpoints, but templates can't hold that yet. Let each checkpoint of a template list the ones it waits for, so a task created from the template gets its whole order at once. The template editor needs the same "waits for" list as the checkpoint dialog, and loops have to be refused there too. Existing tasks keep their own dependencies when the template changes, like they keep their checkpoints.

## Reminders on the task cards

A reminder that hasn't gone off yet shows only in the task window. Show it on the card in the main window too, next to the start and due dates, including the nearest reminder of the task's checkpoints.

## Synchronisation with the Outlook calendar

Put the due dates (and reminders) of tasks and checkpoints into the Outlook calendar, so Outlook reminds you even with n-dashboard closed, on the web and on the phone. The plan from the first look:

- classic Outlook for Windows through COM (`pywin32`); the new Outlook has no COM, so it would need Microsoft Graph, with signing in and probably consent from IT;
- one way only, from n-dashboard to Outlook: all-day events with a reminder, a "n-dashboard" category and a hidden id of the task or checkpoint, so a changed date updates the same event;
- changes made while Outlook is closed wait and go out when it's running;
- to decide: which dates go to the calendar, when the reminder comes, and what happens to the event of a completed checkpoint, a finished or archived task;
- check on a real build whether Outlook asks for permission when another program uses it.

## Connection to a shared database (e.g. PostgreSQL)

Today every copy of n-dashboard keeps its data in a local SQLite file. The plan is a team setup:

- the current application becomes the **team member** app, working on a shared database (PostgreSQL or similar) instead of, or next to, the local SQLite file;
- a separate **manager** application shows the tasks of the whole team.

This is a large extension, not a switch in the settings. Things to decide before starting:

- who owns a task, and what a team member sees: only their own tasks or the team's;
- offline work: does the team member app keep a local copy and synchronise, or does it need the server all the time;
- attachments: today they're files in the data folder, so a shared setup needs shared storage for them;
- logging in and permissions;
- how archive and backup work when the data lives on a server;
- moving existing local data into the shared database.

`database.py` is already the only module that talks to SQLite, so it's the place where a second backend would start.
