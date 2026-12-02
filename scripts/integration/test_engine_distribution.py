"""Original frozen archive invariants against this checkout, without historical absolute paths."""
from pathlib import Path
import hashlib,importlib.util,json,shutil,subprocess,sys,tempfile,unittest,zipfile
ROOT=Path(__file__).resolve().parents[2]


class EngineDistributionTests(unittest.TestCase):
    def test_current_freeze_and_historical_d16_are_both_verifiable(self):
        lock=json.loads((ROOT/'references/integration/maintained-source-lock.json').read_text('utf-8'))
        historical=json.loads((ROOT/'references/integration/d16-source-lock.json').read_text('utf-8'))
        old=ROOT/'assets/component-extraction/history/d16-engine.zip'
        self.assertEqual(hashlib.sha256(old.read_bytes()).hexdigest(),historical['frozen_archive_sha256'])
        with zipfile.ZipFile(old) as z:
            self.assertEqual(set(z.namelist()),set(historical['files']))
            for name,want in historical['files'].items():self.assertEqual(hashlib.sha256(z.read(name)).hexdigest(),want)
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)
            for n in range(2):
                (out/'engine.zip.sha256').write_text(str(n)*64+'  engine.zip\n')
                subprocess.run([sys.executable,str(ROOT/'scripts/package_component_engine.py'),'--engine-root',str(ROOT),'--output-dir',str(out)],check=True,capture_output=True)
                digest=hashlib.sha256((out/'engine.zip').read_bytes()).hexdigest()
                self.assertEqual(digest,lock['archive_sha256'])
                manifest=json.loads((out/'engine-manifest.json').read_text('utf-8'))
                self.assertEqual(manifest['files'],lock['engine_files'])
                self.assertEqual((out/'engine.zip.sha256').read_text('ascii').split(),[digest,'engine.zip'])
                with zipfile.ZipFile(out/'engine.zip') as z:
                    self.assertIsNone(z.testzip())
                    self.assertEqual(set(z.namelist()),set(lock['engine_files']))

    def test_standalone_launcher_rejects_tampered_sidecar(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'scripts').mkdir();assets=root/'assets/component-extraction'
            subprocess.run([sys.executable,str(ROOT/'scripts/package_component_engine.py'),'--engine-root',str(ROOT),'--output-dir',str(assets)],check=True,capture_output=True)
            path=root/'scripts/paperfigure_components.py';shutil.copy2(ROOT/'scripts/paperfigure_components.py',path)
            (assets/'engine.zip.sha256').write_text('f'*64+'  engine.zip\n')
            spec=importlib.util.spec_from_file_location('isolated_integration_launcher',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
            with self.assertRaisesRegex(ValueError,'engine.zip.sha256'):module.resolve_engine(None)


if __name__=='__main__':unittest.main(verbosity=2)
