"""Linux installation boundaries for the two independently installed plugins."""

import json
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class TestInstall(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name) / "DV project"
        self.plugins = self.project / ".agents/plugins"
        self.skills = self.project / ".agents/skills"
        self.settings = self.project / ".claude/settings.local.json"
        for directory in (self.plugins, self.skills, self.settings.parent):
            directory.mkdir(parents=True)
        self.mount = self.plugins / "dv-methodology-kit"

    def install(self, *args, check=True):
        return subprocess.run(
            ["bash", str(ROOT / "scripts/install.sh"), "--target", str(self.project), *args],
            check=check, capture_output=True, text=True,
        )

    def test_mount_and_unmount_preserve_other_plugin_and_user_skills(self):
        external = self.plugins / "xverif"
        external.mkdir()
        config = external / "mcp.json"
        config.write_text('{"mcpServers":{"xverif":{}}}', encoding="utf-8")
        marker = self.skills / "xverif" / "SKILL.md"
        marker.parent.mkdir()
        marker.write_text("local content", encoding="utf-8")
        linked = ["x-npi", "xsimdebug", "xverif-admin", "xwiki"]
        for name in linked + ["dv-review"]:
            (self.skills / name).symlink_to(external, target_is_directory=True)
        self.settings.write_text('{"skillOverrides":{"xverif":"on"}}', encoding="utf-8")

        for args in ((), (), ("--uninstall",)):
            self.install(*args)
            if args:
                self.assertFalse(self.mount.is_symlink())
            else:
                self.assertTrue(self.mount.is_symlink())
                self.assertEqual(self.mount.resolve(), ROOT)
            self.assertEqual(config.read_text(encoding="utf-8"), '{"mcpServers":{"xverif":{}}}')
            self.assertEqual(marker.read_text(encoding="utf-8"), "local content")
            for name in linked:
                self.assertTrue((self.skills / name).is_symlink())
                self.assertEqual((self.skills / name).resolve(), external)
            self.assertFalse((self.skills / "dv-review").is_symlink())
            overrides = json.loads(self.settings.read_text(encoding="utf-8"))["skillOverrides"]
            self.assertEqual(overrides["xverif"], "on")
            self.assertEqual(overrides["dv-review"], "off")

    def test_invalid_settings_are_preserved(self):
        self.settings.write_text('{"xverif":', encoding="utf-8")
        self.assertNotEqual(self.install(check=False).returncode, 0)
        self.assertEqual(self.settings.read_text(encoding="utf-8"), '{"xverif":')
        self.assertFalse(self.mount.is_symlink())

    def test_real_directory_at_mount_is_never_removed(self):
        self.mount.mkdir()
        for args in ((), ("--uninstall",)):
            result = self.install(*args, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("non-symlink", result.stderr)
            self.assertTrue(self.mount.is_dir())
