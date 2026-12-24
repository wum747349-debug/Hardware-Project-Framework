from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from snapshot import inventory, verify, REPO


class Snapshot(TestCase):
    def test_wrong_skill_missing_piece_and_replaced_index(self):
        with TemporaryDirectory() as temp:
            p = Path(temp)
            method = p / ".agents/skills/mock/SKILL.md"
            method.parent.mkdir(parents=True)
            method.write_bytes(b"selected")
            index = p / "manifest.json"
            index.write_text(json.dumps(dict(repository=REPO, commit="b"*40, files=inventory(p))))
            receipt = sha256(index.read_bytes()).hexdigest()
            verify(p, receipt)
            method.write_bytes(b"other")
            self.assertRaises(ValueError, verify, p, receipt)
            method.unlink()
            self.assertRaises(ValueError, verify, p, receipt)
            index.write_bytes(b"{}")
            self.assertRaises(ValueError, verify, p, receipt)
