"""Validate the portable install boundary independently of the sample paper."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.paperfigure_shuku import install


class ShukuAdapterTests(unittest.TestCase):
    def test_legacy_pdf_scene_without_verified_assembly_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);module=folder/'module';module.mkdir()
            (module/'outlines.json').write_text('{}',encoding='utf-8')
            scene=folder/'unverified.json'
            scene.write_text(json.dumps({'protocol':'paperfigure-scene-v1','source':{'kind':'pdf_objects'},'nodes':{},'assets':{}}),encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'PDF_ASSEMBLY_PROOF_REQUIRED'):install(module,scene)
            self.assertFalse((module/'components').exists())
            self.assertFalse((module/'assets').exists())

    def test_install_preserves_bytes_and_frozen_engine_and_existing_entries(self):
        svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="-2 4 10 20"><path d="M0 4L4 9"/></svg>\r\n'
        key = 'svg-' + hashlib.sha256(svg.encode()).hexdigest()
        scene = {'protocol': 'paperfigure-scene-v1', 'assets': {key: {'svg': svg, 'viewBox': [-2, 4, 10, 20]}},
                 'nodes': {'original': {'id': 'original', 'kind': 'component'}}}
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp); module = folder / 'independent'; module.mkdir()
            (module / 'outlines.json').write_text('{"id":"keep-this-id"}', encoding='utf-8')
            (module / 'Page.tsx').write_text('original entry', encoding='utf-8')
            source = folder / 'scene.json'; raw = json.dumps(scene, ensure_ascii=False).encode('utf-8-sig'); source.write_bytes(raw)
            result = install(module, source)
            self.assertTrue(result['scene_bytes_preserved'])
            self.assertEqual((module / 'assets/paperfigure.scene.json').read_bytes(), raw)
            for name in ('component-groups.js', 'component-clipboard.js'):
                self.assertEqual((module / 'components/paperfigure/engine' / name).read_bytes(),
                                 (ROOT / 'scripts/component_extraction/web' / name).read_bytes())
            self.assertEqual((module / 'Page.tsx').read_text(), 'original entry')
            self.assertEqual(json.loads((module / 'outlines.json').read_text())['id'], 'keep-this-id')
            with self.assertRaises(ValueError): install(module, source)
            install(module, source, True)
            history = list((module / '_scratchpad/paperfigure-history').iterdir())
            self.assertEqual(len(history), 1)
            self.assertEqual((history[0] / 'paperfigure.scene.json').read_bytes(), raw)
            self.assertTrue((history[0] / 'paperfigure/PaperFigure.tsx').is_file())
            source.write_text(json.dumps({**scene, 'assets': {key: {'svg': svg+' ', 'viewBox': [-2,4,10,20]}}}), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'ASSET_HASH_MISMATCH'): install(module, source, True)
            self.assertEqual((module / 'assets/paperfigure.scene.json').read_bytes(), raw)


if __name__ == '__main__': unittest.main(verbosity=2)
