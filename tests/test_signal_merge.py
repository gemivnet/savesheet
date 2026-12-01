import tempfile
import unittest
from pathlib import Path

from backup_manager import signal_merge

HEAD = "Conversation: Group (abc)\n\n"


def msg(sender, sent, body, typ="incoming", extra=""):
    lines = []
    if sender:
        lines.append(f"From: {sender}")
    lines += [f"Type: {typ}", f"Sent: {sent}", f"Received: {sent}"]
    if extra:
        lines.append(extra)
    return "\n".join(lines) + "\n\n" + body


def transcript(*blocks):
    return HEAD + "\n\n".join(blocks) + "\n"


A = msg("Alice (+1)", "Fri, 16 Oct 2026 21:54:46 -0500", "How was the trip?")
B = msg("You", "Fri, 16 Oct 2026 22:03:12 -0500", "back home now", typ="outgoing")
C = msg("Alice (+1)", "Sat, 31 Oct 2026 09:45:10 -0500", "Happy Friday")
D = msg("Bob (+2)", "Thu, 26 Nov 2026 13:30:00 -0600", "see you soon")
NOTE = "Type: keychange\nSent: Sun, 27 Sep 2026 11:58:45 -0500\nReceived: Sun, 27 Sep 2026 11:58:45 -0500"


class Merge(unittest.TestCase):
    def test_expired_messages_are_put_back_in_time_order(self):
        old = transcript(A, B, C)
        new = transcript(C, D)  # A and B have disappeared from Signal
        merged, n = signal_merge.merge(new, [old])
        self.assertEqual(n, 2)
        self.assertEqual(merged, transcript(A, B, C, D))

    def test_new_export_wins_for_the_same_message(self):
        edited = msg("Alice (+1)", "Sat, 31 Oct 2026 09:45:10 -0500", "Happy Friday!!",
                     extra="Reaction: ❤️ from Bob")
        merged, n = signal_merge.merge(transcript(edited), [transcript(C)])
        self.assertEqual(n, 0)
        self.assertIn("Happy Friday!!", merged)
        self.assertNotIn("Happy Friday\n", merged.replace("Happy Friday!!", ""))

    def test_nothing_to_add_returns_the_new_text_untouched(self):
        new = transcript(A, B, C)
        merged, n = signal_merge.merge(new, [transcript(A, C)])
        self.assertEqual((merged, n), (new, 0))

    def test_idempotent(self):
        merged, _ = signal_merge.merge(transcript(D), [transcript(A, B, C)])
        again, n = signal_merge.merge(merged, [transcript(A, B, C)])
        self.assertEqual((again, n), (merged, 0))

    def test_notifications_without_from_are_kept_too(self):
        merged, n = signal_merge.merge(transcript(C), [transcript(NOTE, C)])
        self.assertEqual(n, 1)
        self.assertEqual(merged, transcript(NOTE, C))

    def test_blank_lines_inside_a_message_do_not_split_it(self):
        multi = msg("You", "Fri, 16 Oct 2026 22:04:00 -0500", "line one\n\nline two", typ="outgoing")
        merged, n = signal_merge.merge(transcript(C), [transcript(multi, C)])
        self.assertEqual(n, 1)
        self.assertIn("line one\n\nline two", merged)

    def test_several_old_copies_union(self):
        merged, n = signal_merge.merge(transcript(D), [transcript(A, C), transcript(B, C)])
        self.assertEqual(n, 3)
        self.assertEqual(merged, transcript(A, B, C, D))


class SameSecond(unittest.TestCase):
    """Two different messages can share From, Type and Sent: forwards and quick bursts."""

    ONE = msg("Bob (+2)", "Sat, 31 Oct 2026 10:00:00 -0500", "first of a burst")
    TWO = msg("Bob (+2)", "Sat, 31 Oct 2026 10:00:00 -0500", "second of a burst")

    def assert_holds(self, merged, *blocks):
        """Exactly these messages; order inside one second is not promised."""
        self.assertCountEqual(signal_merge.split_transcript(merged)[1], blocks)

    def test_both_expired_are_both_kept(self):
        merged, n = signal_merge.merge(transcript(D), [transcript(self.ONE, self.TWO)])
        self.assertEqual(n, 2)
        self.assertEqual(merged, transcript(self.ONE, self.TWO, D))

    def test_the_one_that_expired_is_kept_beside_the_survivor(self):
        merged, n = signal_merge.merge(transcript(self.ONE, D), [transcript(self.ONE, self.TWO)])
        self.assertEqual(n, 1)
        self.assert_holds(merged, self.ONE, self.TWO, D)

    def test_rerun_adds_nothing(self):
        old = transcript(self.ONE, self.TWO)
        merged, _ = signal_merge.merge(transcript(D), [old])
        again, n = signal_merge.merge(merged, [merged, old])
        self.assertEqual((again, n), (merged, 0))

    def test_identical_twins_are_both_kept_once(self):
        merged, n = signal_merge.merge(transcript(D), [transcript(self.ONE, self.ONE), transcript(self.ONE)])
        self.assertEqual(n, 2)
        self.assertEqual(merged, transcript(self.ONE, self.ONE, D))

    def test_a_new_reaction_does_not_duplicate_a_message(self):
        reacted = msg("Bob (+2)", "Sat, 31 Oct 2026 10:00:00 -0500", "first of a burst",
                      extra="Reaction: ❤️ from Alice")
        merged, n = signal_merge.merge(transcript(reacted, self.TWO), [transcript(self.ONE, self.TWO)])
        self.assertEqual((merged, n), (transcript(reacted, self.TWO), 0))

    def test_older_copy_holding_only_the_other_message(self):
        # the newest old copy shows the key is shared, so a lone older block is not "an edit"
        merged, n = signal_merge.merge(transcript(self.ONE), [transcript(self.ONE), transcript(self.TWO),
                                                              transcript(self.ONE, self.TWO)])
        self.assertEqual(n, 1)
        self.assert_holds(merged, self.ONE, self.TWO)


class Main(unittest.TestCase):
    def test_merges_staging_against_dest_and_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            for d in ("staging", "dest", "history"):
                (t / d).mkdir()
            name = "Group (abc).txt"
            (t / "staging" / name).write_text(transcript(D), encoding="utf-8")
            (t / "dest" / name).write_text(transcript(B, C), encoding="utf-8")
            (t / "history" / "Group (abc).20261112-082839.txt").write_text(transcript(A), encoding="utf-8")
            (t / "history" / "Group (abc) other.20261112-082839.txt").write_text(
                transcript(msg("X", "Mon, 1 Jun 2026 10:00:00 -0500", "not this chat")), encoding="utf-8")
            (t / "staging" / "New chat (x).txt").write_text(transcript(A), encoding="utf-8")
            rc = signal_merge.main(["--staging", str(t / "staging"), "--dest", str(t / "dest"),
                                    "--history", str(t / "history")])
            self.assertEqual(rc, 0)
            self.assertEqual((t / "staging" / name).read_text(encoding="utf-8"), transcript(A, B, C, D))
            self.assertEqual((t / "staging" / "New chat (x).txt").read_text(encoding="utf-8"), transcript(A))

    def test_crlf_files_stay_crlf(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            (t / "s").mkdir()
            (t / "d").mkdir()
            (t / "s" / "c.txt").write_bytes(transcript(D).replace("\n", "\r\n").encode())
            (t / "d" / "c.txt").write_bytes(transcript(A).replace("\n", "\r\n").encode())
            signal_merge.main(["--staging", str(t / "s"), "--dest", str(t / "d")])
            raw = (t / "s" / "c.txt").read_bytes().decode()
            self.assertEqual(raw, transcript(A, D).replace("\n", "\r\n"))

    def test_unreachable_history_is_not_fatal(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            (t / "s").mkdir()
            (t / "d").mkdir()
            rc = signal_merge.main(["--staging", str(t / "s"), "--dest", str(t / "d"),
                                    "--history", str(t / "nope")])
            self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
