# CHIRP 2.0

CHIRP is a free program for putting channels on two-way radios from your computer. You read the radio, change what you want, and write it back. This is a personal fork of [CHIRP](https://www.chirpmyradio.com) with a new look and a few things that make editing channels easier. It is not an official CHIRP release.

![Channel cards with the channel library open](docs/screenshots/channels.png)

The screenshots were taken from a test copy on Linux with sample channels. On Windows the menus and drop-downs look a little different.

# What you need

A Windows PC, a radio that CHIRP supports, and the programming cable for that radio. Some cables need a driver before Windows will see them.

# Getting it

Download `CHIRP.exe` from the [latest release](https://github.com/meanderpaul/chirp-fork/releases/latest) and run it. There is nothing to install.

The file is not code signed, so Windows may say it protected your PC. If you trust the download, click More info and then Run anyway.

# Your first radio

## Read the radio

Plug the cable into the computer and the radio, then turn the radio on. Click Download from radio. Pick the port, then the vendor and model, or click Detect and let CHIRP look for it. Detect does not work with every radio.

## Save a backup

Before you change anything, use File and then Save As to keep a copy of what was on the radio. If something goes wrong later, you can open that file and upload it to put things back.

## Edit your channels

Each saved channel shows up as a card. Double-click a card to edit it, or click New channel to add one. Channels without a name are labeled with what the frequency is, such as a GMRS channel number or NOAA weather.

If you would rather work in a spreadsheet style table, you can switch to it from the View menu.

## Write it back

Open the Radio menu and choose Upload to radio. Leave the radio and cable alone until it finishes.

# The channel library

The panel on the right holds ready-made channel lists, including FRS and GMRS, MURS and NOAA weather. Double-click a channel to add it to the next empty slot.

To swap out a channel you already have, drag a channel from the library onto its card. You can also hover over the card and click Replace. The new channel takes the same slot, and an Undo button appears at the bottom in case you picked the wrong one.

![Replacing a channel from the library](docs/screenshots/replace.png)

You can use your own lists too. Click Import and choose a CSV file in CHIRP's format. The easiest way to make one is to open the File menu in CHIRP and choose Export to CSV.

# Light and dark

CHIRP follows your Windows setting. To pick one yourself, go to View and then Theme.

![The light theme](docs/screenshots/light.png)

# Transmit rules

You are responsible for what your radio transmits. In the US, GMRS needs an FCC license, and transmitting on amateur frequencies needs an amateur license. On GMRS radios, this version sets channels outside GMRS to receive only when you add them from the library or with New channel. Check your channels before you upload, especially ones you edited by hand, pasted or imported from a file.

# Running from source

This is only needed if you want to change the code. Install Python, then run these in the project folder:

```
python -m venv .venv
.venv\Scripts\python.exe -m pip install wxPython pyserial requests yattag suds lark pyyaml pywin32
.venv\Scripts\python.exe chirpwx.py
```

After the first setup you can start it with `run_from_source.bat`. To build your own `CHIRP.exe`, run `build_exe.bat`. The new file lands in the `dist` folder.

# Credits and license

CHIRP is written and maintained by the [CHIRP project](https://github.com/kk7ds/chirp) and its contributors. This fork is by Meanderpaul_gaming and uses the same GPL-3.0 license, found in [COPYING](COPYING).
