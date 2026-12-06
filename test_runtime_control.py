import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("runtime_control", Path(__file__).with_name("runtime-control.py"))
control = importlib.util.module_from_spec(spec)
spec.loader.exec_module(control)


class ControlTests(unittest.TestCase):
    def test_manifest_limits(self):
        data = {"schema": 1, "sites": {s: {"sha": "a"*40, "publish_enabled": s == "minna"} for s in control.SITES}}
        self.assertEqual(control.validate(data), data["sites"])
        data["sites"]["mynewgear"]["publish_enabled"] = True
        self.assertEqual(control.validate(data), data["sites"])
        data["sites"]["trunkroom"]["publish_enabled"] = True
        with self.assertRaises(ValueError):
            control.validate(data)
        data["sites"]["trunkroom"]["publish_enabled"] = False
        data["sites"]["minna"]["sha"] = "main"
        with self.assertRaises(ValueError):
            control.validate(data)

    def test_update_failure_restores_previous_values(self):
        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            base = home / "automation-common"
            base.mkdir()
            root = home / "minna-system"
            config = root / "config"
            config.mkdir(parents=True)
            pin = config / "common-release.sha"
            settings = config / "common-runtime.json"
            pin.write_text("a"*40 + "\n")
            settings.write_text('{"publish_enabled":false,"batch_limit":1}')
            old = settings.read_bytes()
            versions = root / "common-releases"
            versions.mkdir()
            (versions / "current").symlink_to("a"*40)
            requested = {"sha": "b"*40, "publish_enabled": True}
            with patch.object(control, "HOME", home), patch.object(control, "BASE", base), patch.object(control, "launch", side_effect=[1, 0]):
                with self.assertRaises(RuntimeError):
                    control.update("minna", requested)
                self.assertEqual(pin.read_text().strip(), "a"*40)
                self.assertEqual(settings.read_bytes(), old)
                self.assertFalse((base / "PAUSE-kajiplus.info").exists())
                self.assertFalse((config / "control-transaction.json").exists())
                self.assertEqual(json.loads((config / "control-rejected.json").read_bytes()), requested)
