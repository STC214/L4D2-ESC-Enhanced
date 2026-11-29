"""Fault-injection tests for portable tool-directory promotion."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import deploy_portable_release as deployment


class PortablePromotionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.prod = root / 'product'
        self.prod.mkdir()
        self.old = {deployment.EXE: b'old exe', 'docs/manual.md': b'old manual', 'game/file.vpk': b'payload'}
        self.new = self.old | {deployment.EXE: b'new exe', 'docs/manual.md': b'new manual',
                               'evidence/review.json': b'new proof'}
        self.new['game/renamed.vpk'] = self.new.pop('game/file.vpk')
        for key, value in self.old.items():
            deployment.binary(self.prod / key, value)
        self.private = self.prod / 'CSP_Spray_Data/slots.json'
        deployment.binary(self.private, b'original user data')
        override = patch.multiple(deployment, BACKUP=root / 'before', STAGED=root / 'after')
        override.start()
        self.addCleanup(override.stop)
        self.changed = deployment.stage(self.old, self.new)

    def snapshot(self):
        return {p.relative_to(self.prod).as_posix(): p.read_bytes()
                for p in self.prod.rglob('*') if p.is_file()}

    def test_success_idempotent_and_exact_rollback(self):
        before = self.snapshot()
        self.assertTrue(deployment.transition(self.prod, self.old, self.new, self.changed))
        self.assertEqual(self.snapshot(), self.new | {'CSP_Spray_Data/slots.json': b'original user data'})
        self.assertEqual(deployment.transition(self.prod, self.old, self.new, self.changed), [])
        deployment.transition(self.prod, self.old, self.new, self.changed, reverse=True)
        self.assertEqual(self.snapshot(), before)

    def test_partial_write_failure_restores_every_promoted_file(self):
        before = self.snapshot()
        original = deployment.copy_verified

        def failing_copy(source, dest, expected):
            original(source, dest, expected)
            if dest.name == deployment.EXE and deployment.STAGED in source.parents:
                raise OSError('fixture: failed after EXE replacement')

        with patch.object(deployment, 'copy_verified', failing_copy), self.assertRaises(OSError):
            deployment.transition(self.prod, self.old, self.new, self.changed)
        self.assertEqual(self.snapshot(), before)

    def test_unknown_managed_bytes_and_private_paths_are_rejected(self):
        deployment.binary(self.prod / 'docs/manual.md', b'external edit')
        before = self.snapshot()
        with self.assertRaises(AssertionError):
            deployment.transition(self.prod, self.old, self.new, self.changed)
        self.assertEqual(self.snapshot(), before)
        for key in ('../escape', 'CSP_Spray_Data/slots.json', 'docs\\test.md'):
            with self.subTest(key=key), self.assertRaises(AssertionError):
                deployment.target(self.prod, key)


if __name__ == '__main__':
    unittest.main(verbosity=2)
