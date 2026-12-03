# Block Bot Messages

[![Downloads (All Time)](https://img.shields.io/github/downloads/Tosox/wot-block-bot-messages/total.svg?label=Downloads%20(All%20Time))](https://github.com/Tosox/wot-block-bot-messages/releases)
[![Downloads (Latest Release)](https://img.shields.io/github/downloads/Tosox/wot-block-bot-messages/latest/total.svg?label=Downloads%20(Latest%20Release))](https://github.com/Tosox/wot-block-bot-messages/releases/latest)

## 📜 Description

Bot accounts keep sending unwanted private messages to players.

This mod blocks them quietly. When someone outside your contacts messages you, it checks their account first.
If it looks like a bot, the message is thrown away, so no chat window ever opens.

For now an account counts as a bot if it has never played a battle,
which catches the most common ones.

## ⚙️ Settings

Configure the mod with [ModsSettingsAPI](https://github.com/izeberg/modssettingsapi) installed:

* Turn the mod on or off
* See how many bot messages were blocked in the last 30 days and hover over it for the latest blocked names
* Show a notification with the sender and text of each blocked message (off by default)

## 🔧 Installation

* Download the [latest release](https://github.com/Tosox/wot-block-bot-messages/releases/latest)
* Drop the `.wotmod` into your game's mods folder: `<WoT folder>\mods\<version>\`
* Launch the game

## 📝 Changelog

You can check out the latest changes in [`CHANGELOG.md`](CHANGELOG.md).

## 🛠️ Build from source

### Prerequisites

* [Python 2.7.18](https://www.python.org/downloads/release/python-2718/) — compiles the game bytecode

### Setup

1. Point the `PYTHON27` environment variable at your Python 2.7 executable
   (e.g. `C:\Python27\python.exe`). Skip this if you run `build.py` with Python 2.7 directly.
2. For `--install`, copy `build.local.example.json` to `build.local.json` and fill
   in your `game_dir` and `game_version`.

### Build

```bash
python build.py            # -> dist/<id>_<version>.wotmod
python build.py --install  # also copies it into the game's mods/<version> folder
```

The mod is configured through `mod.json`.

### Test

```bash
py -2 tests/test_patch.py   # game modules are stubbed
py -2 tests/test_config.py  # ModsSettingsAPI is faked
```

## 📄 License

Distributed under the GNU General Public License v3.0. See [`LICENSE`](LICENSE) for more information.
