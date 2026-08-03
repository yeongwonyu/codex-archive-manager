from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, ttk


CODEX_HOME = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
ARCHIVE_DIR = CODEX_HOME / "archived_sessions"
INDEX_FILE = CODEX_HOME / "session_index.jsonl"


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
        title = titles.get(session_id) or fallback_title or "제목 없는 대화"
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


def unarchive_chat(chat: ArchivedChat) -> subprocess.CompletedProcess[str]:
    executable = find_codex_executable()
    if not executable:
        raise FileNotFoundError(
            "codex 실행 파일을 찾지 못했습니다. VS Code Codex 확장 설치를 확인하세요."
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
        super().__init__()
        self.title("Codex 채팅 보관함")
        self.geometry("920x500")
        self.minsize(700, 360)
        self.chats: dict[str, ArchivedChat] = {}
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        outer = ttk.Frame(self, padding=16)
        outer.pack(fill="both", expand=True)

        header = ttk.Frame(outer)
        header.pack(fill="x", pady=(0, 12))
        ttk.Label(header, text="Codex 채팅 보관함", font=("Segoe UI", 16, "bold")).pack(
            side="left"
        )
        ttk.Button(header, text="새로고침", command=self.refresh).pack(side="right")

        ttk.Label(
            outer,
            text=f"보관 위치: {ARCHIVE_DIR}",
            foreground="#666666",
        ).pack(anchor="w", pady=(0, 8))

        table_frame = ttk.Frame(outer)
        table_frame.pack(fill="both", expand=True)
        columns = ("title", "date", "id")
        self.table = ttk.Treeview(table_frame, columns=columns, show="headings")
        self.table.heading("title", text="스레드 이름")
        self.table.heading("date", text="보관 날짜")
        self.table.heading("id", text="세션 ID")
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
        self.status = tk.StringVar(value="준비")
        ttk.Label(footer, textvariable=self.status).pack(side="left")
        self.restore_button = ttk.Button(
            footer, text="선택한 채팅 불러오기", command=self.restore_selected
        )
        self.restore_button.pack(side="right")

    def refresh(self) -> None:
        self.table.delete(*self.table.get_children())
        self.chats.clear()
        try:
            chats = list_archived_chats()
        except Exception as error:
            messagebox.showerror("보관함 읽기 실패", str(error), parent=self)
            self.status.set("보관함을 읽지 못했습니다.")
            return

        for chat in chats:
            item_id = self.table.insert(
                "",
                "end",
                values=(
                    chat.title,
                    chat.archived_at.strftime("%Y-%m-%d %H:%M:%S"),
                    chat.session_id,
                ),
            )
            self.chats[item_id] = chat
        self.status.set(f"보관된 채팅 {len(chats)}개")

    def restore_selected(self) -> None:
        selected = self.table.selection()
        if not selected:
            messagebox.showinfo("채팅 선택", "불러올 채팅을 선택하세요.", parent=self)
            return
        chat = self.chats[selected[0]]
        if not messagebox.askyesno(
            "채팅 불러오기",
            f"'{chat.title}' 대화를 Codex 채팅 목록으로 불러올까요?",
            parent=self,
        ):
            return

        self.restore_button.configure(state="disabled")
        self.status.set(f"불러오는 중: {chat.title}")
        threading.Thread(target=self._restore_worker, args=(chat,), daemon=True).start()

    def _restore_worker(self, chat: ArchivedChat) -> None:
        try:
            result = unarchive_chat(chat)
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
            messagebox.showerror("불러오기 실패", str(error), parent=self)
            self.status.set("불러오기에 실패했습니다.")
            return
        if result is None or result.returncode != 0:
            detail = (result.stderr or result.stdout).strip() if result else "알 수 없는 오류"
            messagebox.showerror("불러오기 실패", detail, parent=self)
            self.status.set("불러오기에 실패했습니다.")
            return

        self.refresh()
        should_reload = messagebox.askyesno(
            "불러오기 완료",
            "대화를 복구했습니다.\n\n지금 VS Code 창을 다시 불러올까요?",
            parent=self,
        )
        if not should_reload:
            self.status.set("복구 완료 — VS Code에서 Reload Window를 실행하세요.")
            return
        if request_vscode_reload():
            self.status.set("복구 완료 — VS Code Reload Window를 요청했습니다.")
            return
        messagebox.showwarning(
            "VS Code 자동 새로고침 실패",
            "VS Code URL 연결을 찾지 못했습니다.\n\n"
            "VS Code에서 Ctrl+Shift+P를 누른 뒤 "
            "'Developer: Reload Window'를 실행하세요.",
            parent=self,
        )
        self.status.set("복구 완료 — VS Code에서 Reload Window를 실행하세요.")


if __name__ == "__main__":
    ArchiveManager().mainloop()
