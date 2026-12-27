import sys
import unittest
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[1] / "src")]

from fakes import Rig  # noqa: E402
from mumbles import main  # noqa: E402


class State(unittest.TestCase):
    def test_icon_follows_what_mumbles_does(self):
        rig = Rig()
        self.addCleanup(rig.device.stop)
        self.assertEqual(rig.app.state(), "ready")
        rig.app._start_recording()
        self.assertEqual(rig.app.state(), "listening")
        rig.app.recorder.stop_recording()
        with rig.app.processing_lock:
            self.assertEqual(rig.app.state(), "working")
        rig.device.hidraw1_fd = None
        self.assertEqual(rig.app.state(), "unplugged")

    def test_every_state_has_an_icon(self):
        root = Path(__file__).parents[1]
        for name in ("", "-listening", "-working", "-unplugged"):
            self.assertTrue((root / "icons" / f"net.vyechi.Mumbles{name}.svg").exists())

    def test_only_one_runs(self):
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            old = os.environ.get("XDG_RUNTIME_DIR")
            os.environ["XDG_RUNTIME_DIR"] = folder
            try:
                first = main.only_one()
                self.assertTrue(first)
                self.assertIsNone(main.only_one())
                first.close()
                self.assertTrue(main.only_one())
            finally:
                if old is None:
                    del os.environ["XDG_RUNTIME_DIR"]
                else:
                    os.environ["XDG_RUNTIME_DIR"] = old


if __name__ == "__main__":
    unittest.main()
