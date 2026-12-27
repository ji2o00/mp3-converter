# MP3 Converter

Converts your M4A and Opus music to MP3 while keeping the metadata.

A small, simple desktop app for Linux.

> **Works on:** Linux Mint, Ubuntu, Debian and other systems that use `apt`.
>
> **Other Linux systems (Fedora, Arch and so on):** the installer can't fetch what it needs for you. Install `ffmpeg`, Python 3, `mutagen`, PyGObject and GTK 3 yourself first. Not tested.
>
> **Windows and Mac:** not supported.

## Why I made this

I keep my music as M4A, but I also wanted a second copy that plays on almost anything, including older devices like car stereos and MP3 players. MP3 is still the best format for that.

The problem is that some converters don't keep all the metadata. They can lose the lyrics or leave you with a cover picture that some players won't show. This app keeps it all together.

## What it keeps

- Title, artist, album and album artist
- Cover picture
- Lyrics, including timed (LRC) lyrics
- Year, genre, track number and disc number

Your original files are only read, never changed.

## Install

Download `setup_mp3_converter.sh`, open a terminal in that folder and run:

```
bash setup_mp3_converter.sh
```

This adds an **MP3 Converter** icon to your desktop and menu. If they are missing, it also installs `ffmpeg`, `python3-mutagen` and GTK 3 with `apt`.

## Use

1. Choose the folder with your songs.
2. Choose where to save the MP3s.
3. Tick the songs you want: all, new only, or one by one. You can also show only songs from today, the last 7 days or the last 30 days.
4. Click **Convert**.

Click a heading, such as **Modified** or **Artist**, to sort the list. Only the songs shown are converted.

Songs that already have an MP3 in the output folder are shown as already done.

## Good to know

- MP3s are made at 256 kbps.
- Converting to MP3 loses a little quality, so keep your originals.
- Copy-protected files (`.m4p`) are not supported.
- Files are named `Artist - Title.mp3`.

## Remove

Delete the desktop icon, `~/.local/share/mp3-converter`, `~/.local/share/applications/mp3-converter.desktop` and `~/.config/mp3-converter.json`.

## Licence

Free and open source under the [MIT License](LICENSE).

The full app code is in `mp3_converter.py`.
