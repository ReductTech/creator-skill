from io import BytesIO
import unittest

import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright
from scripts.media import capture_slides
from scripts.visual_evaluation.svg_grid_conversion import svg_final_grid


class SvgGridConversionTests(unittest.TestCase):
    def test_preserves_measured_centered_text_layout(self):
        capture_slides.load_dependencies()
        with sync_playwright() as pw,capture_slides.launch_browser(pw) as browser:
            context=browser.new_context(viewport={"width":1600,"height":900},device_scale_factor=3)
            page=context.new_page()
            page.set_content('<html><body style="margin:0;background:white"><svg style="position:absolute;left:609.15625px;top:22.515625px;width:381.6875px;height:854.96875px" viewBox="-4 -2 250 560"><text x="49.2375" y="7" text-anchor="middle" font-family="Arial" font-size="8.04">34-layer residual</text></svg></body></html>')
            page.evaluate("()=>document.fonts.ready")
            ctm=page.locator("svg").evaluate("n=>{let m=n.getScreenCTM();return [m.a,m.b,m.c,m.d,m.e,m.f]}")
            matrix=[1/ctm[0],0.,0.,1/ctm[0],-ctm[4]/ctm[0],-ctm[5]/ctm[0]]
            before=page.locator("text").evaluate("n=>Array.from({length:n.getNumberOfChars()},(_,i)=>{let p=n.getStartPositionOfChar(i);return [p.x,p.y]})")
            record=svg_final_grid(page,matrix,ctm)
            after=page.locator("#paperfigure-final-grid text").evaluate("n=>{let m=n.getScreenCTM();return Array.from({length:n.getNumberOfChars()},(_,i)=>{let p=n.getStartPositionOfChar(i).matrixTransform(m);return [p.x*.75-4,p.y*.75-4]})}")
            self.assertLess(np.max(np.abs(np.array(before)-after)),1e-4)
            self.assertLess(record["原始文字排布保持"]["max_character_error_pt"],1e-4)
            context.close()

    def test_preserves_root_viewport_letterbox_clipping(self):
        capture_slides.load_dependencies()
        with sync_playwright() as pw,capture_slides.launch_browser(pw) as browser:
            context=browser.new_context(viewport={"width":1600,"height":900},device_scale_factor=3)
            page=context.new_page()
            page.set_content('<html><body style="margin:0;background:white"><svg style="position:absolute;left:51.25px;top:37.125px;width:400px;height:200px" viewBox="0 0 100 100"><rect x="-20" y="20" width="40" height="40" fill="red"/><rect x="-60" y="70" width="20" height="20" fill="blue"/></svg></body></html>')
            ctm=page.locator("svg").evaluate("n=>{let m=n.getScreenCTM();return [m.a,m.b,m.c,m.d,m.e,m.f]}")
            matrix=[1/ctm[0],0.,0.,1/ctm[0],-ctm[4]/ctm[0],-ctm[5]/ctm[0]]
            svg_final_grid(page,matrix,ctm,canvas=(-256,-16,912,432))
            raw=page.screenshot(clip={"x":0,"y":0,"width":304,"height":144},scale="device")
            arr=np.asarray(Image.open(BytesIO(raw)).convert("RGB"))
            for rgb,expected in (([255,0,0],[176,96,336,256]),([0,0,255],[56,296,96,376])):
                yy,xx=np.nonzero(np.all(arr==rgb,axis=2))
                self.assertEqual([int(xx.min()),int(yy.min()),int(xx.max()+1),int(yy.max()+1)],expected)
            context.close()

