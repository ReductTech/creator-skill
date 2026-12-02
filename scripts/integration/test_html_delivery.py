"""Real browser roundtrips for the added HTML delivery boundary."""
from pathlib import Path
import json,sys,tempfile,unittest
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from scripts.paperfigure_html import inline_page
from scripts.component_extraction.group_api import operate
from scripts.media import capture_slides
from playwright.sync_api import sync_playwright


def scene():
    svg='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 30 20">\r\n<path id="source" fill="#087b89" d="M0 0H30V20H0Z"/>\r\n</svg>'
    state=None;keys=[]
    for i in range(2):
        answer=operate(state,'component_add',{'svg':svg,'source_component_id':'source-'+str(i),'matrix':[1,0,0,1,40*i,50],'placement':{'unit':'pt','component_to_figure_matrix':[1,0,0,1,40*i,50]}})
        state=answer['state'];keys.append(answer['result']['component_id'])
    return operate(state,'group',{'ids':keys,'name':'Editable pair'})['state']


class HTMLDeliveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):capture_slides.load_dependencies()

    def test_two_download_reopen_roundtrips_preserve_full_hierarchy_bytes_and_placement(self):
        with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw,capture_slides.launch_browser(pw) as browser:
            root=Path(tmp);state=scene();path=root/'first.html';path.write_text(inline_page(state),encoding='utf-8')
            ctx=browser.new_context(accept_downloads=True);page=ctx.new_page();requests=[]
            page.on('request',lambda r:requests.append(r.url) if r.url.startswith(('http:','https:')) else None)
            for n in range(2):
                page.goto(path.as_uri());page.wait_for_function("document.documentElement.dataset.paperfigureReady==='true'")
                actual=page.evaluate('reuseCanvas.exportState()')
                if n==0:
                    # Browser rendering adds actual SVG bounds evidence to bridge-created state.
                    self.assertEqual(actual['assets'],state['assets'])
                    self.assertEqual(set(actual['nodes']),set(state['nodes']))
                    for key,node in state['nodes'].items():
                        for field in ('kind','matrix','parent_id','placement','source_component_id'):
                            self.assertEqual(actual['nodes'][key].get(field),node.get(field))
                    state=actual
                else:self.assertEqual(actual,state)
                self.assertEqual(page.locator('.pf-instance').count(),2)
                self.assertEqual(page.locator('.pf-group-tools').count(),1)
                with page.expect_download() as download:page.locator('#paperfigure-save-html').click()
                path=root/('saved-'+str(n)+'.html');download.value.save_as(path)
            page.goto(path.as_uri());page.wait_for_function("document.documentElement.dataset.paperfigureReady==='true'")
            self.assertEqual(page.evaluate('reuseCanvas.exportState()'),state)
            self.assertEqual(requests,[])
            page.evaluate("async()=>{await reuseCanvas.execute('group_update',{id:reuseCanvas.getSelectedId(),translate:[10,20],scale:1.25})}")
            updated=page.evaluate('reuseCanvas.exportState()');self.assertNotEqual(updated['nodes'],state['nodes']);self.assertEqual(updated['assets'],state['assets'])

    def test_tampered_svg_fails_existing_hash_validation(self):
        with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw,capture_slides.launch_browser(pw) as browser:
            state=scene();next(iter(state['assets'].values()))['svg']+=' '
            path=Path(tmp)/'tampered.html';path.write_text(inline_page(state),encoding='utf-8')
            page=browser.new_page();page.goto(path.as_uri());page.wait_for_function("document.querySelector('#status').dataset.kind==='error'")
            self.assertNotEqual(page.get_attribute('html','data-paperfigure-ready'),'true')
            self.assertEqual(page.evaluate('reuseCanvas.getInstances().length'),0)


if __name__=='__main__':unittest.main(verbosity=2)
