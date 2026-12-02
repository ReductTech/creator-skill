"""Browser regressions for source units, nested SVG viewports and source clipping."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json,shutil,subprocess,unittest
from io import BytesIO
from PIL import Image
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[2]
BOX=[-3.25,-1.75,41.234567,5.234567]


class SVGViewportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=TemporaryDirectory();cls.folder=Path(cls.tmp.name)
        runtime=cls.folder/'runtime';runtime.mkdir()
        for p in (ROOT/'assets/shuku-react').glob('*'):
            if p.is_file():shutil.copy2(p,runtime/p.name)
        (runtime/'engine').mkdir()
        for name in ('component-groups.js','component-clipboard.js'):
            shutil.copy2(ROOT/'scripts/component_extraction/web'/name,runtime/'engine'/name)
        entry=cls.folder/'entry.ts'
        entry.write_text("import {mountSVG} from './runtime/svg-runtime';window.mountSource=mountSVG;",'utf-8')
        command=['node','-e','require("esbuild").buildSync({entryPoints:[process.argv[1]],bundle:true,format:"iife",outfile:process.argv[2]})',str(entry),str(cls.folder/'runtime.js')]
        subprocess.run(command,cwd=ROOT,check=True,capture_output=True)
        cls.pw=sync_playwright().start();cls.browser=cls.pw.chromium.launch(channel='chrome',headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close();cls.pw.stop();cls.tmp.cleanup()

    def setUp(self):
        self.page=self.browser.new_page(viewport={'width':240,'height':120})
        self.addCleanup(self.page.close)

    def mount(self,body,overflow='visible'):
        source=f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-3.25 -1.75 41.234567 5.234567" overflow="{overflow}">{body}</svg>'
        self.page.set_content('<style>body{margin:0}#camera{position:absolute;left:0;top:0;transform-origin:0 0;transform:matrix(1.37,0,0,1.37,53.125,29.375)}#host{width:41.234567px;height:5.234567px}</style><div id="camera"><div id="host"></div></div>')
        self.page.add_script_tag(path=str(self.folder/'runtime.js'))
        self.page.evaluate("source=>window.mountSource(document.querySelector('#host'),source,'viewport-asset','viewport-instance','viewport-source')",source)
        return source

    def test_fractional_viewports_keep_original_units_at_every_scale(self):
        self.mount('<path id="ink" d="M0 0H30V2H0Z"/>')
        for scale in (.5,1,1.33,2.3):
            actual=self.page.evaluate("""scale=>{document.querySelector('#camera').style.transform=`matrix(${scale},0,0,${scale},53.125,29.375)`;const host=document.querySelector('#host'),outer=host.shadowRoot.querySelector('svg'),source=outer.querySelector('svg'),m=source.getScreenCTM();return {matrix:[m.a,m.b,m.c,m.d,m.e,m.f],sourceBox:source.getAttribute('viewBox'),outerBox:outer.getAttribute('viewBox')}}""",scale)
            expected=[scale,0,0,scale,53.125+3.25*scale,29.375+1.75*scale]
            for a,b in zip(actual['matrix'],expected):self.assertAlmostEqual(a,b,places=5)
            self.assertEqual(actual['sourceBox'],'-3.25 -1.75 41.234567 5.234567')

    def test_nested_svg_dimensions_are_not_overridden_by_adapter_css(self):
        self.mount('<svg id="nested" x="7.125" y="0.25" width="8.8753" height="2.1257" viewBox="0 0 2 2" preserveAspectRatio="none"><path d="M0 0H2V2H0Z"/></svg>')
        result=self.page.evaluate("""()=>{const svg=document.querySelector('#host').shadowRoot.querySelector('svg svg svg'),m=svg.getScreenCTM();return {width:svg.getAttribute('width'),height:svg.getAttribute('height'),matrix:[m.a,m.b,m.c,m.d,m.e,m.f]}}""")
        self.assertEqual(result['width'],'8.8753');self.assertEqual(result['height'],'2.1257')
        for a,b in zip(result['matrix'],[1.37*8.8753/2,0,0,1.37*2.1257/2,53.125+1.37*(3.25+7.125),29.375+1.37*(1.75+.25)]):self.assertAlmostEqual(a,b,places=5)

    def test_explicit_source_overflow_still_clips_at_original_viewbox(self):
        self.mount('<path fill="red" d="M-3.25 -1.75H80V20H-3.25Z"/>','hidden')
        img=Image.open(BytesIO(self.page.screenshot())).convert('RGB')
        self.assertEqual(img.getpixel((80,32)),(255,0,0))
        self.assertEqual(img.getpixel((114,32)),(255,255,255))
        source=self.page.evaluate("()=>{const s=document.querySelector('#host').shadowRoot.querySelector('svg svg');return [s.getAttribute('overflow'),s.getAttribute('viewBox')]}" )
        self.assertEqual(source,['hidden','-3.25 -1.75 41.234567 5.234567'])


if __name__=='__main__':unittest.main(verbosity=2)
