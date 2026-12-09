"""Tests for hooks/ticket-title-guard.py: only the final message is checked."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

HOOK = os.path.join(os.path.dirname(__file__), "..", "hooks", "ticket-title-guard.py")
spec = importlib.util.spec_from_file_location("ticket_title_guard", HOOK)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


def user(text):
    return {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": text}]}}


def result():
    return {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t", "content": "x"}]}}


def assistant(*blocks):
    return {"type": "assistant", "message": {"role": "assistant", "content": list(blocks)}}


def text(t):
    return {"type": "text", "text": t}


TOOL = {"type": "tool_use", "id": "t", "name": "Bash", "input": {}}


class ReplyText(unittest.TestCase):
    def test_narration_before_tool_call_is_ignored(self):
        entries = [user("go"), assistant(text("Checking HEY-2168 now"), TOOL), result(),
                   assistant(text("HEY-2168: the login times out"))]
        self.assertEqual(guard.reply_text(entries), "HEY-2168: the login times out")
        self.assertEqual(guard.bare_keys(guard.reply_text(entries)), [])

    def test_split_entries_per_block(self):
        entries = [user("go"), assistant(text("Looking at HEY-2168")), assistant(TOOL), result(),
                   assistant(text("Done."))]
        self.assertEqual(guard.reply_text(entries), "Done.")

    def test_bare_key_in_final_message_is_found(self):
        entries = [user("go"), assistant(text("Fixed HEY-2168."))]
        self.assertEqual(guard.bare_keys(guard.reply_text(entries)), ["HEY-2168"])

    def test_multi_text_final_message_joins(self):
        entries = [user("go"), assistant(TOOL), result(), assistant(text("a"), text("b"))]
        self.assertEqual(guard.reply_text(entries), "a\nb")

    def test_ends_with_tool_use_gives_none(self):
        self.assertIsNone(guard.reply_text([user("go"), assistant(text("HEY-1"), TOOL)]))

    def test_starts_turn_stops_at_user_message(self):
        entries = [assistant(text("old HEY-1")), user("next"), assistant(text("new"))]
        self.assertEqual(guard.reply_text(entries), "new")


class EndToEnd(unittest.TestCase):
    def run_hook(self, entries):
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as fh:
            fh.write("\n".join(json.dumps(e) for e in entries) + "\n")
        try:
            out = subprocess.run([sys.executable, "-S", HOOK], input=json.dumps({"transcript_path": fh.name}),
                                 capture_output=True, text=True).stdout
        finally:
            os.unlink(fh.name)
        return out

    def test_passes_with_titled_final_and_bare_narration(self):
        out = self.run_hook([user("go"), assistant(text("Checking HEY-2168"), TOOL), result(),
                             assistant(text("HEY-2168: the login times out"))])
        self.assertEqual(out.strip(), "")

    def test_blocks_bare_final(self):
        out = self.run_hook([user("go"), assistant(text("Fixed HEY-2168."))])
        self.assertEqual(json.loads(out)["decision"], "block")


if __name__ == "__main__":
    unittest.main()
