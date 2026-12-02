"""Version gates, dependency-free help and original-PDF record verification."""
from copy import deepcopy
import importlib.metadata
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import pymupdf

from scripts.component_extraction import runtime_contract as runtime
from scripts.component_extraction.record_compatibility import verify_record
from scripts.component_extraction.run_extraction import run_extraction


class ExecutionContractTests(unittest.TestCase):
    def assert_invalid_job(self,path,value,raw=False):
        path.write_text(value if raw else json.dumps(value),encoding='utf-8')
        receipt=path.with_suffix('.result.json')
        launcher=Path(runtime.__file__).with_name('paperfigure_components.py')
        result=subprocess.run([sys.executable,'-X','utf8','-B',str(launcher),'run','--job',str(path),'--result',str(receipt)],
            capture_output=True,text=True,encoding='utf-8')
        self.assertEqual(result.returncode,2,result.stdout+result.stderr)
        data=json.loads(result.stdout)
        self.assertEqual(data['status'],'failed');self.assertEqual(data['exit_code'],2)
        self.assertEqual(data['error']['code'],'INVALID_JOB')
        self.assertEqual(json.loads(receipt.read_text('utf-8'))['error']['code'],'INVALID_JOB')
        self.assertNotIn('Traceback',result.stderr)

    def test_json_job_outer_must_be_an_object(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'bad-outer.json'
            for value in ([],None,'text',7,True):
                with self.subTest(value=value):self.assert_invalid_job(path,value)
            self.assert_invalid_job(path,'{invalid-json',raw=True)

    def test_json_job_parameters_must_be_an_object(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'bad-parameters.json'
            for value in ([],None,'text',7,True):
                with self.subTest(value=value):self.assert_invalid_job(path,{'schema_version':1,'action':'doctor','parameters':value})
            self.assert_invalid_job(path,{'schema_version':1,'action':'doctor'})

    def fixture(self,root):
        pdf=root/'source.pdf'
        with pymupdf.open() as doc:
            page=doc.new_page(width=160,height=80);page.insert_text((15,35),'A B');doc.save(pdf)
        ex,_=run_extraction(pdf,1,None,root/'extract');return pdf,ex

    def test_requirements_are_exactly_the_declared_versions(self):
        rules=runtime.contract();text=(Path(runtime.__file__).with_name('requirements.txt')).read_text('utf-8')
        self.assertEqual(set(text.splitlines()),{k+'=='+v for k,v in {**rules['core'],**rules['browser']}.items()})
        self.assertEqual(rules['python'],{'implementation':'CPython','version':'3.13.0'})

    def test_missing_and_mismatched_dependencies_share_the_processing_gate(self):
        original=runtime.metadata.version
        def version(name):
            if name=='PyMuPDF':return '1.26.6'
            if name=='pypdf':raise importlib.metadata.PackageNotFoundError(name)
            return original(name)
        with patch.object(runtime.metadata,'version',side_effect=version):
            report=runtime.environment_report(pip_proxy='http://127.0.0.1:17997')
            self.assertEqual(report['status'],'unsupported_environment')
            self.assertEqual(report['dependencies']['PyMuPDF']['actual'],'1.26.6')
            self.assertEqual(report['dependencies']['pypdf']['status'],'missing')
            self.assertIn('--proxy',report['repair']['commands_argv'][1])
            with self.assertRaises(runtime.ExecutionError) as caught:runtime.require_environment()
            self.assertEqual(caught.exception.code,'ENVIRONMENT_UNSUPPORTED')

    def test_help_and_doctor_run_without_site_dependencies(self):
        launcher=Path(runtime.__file__).with_name('paperfigure_components.py')
        r=subprocess.run([sys.executable,'-S',str(launcher),'--help'],capture_output=True,text=True,encoding='utf-8')
        self.assertEqual(r.returncode,0,r.stderr);self.assertIn('verify-record',r.stdout)
        r=subprocess.run([sys.executable,'-X','utf8','-S',str(launcher),'doctor'],capture_output=True,text=True,encoding='utf-8')
        self.assertEqual(r.returncode,2,r.stderr);data=json.loads(r.stdout)
        self.assertEqual(data['environment']['dependencies']['PyMuPDF']['status'],'missing')
        r=subprocess.run([sys.executable,'-X','utf8','-S',str(Path(runtime.__file__).with_name('run_extraction.py')),'--help'],capture_output=True,text=True,encoding='utf-8')
        self.assertEqual(r.returncode,0,r.stderr)

    def test_new_extraction_records_actual_producer_versions(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);_,ex=self.fixture(root)
            self.assertEqual(ex['producer_environment']['dependencies']['PyMuPDF'],'1.28.2')
            self.assertEqual(ex['producer_environment']['extractor']['version'],'5.3.0')
            self.assertEqual(runtime.require_record(ex),'producer_environment_matches')

    def test_unknown_record_is_not_guessed_and_original_pdf_can_verify_copy(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);pdf,ex=self.fixture(root);ex.pop('producer_environment')
            original=root/'extract/primitives.json';original.write_text(json.dumps(ex,ensure_ascii=False),encoding='utf-8');before=original.read_bytes()
            with self.assertRaises(runtime.ExecutionError) as caught:runtime.require_record(ex)
            self.assertEqual(caught.exception.exit_code,3)
            verify_record(original,pdf,root/'verified')
            result=json.loads((root/'verified/primitives.json').read_text('utf-8'))
            self.assertIsNone(result['producer_environment'])
            self.assertTrue(result['compatibility_verification']['producer_version_unknown'])
            self.assertEqual(runtime.require_record(result,root/'verified'),'verified_reader_environment_matches')
            self.assertEqual(original.read_bytes(),before)

    def test_known_cross_version_is_pending_before_text_lookup(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);_,ex=self.fixture(root)
            ex['producer_environment']['dependencies']['PyMuPDF']='1.26.6'
            with self.assertRaises(runtime.ExecutionError) as caught:runtime.require_record(ex)
            self.assertEqual(caught.exception.code,'RECORD_COMPATIBILITY_UNVERIFIED')
            self.assertEqual(caught.exception.exit_code,3)
            self.assertNotIn('missing glyph',str(caught.exception))

    def test_segmentation_difference_is_unproven_not_a_missing_glyph(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);pdf,ex=self.fixture(root);ex.pop('producer_environment')
            char=next(p for p in ex['primitives'] if p['element_type']=='character')
            char['source']['character']+=10
            original=root/'extract/primitives.json';original.write_text(json.dumps(ex),encoding='utf-8');before=original.read_bytes()
            with self.assertRaises(runtime.ExecutionError) as caught:verify_record(original,pdf,root/'unverified')
            self.assertEqual(caught.exception.exit_code,3)
            report=json.loads((root/'unverified/compatibility-report.json').read_text('utf-8'))
            self.assertTrue(report['not_a_missing_glyph_diagnosis'])
            self.assertIn('segmentation_location_difference',[d['reason'] for d in report['differences']])
            self.assertFalse((root/'unverified/primitives.json').exists())
            self.assertEqual(original.read_bytes(),before)

    def test_json_job_paths_are_relative_to_job_and_receipt_is_structured(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            with pymupdf.open() as doc:doc.new_page(width=160,height=80);doc.save(root/'source.pdf')
            jobs=root/'jobs';jobs.mkdir();job=jobs/'extract.json'
            job.write_text(json.dumps({'schema_version':1,'action':'extract','parameters':{'pdf':'../source.pdf','page':1,'bbox':[-1,0,160,80],'output':'../fresh'},
                'result_file':'../results/extract.json'}),encoding='utf-8')
            launcher=Path(runtime.__file__).with_name('paperfigure_components.py')
            r=subprocess.run([sys.executable,'-X','utf8','-B',str(launcher),'run','--job',str(job)],cwd=root,capture_output=True,text=True,encoding='utf-8')
            self.assertEqual(r.returncode,0,r.stdout+r.stderr)
            result=json.loads((root/'results/extract.json').read_text('utf-8'))
            self.assertEqual(result['status'],'success');self.assertEqual(result['exit_code'],0)
            self.assertTrue((root/'fresh/primitives.json').is_file())


if __name__=='__main__':unittest.main()
