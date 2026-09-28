import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import factory_v4_1_7_tokenizer_cache_closure as f


class EvidenceTests(unittest.TestCase):
    def test_parse_test_count(self):
        self.assertEqual(f.parse_test_count('Ran 439 tests in 12.34s\nOK\n'), 439)

    def test_parse_test_count_uses_last(self):
        self.assertEqual(f.parse_test_count('Ran 3 tests in 1s\nRan 10 tests in 2s\n'), 10)

    def test_parse_test_count_missing(self):
        self.assertEqual(f.parse_test_count('nothing'), 0)

    def test_sha256_file(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / 'a.bin'
            p.write_bytes(b'abc')
            self.assertEqual(f.sha256_file(p), hashlib.sha256(b'abc').hexdigest())

    def test_sidecar_verification_pass(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            z = td / 'x.zip'
            z.write_bytes(b'zipbytes')
            s = td / 'x.zip.sha256'
            s.write_text(f"{hashlib.sha256(b'zipbytes').hexdigest()}  x.zip\n", encoding='ascii')
            self.assertTrue(f.verify_sidecar(z, s)['verified'])

    def test_sidecar_verification_rejects_wrong_hash(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            z = td / 'x.zip'; z.write_bytes(b'zipbytes')
            s = td / 'x.zip.sha256'; s.write_text('0'*64 + '  x.zip\n', encoding='ascii')
            self.assertFalse(f.verify_sidecar(z, s)['verified'])

    def test_zip_member_manifest_pass(self):
        with tempfile.TemporaryDirectory() as td:
            zpath = Path(td) / 'r.zip'
            data = b'hello'
            manifest = {'A.txt': hashlib.sha256(data).hexdigest()}
            with zipfile.ZipFile(zpath, 'w') as z:
                z.writestr('A.txt', data)
                z.writestr('EVIDENCE_MANIFEST.json', json.dumps(manifest))
            self.assertTrue(f.verify_zip_member_manifest(zpath)['verified'])

    def test_zip_member_manifest_detects_tamper(self):
        with tempfile.TemporaryDirectory() as td:
            zpath = Path(td) / 'r.zip'
            with zipfile.ZipFile(zpath, 'w') as z:
                z.writestr('A.txt', b'changed')
                z.writestr('EVIDENCE_MANIFEST.json', json.dumps({'A.txt': hashlib.sha256(b'original').hexdigest()}))
            self.assertFalse(f.verify_zip_member_manifest(zpath)['verified'])

    def test_paths_present(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); (root/'a').mkdir(); (root/'a/b.txt').write_text('x')
            self.assertTrue(f.paths_present(root, ['a/b.txt']))
            self.assertFalse(f.paths_present(root, ['a/missing.txt']))

    def test_baseline_required_prior_stages_are_closed_set(self):
        required = {
            'pi_preserved_evidence', 'claude_corrected_audit', 'clawd_corrected_audit',
            'ram_pre_cline', 'ram_post_cline'
        }
        src = Path(f.__file__).read_text(encoding='utf-8')
        for name in required:
            self.assertIn(name, src)


if __name__ == '__main__':
    unittest.main()
