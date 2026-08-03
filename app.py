from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, ttk


CODEX_HOME = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
ARCHIVE_DIR = CODEX_HOME / "archived_sessions"
INDEX_FILE = CODEX_HOME / "session_index.jsonl"
BUNDLE_ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
ASSET_DIR = BUNDLE_ROOT / "assets"
WINDOWS_APP_ID = "yeongwonyu.codex-archive-manager"

TRANSLATIONS = {
    "en": {
        "window_title": "Codex Chat Archive",
        "heading": "Codex Chat Archive",
        "language": "Language",
        "refresh": "Refresh",
        "archive_location": "Archive location: {path}",
        "thread_name": "Thread name",
        "archive_date": "Archived at",
        "session_id": "Session ID",
        "ready": "Ready",
        "restore_selected": "Restore selected chat",
        "read_failed_title": "Could not read archive",
        "read_failed_status": "Could not read the chat archive.",
        "archive_count": "{count} archived chat(s)",
        "select_title": "Select a chat",
        "select_message": "Select a chat to restore.",
        "restore_title": "Restore chat",
        "restore_confirm": "Restore '{title}' to the Codex chat history?",
        "restoring": "Restoring: {title}",
        "restore_failed": "Restore failed",
        "restore_failed_status": "Could not restore the chat.",
        "unknown_error": "Unknown error",
        "restore_complete": "Restore complete",
        "reload_confirm": "The chat was restored.\n\nReload the VS Code window now?",
        "reload_manually": "Restore complete — run Reload Window in VS Code.",
        "reload_requested": "Restore complete — requested VS Code Reload Window.",
        "reload_failed": "Could not reload VS Code automatically",
        "reload_failed_message": (
            "The VS Code URL handler was not found.\n\n"
            "Press Ctrl+Shift+P in VS Code and run 'Developer: Reload Window'."
        ),
        "untitled": "Untitled chat",
        "codex_not_found": (
            "Could not find the Codex executable. Check that the VS Code Codex "
            "extension is installed."
        ),
    },
    "ko": {
        "window_title": "Codex 채팅 보관함",
        "heading": "Codex 채팅 보관함",
        "language": "언어",
        "refresh": "새로고침",
        "archive_location": "보관 위치: {path}",
        "thread_name": "스레드 이름",
        "archive_date": "보관 날짜",
        "session_id": "세션 ID",
        "ready": "준비",
        "restore_selected": "선택한 채팅 불러오기",
        "read_failed_title": "보관함 읽기 실패",
        "read_failed_status": "보관함을 읽지 못했습니다.",
        "archive_count": "보관된 채팅 {count}개",
        "select_title": "채팅 선택",
        "select_message": "불러올 채팅을 선택하세요.",
        "restore_title": "채팅 불러오기",
        "restore_confirm": "'{title}' 대화를 Codex 채팅 목록으로 불러올까요?",
        "restoring": "불러오는 중: {title}",
        "restore_failed": "불러오기 실패",
        "restore_failed_status": "불러오기에 실패했습니다.",
        "unknown_error": "알 수 없는 오류",
        "restore_complete": "불러오기 완료",
        "reload_confirm": "대화를 복구했습니다.\n\n지금 VS Code 창을 다시 불러올까요?",
        "reload_manually": "복구 완료 — VS Code에서 Reload Window를 실행하세요.",
        "reload_requested": "복구 완료 — VS Code Reload Window를 요청했습니다.",
        "reload_failed": "VS Code 자동 새로고침 실패",
        "reload_failed_message": (
            "VS Code URL 연결을 찾지 못했습니다.\n\n"
            "VS Code에서 Ctrl+Shift+P를 누른 뒤 "
            "'Developer: Reload Window'를 실행하세요."
        ),
        "untitled": "제목 없는 대화",
        "codex_not_found": (
            "Codex 실행 파일을 찾지 못했습니다. VS Code Codex 확장 설치를 확인하세요."
        ),
    },
}


@dataclass(frozen=True)
class ArchivedChat:
    session_id: str
    title: str
    archived_at: datetime
    path: Path


def read_json_line(line: str) -> dict | None:
    try:
        value = json.loads(line)
        return value if isinstance(value, dict) else None
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None


def read_session_details(path: Path) -> tuple[str | None, str | None]:
    """Read the session id and a fallback title from a rollout JSONL file."""
    session_id: str | None = None
    first_user_message: str | None = None

    try:
        with path.open("r", encoding="utf-8", errors="replace") as stream:
            for line_number, line in enumerate(stream):
                item = read_json_line(line)
                if not item:
                    continue

                payload = item.get("payload") or {}
                if item.get("type") == "session_meta":
                    session_id = payload.get("session_id") or payload.get("id")

                if (
                    first_user_message is None
                    and item.get("type") == "response_item"
                    and payload.get("type") == "message"
                    and payload.get("role") == "user"
                ):
                    parts = []
                    for content in payload.get("content") or []:
                        text = (
                            content.get("text")
                            or content.get("input_text")
                            or content.get("output_text")
                        )
                        if text:
                            parts.append(str(text))
                    candidate = " ".join(parts).strip().replace("\n", " ")
                    if candidate and not candidate.startswith("<recommended_plugins>"):
                        first_user_message = candidate

                if session_id and first_user_message:
                    break
                # Metadata and the first real prompt are normally near the beginning.
                if line_number > 500:
                    break
    except OSError:
        return None, None

    if not session_id:
        # Rollout filenames end with the UUID.
        stem = path.stem
        chunks = stem.split("-")
        if len(chunks) >= 6:
            session_id = "-".join(chunks[-5:])

    if first_user_message and len(first_user_message) > 80:
        first_user_message = first_user_message[:77].rstrip() + "..."
    return session_id, first_user_message


def load_index_titles() -> dict[str, str]:
    titles: dict[str, str] = {}
    if not INDEX_FILE.is_file():
        return titles
    try:
        with INDEX_FILE.open("r", encoding="utf-8", errors="replace") as stream:
            for line in stream:
                item = read_json_line(line)
                if not item:
                    continue
                session_id = item.get("id")
                title = item.get("thread_name") or item.get("title")
                if session_id and title:
                    titles[str(session_id)] = str(title)
    except OSError:
        pass
    return titles


def load_database_titles() -> dict[str, str]:
    """Read titles without modifying Codex's SQLite state."""
    titles: dict[str, str] = {}
    databases = sorted(
        CODEX_HOME.glob("state_*.sqlite"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    for database in databases:
        try:
            uri = database.resolve().as_uri() + "?mode=ro"
            with sqlite3.connect(uri, uri=True, timeout=2) as connection:
                columns = {
                    row[1]
                    for row in connection.execute("PRAGMA table_info(threads)")
                }
                if not {"id", "title"}.issubset(columns):
                    continue
                for session_id, title in connection.execute(
                    "SELECT id, title FROM threads WHERE title IS NOT NULL"
                ):
                    if session_id and title:
                        titles[str(session_id)] = str(title)
            if titles:
                break
        except (OSError, sqlite3.Error):
            continue
    return titles


def list_archived_chats() -> list[ArchivedChat]:
    if not ARCHIVE_DIR.is_dir():
        return []

    titles = load_database_titles()
    # session_index is the most user-facing source, so let it override DB titles.
    titles.update(load_index_titles())
    chats: list[ArchivedChat] = []

    for path in ARCHIVE_DIR.glob("*.jsonl"):
        session_id, fallback_title = read_session_details(path)
        if not session_id:
            continue
        title = titles.get(session_id) or fallback_title or ""
        archived_at = datetime.fromtimestamp(path.stat().st_mtime)
        chats.append(ArchivedChat(session_id, title, archived_at, path))

    return sorted(chats, key=lambda chat: chat.archived_at, reverse=True)


def find_codex_executable() -> str | None:
    located = shutil.which("codex") or shutil.which("codex.exe")
    if located:
        return located

    extensions = Path.home() / ".vscode" / "extensions"
    candidates = sorted(
        extensions.glob("openai.chatgpt-*/bin/windows-x86_64/codex.exe"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    return str(candidates[0]) if candidates else None


def unarchive_chat(
    chat: ArchivedChat, codex_not_found_message: str | None = None
) -> subprocess.CompletedProcess[str]:
    executable = find_codex_executable()
    if not executable:
        raise FileNotFoundError(
            codex_not_found_message or TRANSLATIONS["en"]["codex_not_found"]
        )
    return subprocess.run(
        [executable, "unarchive", chat.session_id],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )


def request_vscode_reload() -> bool:
    """Ask VS Code's registered URL handler to run Reload Window."""
    if os.name != "nt" or not hasattr(os, "startfile"):
        return False
    try:
        os.startfile("vscode://command/workbench.action.reloadWindow")  # type: ignore[attr-defined]
        return True
    except OSError:
        return False


class ArchiveManager(tk.Tk):
    def __init__(self) -> None:
        self._configure_windows_app_identity()
        super().__init__()
        self.language = "en"
        self.title(self.tr("window_title"))
        self._window_icon: tk.PhotoImage | None = None
        self._native_icon_handles: tuple[int, int] | None = None
        self._apply_window_icon()
        self.geometry("920x500")
        self.minsize(700, 360)
        self.chats: dict[str, ArchivedChat] = {}
        self._build_ui()
        self.refresh()

    def tr(self, key: str, **values: object) -> str:
        return TRANSLATIONS[self.language][key].format(**values)

    @staticmethod
    def _configure_windows_app_identity() -> None:
        """Give taskbar grouping an identity distinct from pythonw.exe."""
        if os.name != "nt":
            return
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                WINDOWS_APP_ID
            )
        except (AttributeError, OSError):
            pass

    def _apply_window_icon(self) -> None:
        """Apply both PNG and ICO forms for consistent Windows rendering."""
        # Versioned names avoid stale Windows shell and taskbar icon caches.
        png_path = ASSET_DIR / "app-icon.png"
        ico_path = ASSET_DIR / "app-icon.ico"
        # Windows uses the ICO for title bars and Alt+Tab. Keep this independent
        # from iconphoto so one unsupported format cannot clear the other.
        if os.name == "nt" and ico_path.is_file():
            try:
                self.iconbitmap(str(ico_path))
            except tk.TclError:
                pass

        if png_path.is_file():
            try:
                self._window_icon = tk.PhotoImage(file=png_path)
                self.iconphoto(True, self._window_icon)
            except tk.TclError:
                # A missing image codec should not prevent the app from opening.
                pass

        if os.name == "nt" and ico_path.is_file():
            self._apply_native_windows_icons(ico_path)

    def _apply_native_windows_icons(self, ico_path: Path) -> None:
        """Set the real top-level HWND icon slots used by Windows shell UI."""
        try:
            import ctypes

            user32 = ctypes.windll.user32
            self.update_idletasks()
            user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
            user32.GetAncestor.restype = ctypes.c_void_p
            hwnd = user32.GetAncestor(self.winfo_id(), 2)  # GA_ROOT
            if not hwnd:
                hwnd = self.winfo_id()

            load_image = user32.LoadImageW
            load_image.argtypes = [
                ctypes.c_void_p,
                ctypes.c_wchar_p,
                ctypes.c_uint,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_uint,
            ]
            load_image.restype = ctypes.c_void_p
            image_icon = 1
            load_from_file = 0x0010
            big_icon = load_image(
                None, str(ico_path), image_icon, 32, 32, load_from_file
            )
            small_icon = load_image(
                None, str(ico_path), image_icon, 16, 16, load_from_file
            )
            if not big_icon or not small_icon:
                return

            wm_seticon = 0x0080
            user32.SendMessageW.argtypes = [
                ctypes.c_void_p,
                ctypes.c_uint,
                ctypes.c_size_t,
                ctypes.c_ssize_t,
            ]
            user32.SendMessageW.restype = ctypes.c_ssize_t
            user32.SendMessageW(hwnd, wm_seticon, 1, big_icon)  # ICON_BIG
            user32.SendMessageW(hwnd, wm_seticon, 0, small_icon)  # ICON_SMALL
            self._native_icon_handles = (big_icon, small_icon)
        except (AttributeError, OSError, tk.TclError):
            pass

    def _build_ui(self) -> None:
        outer = ttk.Frame(self, padding=16)
        outer.pack(fill="both", expand=True)

        header = ttk.Frame(outer)
        header.pack(fill="x", pady=(0, 12))
        self.heading_label = ttk.Label(
            header, text=self.tr("heading"), font=("Segoe UI", 16, "bold")
        )
        self.heading_label.pack(side="left")
        self.refresh_button = ttk.Button(
            header, text=self.tr("refresh"), command=self.refresh
        )
        self.refresh_button.pack(side="right")
        self.language_picker = ttk.Combobox(
            header,
            state="readonly",
            width=10,
            values=("English", "한국어"),
        )
        self.language_picker.set("English")
        self.language_picker.pack(side="right", padx=(8, 12))
        self.language_picker.bind("<<ComboboxSelected>>", self._change_language)
        self.language_label = ttk.Label(header, text=self.tr("language"))
        self.language_label.pack(side="right")

        self.location_label = ttk.Label(
            outer,
            text=self.tr("archive_location", path=ARCHIVE_DIR),
            foreground="#666666",
        )
        self.location_label.pack(anchor="w", pady=(0, 8))

        table_frame = ttk.Frame(outer)
        table_frame.pack(fill="both", expand=True)
        columns = ("title", "date", "id")
        self.table = ttk.Treeview(table_frame, columns=columns, show="headings")
        self.table.heading("title", text=self.tr("thread_name"))
        self.table.heading("date", text=self.tr("archive_date"))
        self.table.heading("id", text=self.tr("session_id"))
        self.table.column("title", width=420, minwidth=220)
        self.table.column("date", width=160, minwidth=140, anchor="center")
        self.table.column("id", width=280, minwidth=220)
        self.table.pack(side="left", fill="both", expand=True)
        self.table.bind("<Double-1>", lambda _event: self.restore_selected())

        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.table.yview)
        scrollbar.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=scrollbar.set)

        footer = ttk.Frame(outer)
        footer.pack(fill="x", pady=(12, 0))
        self.status = tk.StringVar(value=self.tr("ready"))
        ttk.Label(footer, textvariable=self.status).pack(side="left")
        self.restore_button = ttk.Button(
            footer, text=self.tr("restore_selected"), command=self.restore_selected
        )
        self.restore_button.pack(side="right")

    def _change_language(self, _event: object | None = None) -> None:
        self.language = "ko" if self.language_picker.get() == "한국어" else "en"
        self.title(self.tr("window_title"))
        self.heading_label.configure(text=self.tr("heading"))
        self.language_label.configure(text=self.tr("language"))
        self.refresh_button.configure(text=self.tr("refresh"))
        self.location_label.configure(
            text=self.tr("archive_location", path=ARCHIVE_DIR)
        )
        self.table.heading("title", text=self.tr("thread_name"))
        self.table.heading("date", text=self.tr("archive_date"))
        self.table.heading("id", text=self.tr("session_id"))
        self.restore_button.configure(text=self.tr("restore_selected"))
        self.refresh()

    def refresh(self) -> None:
        self.table.delete(*self.table.get_children())
        self.chats.clear()
        try:
            chats = list_archived_chats()
        except Exception as error:
            messagebox.showerror(self.tr("read_failed_title"), str(error), parent=self)
            self.status.set(self.tr("read_failed_status"))
            return

        for chat in chats:
            item_id = self.table.insert(
                "",
                "end",
                values=(
                    chat.title or self.tr("untitled"),
                    chat.archived_at.strftime("%Y-%m-%d %H:%M:%S"),
                    chat.session_id,
                ),
            )
            self.chats[item_id] = chat
        self.status.set(self.tr("archive_count", count=len(chats)))

    def restore_selected(self) -> None:
        selected = self.table.selection()
        if not selected:
            messagebox.showinfo(
                self.tr("select_title"), self.tr("select_message"), parent=self
            )
            return
        chat = self.chats[selected[0]]
        display_title = chat.title or self.tr("untitled")
        if not messagebox.askyesno(
            self.tr("restore_title"),
            self.tr("restore_confirm", title=display_title),
            parent=self,
        ):
            return

        self.restore_button.configure(state="disabled")
        self.status.set(self.tr("restoring", title=display_title))
        threading.Thread(target=self._restore_worker, args=(chat,), daemon=True).start()

    def _restore_worker(self, chat: ArchivedChat) -> None:
        try:
            result = unarchive_chat(chat, self.tr("codex_not_found"))
            self.after(0, self._restore_finished, chat, result, None)
        except Exception as error:
            self.after(0, self._restore_finished, chat, None, error)

    def _restore_finished(
        self,
        chat: ArchivedChat,
        result: subprocess.CompletedProcess[str] | None,
        error: Exception | None,
    ) -> None:
        self.restore_button.configure(state="normal")
        if error:
            messagebox.showerror(self.tr("restore_failed"), str(error), parent=self)
            self.status.set(self.tr("restore_failed_status"))
            return
        if result is None or result.returncode != 0:
            detail = (
                (result.stderr or result.stdout).strip()
                if result
                else self.tr("unknown_error")
            )
            messagebox.showerror(self.tr("restore_failed"), detail, parent=self)
            self.status.set(self.tr("restore_failed_status"))
            return

        self.refresh()
        should_reload = messagebox.askyesno(
            self.tr("restore_complete"),
            self.tr("reload_confirm"),
            parent=self,
        )
        if not should_reload:
            self.status.set(self.tr("reload_manually"))
            return
        if request_vscode_reload():
            self.status.set(self.tr("reload_requested"))
            return
        messagebox.showwarning(
            self.tr("reload_failed"),
            self.tr("reload_failed_message"),
            parent=self,
        )
        self.status.set(self.tr("reload_manually"))


if __name__ == "__main__":
    ArchiveManager().mainloop()
