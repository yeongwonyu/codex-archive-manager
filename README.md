# Codex Archive Manager

[한국어](README.ko.md) | English

<p align="center">
  <img src="assets/codex-archive-icon-256.png" width="128" alt="Codex Archive Manager icon">
</p>

A small Windows GUI for browsing and restoring chats archived by the VS Code
Codex extension. It is useful when the extension does not expose an archived
chat management screen.

> This is an unofficial community tool. It is not developed or endorsed by
> OpenAI.

## Features

- Shows each archived chat's thread name, archive date, and session ID
- Restores selected chats using the official Codex `unarchive` command
- Offers to reload the VS Code window after a successful restore
- Supports English and Korean, with English as the default
- Does not modify the Codex SQLite database directly
- Requires no third-party Python packages

## Getting started

### Requirements

- Windows 10 or 11
- Python 3.10 or newer, including `pythonw.exe`
- The OpenAI Codex extension for VS Code

### Run the app

Double-click `Codex Chat Archive.vbs`. You can also create a shortcut to this
file on your desktop or in the Start menu.

For troubleshooting, run the app directly:

```powershell
python app.py
```

## How it works

- Scans `%USERPROFILE%\.codex\archived_sessions` for rollout JSONL files.
- Reads each session ID and resolves its thread name from
  `session_index.jsonl` or the newest `state_*.sqlite` database.
- Uses the file modification time as the archive date.
- Runs `codex unarchive <session ID>` when you select **Restore selected chat**.
- Offers to reload VS Code after the restore finishes.
- If a portable VS Code installation does not register the `vscode://` URL
  handler, run `Ctrl+Shift+P` → `Developer: Reload Window` manually.

The program reads Codex state but does not directly modify its SQLite database.

## Tests

```powershell
python -m unittest discover -s tests -v
```

## Privacy and security

The app only reads the local `.codex` directory and invokes the local Codex
CLI. It does not send chat content over the network. Never commit real `.jsonl`
chat logs or `.sqlite` files. This project's `.gitignore` excludes them by
default.

## License

[MIT License](LICENSE)
