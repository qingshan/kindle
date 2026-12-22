import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "books"))
import readeck  # noqa: E402


class ReadeckSyncTest(unittest.TestCase):
    def test_same_title_articles_get_separate_files(self):
        bookmarks = [{"id": "aaa", "title": "Weekly Notes"},
                     {"id": "bbb", "title": "Weekly Notes"}]

        def convert(src, dst, **kwargs):
            dst.write_text(src.read_text())
            return True

        with tempfile.TemporaryDirectory() as tmp:
            argv = ["readeck.py", "--token", "x", "--out", tmp, "--archive-after-sync"]
            with mock.patch.object(sys, "argv", argv), \
                    mock.patch.object(readeck, "fetch_unread_bookmarks", return_value=bookmarks), \
                    mock.patch.object(readeck, "fetch_article_html",
                                      side_effect=lambda base, token, id_: (f"<p>body {id_}</p>", {})), \
                    mock.patch.object(readeck, "convert_to_azw3", side_effect=convert), \
                    mock.patch.object(readeck, "archive_bookmark") as archive, \
                    contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                readeck.main()

            section = Path(tmp) / "Readeck"
            for id_ in ("aaa", "bbb"):
                self.assertIn(f"body {id_}", (section / f"Weekly_Notes_{id_}.azw3").read_text())
            self.assertEqual([call.args[2] for call in archive.call_args_list], ["aaa", "bbb"])
            state = json.loads((Path(tmp) / ".readeck-state.json").read_text())
            self.assertEqual(state["synced_ids"], ["aaa", "bbb"])


if __name__ == "__main__":
    unittest.main()
