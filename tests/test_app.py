import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app

try:
    from PIL import Image
except ImportError:  # Pillow is optional and not required to run the app.
    Image = None


class ArchiveReaderTests(unittest.TestCase):
    def test_window_icon_assets_exist(self):
        self.assertTrue((app.ASSET_DIR / "app-icon.png").is_file())
        self.assertTrue((app.ASSET_DIR / "app-icon.ico").is_file())

    @unittest.skipIf(Image is None, "Pillow is not installed")
    def test_icon_is_monochrome_at_every_ico_size(self):
        expected_sizes = {(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)}
        with Image.open(app.ASSET_DIR / "app-icon.ico") as icon:
            self.assertEqual(set(icon.info["sizes"]), expected_sizes)
            for size in expected_sizes:
                frame = icon.ico.getimage(size).convert("RGBA")
                pixel_data = (
                    frame.get_flattened_data()
                    if hasattr(frame, "get_flattened_data")
                    else frame.getdata()
                )
                for red, green, blue, alpha in pixel_data:
                    if alpha:
                        self.assertEqual(red, green)
                        self.assertEqual(green, blue)
                frame.close()

    def test_translations_have_matching_keys(self):
        self.assertEqual(
            set(app.TRANSLATIONS["en"]),
            set(app.TRANSLATIONS["ko"]),
        )

    def test_reads_session_id_and_first_real_prompt(self):
        records = [
            {
                "type": "session_meta",
                "payload": {"id": "12345678-1234-1234-1234-123456789abc"},
            },
            {
                "type": "response_item",
                "payload": {
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "input_text", "text": "첫 번째 질문"}],
                },
            },
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rollout.jsonl"
            path.write_text(
                "\n".join(json.dumps(record, ensure_ascii=False) for record in records),
                encoding="utf-8",
            )
            session_id, title = app.read_session_details(path)

        self.assertEqual(session_id, "12345678-1234-1234-1234-123456789abc")
        self.assertEqual(title, "첫 번째 질문")

    def test_lists_newest_archive_first(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory)
            older = archive / "older.jsonl"
            newer = archive / "newer.jsonl"
            older.write_text(
                json.dumps({"type": "session_meta", "payload": {"id": "old"}}),
                encoding="utf-8",
            )
            newer.write_text(
                json.dumps({"type": "session_meta", "payload": {"id": "new"}}),
                encoding="utf-8",
            )
            older.touch()
            newer.touch()
            older_time = newer.stat().st_mtime - 100
            import os

            os.utime(older, (older_time, older_time))
            with (
                patch.object(app, "ARCHIVE_DIR", archive),
                patch.object(app, "load_database_titles", return_value={}),
                patch.object(app, "load_index_titles", return_value={}),
            ):
                chats = app.list_archived_chats()

        self.assertEqual([chat.session_id for chat in chats], ["new", "old"])


if __name__ == "__main__":
    unittest.main()
