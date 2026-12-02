"""Library generation uses exact exported SVGs and shared clipboard assets."""
import base64
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.component_extraction.component_library_page import build_library_page


class ComponentLibraryPageTests(unittest.TestCase):
    def fixture(self,root):
        index_root=root/'catalogue';index_root.mkdir();exports=root/'component-library/components';exports.mkdir(parents=True)
        svg='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 2"><path id="line" d="M0 0H10V2H0Z" fill="blue"/></svg>'
        folder=exports/'component-source';folder.mkdir();(folder/'component.svg').write_text(svg,encoding='utf-8')
        entry=index_root/'entries/e';entry.mkdir(parents=True);(entry/'representative.svg').write_text(svg,encoding='utf-8')
        catalogue={'entries':[{'entry_id':'asset-e','name':'图形','representative_instance_id':'component-source',
            'representative_svg':'entries/e/representative.svg','source_instance_count':1,
            'variants':[{'instance_ids':['component-source']}]}],
            'instances':[{'instance_id':'component-source','component_id':'component-source','name':'图形',
                'original_svg':'../component-library/components/component-source/component.svg','associated_labels':[]}],
            'assemblies':[]}
        return index_root,catalogue,svg

    def test_generated_pages_embed_the_actual_complete_svg(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);index,catalogue,svg=self.fixture(root)
            manifest=build_library_page(catalogue,index,root/'pages')
            page=(root/'pages/组件库.html').read_text('utf-8')
            self.assertIn(base64.b64encode(svg.encode()).decode(),page)
            self.assertIn('复制组件',page);self.assertIn('component-clipboard.js',page)
            self.assertTrue((root/'pages/复用画布.html').is_file())
            self.assertEqual(manifest['source_components'],1)
            copied=next(iter(manifest['actual_export_svg_sha256']))
            self.assertEqual((root/'pages'/copied).read_bytes(),svg.encode('utf-8'))
            self.assertIn('sourceComponentId',page)

    def test_missing_or_outside_svg_source_fails_instead_of_using_a_screenshot(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);index,catalogue,_=self.fixture(root)
            catalogue['entries'][0]['representative_svg']='../../outside.svg'
            with self.assertRaisesRegex(ValueError,'leaves'):build_library_page(catalogue,index,root/'pages')

    def test_source_ids_do_not_become_untrusted_output_paths(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);index,catalogue,svg=self.fixture(root)
            dangerous='../arbitrary-source'
            catalogue['entries'][0]['representative_instance_id']=dangerous
            catalogue['entries'][0]['variants'][0]['instance_ids']=[dangerous]
            catalogue['instances'][0].update(instance_id=dangerous,component_id=dangerous)
            result=build_library_page(catalogue,index,root/'pages')
            self.assertTrue(all(Path(p).parts[0]=='exports' and '..' not in Path(p).parts for p in result['actual_export_svg_sha256']))
            self.assertFalse((root/'arbitrary-source.svg').exists())


if __name__=='__main__':unittest.main()
