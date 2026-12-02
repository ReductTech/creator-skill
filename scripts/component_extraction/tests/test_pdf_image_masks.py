from base64 import b64decode,b64encode
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

import pymupdf
from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject,NameObject,NumberObject,DecodedStreamObject,ArrayObject

from scripts.component_extraction.pdf_image_assets import recover_image,ImageMaskError
from scripts.component_extraction.run_extraction import run_extraction
from scripts.component_extraction.component_exporter import export_components
from scripts.component_extraction.component_quality_validation import audit_component


class PdfImageMaskTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)

    def fixture(self,mask=(0,64,128,255),mask_size=(2,2),channels=1,native_alpha=None):
        writer=PdfWriter();page=writer.add_blank_page(2,2)
        image=DecodedStreamObject()
        image.update({NameObject('/Type'):NameObject('/XObject'),NameObject('/Subtype'):NameObject('/Image'),
            NameObject('/Width'):NumberObject(2),NameObject('/Height'):NumberObject(2),
            NameObject('/BitsPerComponent'):NumberObject(8),NameObject('/ColorSpace'):NameObject('/DeviceRGB')})
        if native_alpha is None:image.set_data(bytes([64,128,192])*4)
        else:
            rgba=Image.new('RGBA',(2,2));rgba.putdata([(64,128,192,a) for a in native_alpha])
            buf=BytesIO();rgba.save(buf,format='JPEG2000')
            image.set_data(buf.getvalue());image[NameObject('/Filter')]=NameObject('/JPXDecode')
            image[NameObject('/SMaskInData')]=NumberObject(1)
        soft=DecodedStreamObject();soft.set_data(bytes(mask)*channels)
        soft.update({NameObject('/Type'):NameObject('/XObject'),NameObject('/Subtype'):NameObject('/Image'),
            NameObject('/Width'):NumberObject(mask_size[0]),NameObject('/Height'):NumberObject(mask_size[1]),
            NameObject('/BitsPerComponent'):NumberObject(8),
            NameObject('/ColorSpace'):NameObject('/DeviceGray' if channels==1 else '/DeviceRGB')})
        mref=writer._add_object(soft);image[NameObject('/SMask')]=mref;ref=writer._add_object(image)
        page[NameObject('/Resources')]=DictionaryObject({NameObject('/XObject'):DictionaryObject({NameObject('/I'):ref})})
        stream=DecodedStreamObject();stream.set_data(b'q 2 0 0 2 0 0 cm /I Do Q')
        page[NameObject('/Contents')]=writer._add_object(stream)
        pdf=self.root/'source.pdf';writer.write(pdf)
        with pymupdf.open(pdf) as doc:
            (self.root/'image.png').write_bytes(doc.extract_image(ref.idnum)['image'])
            (self.root/'mask.png').write_bytes(doc.extract_image(mref.idnum)['image'])
            reference=doc[0].get_pixmap(alpha=True).tobytes('png')
        primitive={'primitive_id':'image-test','xref':ref.idnum,'image_file':'image.png','image_format':'png',
            'mask_xref':mref.idnum,'mask_file':'mask.png'}
        return primitive,{'file':str(pdf),'sha256':sha256(pdf.read_bytes()).hexdigest()},reference

    def assert_pdf_pixels(self,primitive,source,reference):
        data,ext,proof=recover_image(primitive,source,self.root)
        actual=Image.open(BytesIO(data)).convert('RGBA');expected=Image.open(BytesIO(reference)).convert('RGBA')
        self.assertEqual(actual.size,expected.size);self.assertEqual(actual.tobytes(),expected.tobytes())
        self.assertEqual(ext,'png');self.assertEqual(proof['status'],'verified_pdf_resource_rendered_once')
        return data

    def test_plain_rgb_unchanged(self):
        path=self.root/'plain.png';Image.new('RGB',(2,2),(1,2,3)).save(path)
        data,_,proof=recover_image({'image_file':path.name,'image_format':'png'}, {}, self.root)
        self.assertEqual(data,path.read_bytes());self.assertIsNone(proof)

    def test_native_rgba_without_mask_unchanged(self):
        path=self.root/'rgba.png';Image.new('RGBA',(2,2),(12,34,56,78)).save(path)
        data,_,proof=recover_image({'image_file':path.name,'image_format':'png','xref':987}, {'sha256':'unavailable-offline-source'}, self.root)
        self.assertEqual(data,path.read_bytes());self.assertIsNone(proof)

    def test_rgb_external_smask_matches_original_pdf(self):
        self.assert_pdf_pixels(*self.fixture())

    def test_opaque_rgba_container_does_not_suppress_external_mask(self):
        p,s,reference=self.fixture()
        im=Image.open(self.root/p['image_file']).convert('RGBA');im.putalpha(255);im.save(self.root/p['image_file'])
        data=self.assert_pdf_pixels(p,s,reference)
        self.assertLess(Image.open(BytesIO(data)).getchannel('A').getextrema()[0],255)

    def test_already_composed_rgba_not_masked_twice(self):
        p,s,reference=self.fixture();data=self.assert_pdf_pixels(p,s,reference)
        (self.root/p['image_file']).write_bytes(data)
        self.assert_pdf_pixels(p,s,reference)

    def test_native_jpx_alpha_and_external_mask_follow_pdf_semantics(self):
        self.assert_pdf_pixels(*self.fixture(native_alpha=(30,90,150,220)))

    def test_native_alpha_equal_to_mask_not_multiplied_by_guess(self):
        self.assert_pdf_pixels(*self.fixture(native_alpha=(0,64,128,255)))

    def test_different_mask_dimensions_follow_pdf_resampling(self):
        self.assert_pdf_pixels(*self.fixture(mask=(100,),mask_size=(1,1)))

    def test_missing_mask_fails_explicitly(self):
        p,s,_=self.fixture();(self.root/p['mask_file']).unlink()
        with self.assertRaisesRegex(ImageMaskError,'Missing'):recover_image(p,s,self.root)

    def test_omitted_smask_metadata_cannot_hide_pdf_mask(self):
        p,s,_=self.fixture();p.pop('mask_file');p.pop('mask_xref')
        with self.assertRaisesRegex(ImageMaskError,'missing from extraction metadata'):recover_image(p,s,self.root)

    def test_corrupt_mask_fails_source_verification(self):
        p,s,_=self.fixture();Image.new('L',(2,2),255).save(self.root/p['mask_file'])
        with self.assertRaisesRegex(ImageMaskError,'does not match'):recover_image(p,s,self.root)

    def test_invalid_mask_channels_fail_explicitly(self):
        p,s,_=self.fixture(channels=3)
        with self.assertRaisesRegex(ImageMaskError,'colorspace'):recover_image(p,s,self.root)

    def test_original_pdf_required_instead_of_guessing_alpha(self):
        p,s,_=self.fixture();s['sha256']='invalid'
        with self.assertRaisesRegex(ImageMaskError,'matching SHA'):recover_image(p,s,self.root)

    def test_unresolved_named_colorspace_is_not_silently_rendered(self):
        p,s,_=self.fixture();changed=self.root/'named-colorspace.pdf'
        with pymupdf.open(s['file']) as doc:
            doc.xref_set_key(p['xref'],'ColorSpace','/NeedsResourceScope');doc.save(changed)
        s={'file':str(changed),'sha256':sha256(changed.read_bytes()).hexdigest()}
        with self.assertRaisesRegex(ImageMaskError,'original resource scope'):recover_image(p,s,self.root)

    def test_quality_detects_lost_alpha_with_unchanged_rgb(self):
        p,s,_=self.fixture();pdf=Path(s['file']);extract=self.root/'extract'
        ex,_=run_extraction(pdf,1,None,extract)
        primitive=next(p for p in ex['primitives'] if p['element_type']=='image')
        review={'schema_version':1,'figure_id':ex['source']['figure_id'],
            'primitive_fingerprints':{p['primitive_id']:p['fingerprint'] for p in ex['primitives']},
            'components':[{'component_id':'component-image-mask-test','component_type':'Icon','name':'image','status':'confirmed',
                'parent_id':None,'primitive_ids':[primitive['primitive_id']]}]}
        output=self.root/'library';output.mkdir();lib=export_components(ex,review,extract,output)
        entry=lib['components'][0];svg=output/entry['svg'];geometry=output/entry['geometry']
        lookup={p['primitive_id']:p for p in ex['primitives']}
        check=lambda:audit_component(entry,output,ex,lookup,{}, {},svg,geometry)
        self.assertFalse(check()['image_mask_errors'])
        tree=ET.parse(svg);node=next(n for n in tree.getroot().iter() if n.tag.endswith('image'))
        im=Image.open(BytesIO(b64decode(node.get('href').split(',')[1]))).convert('RGBA');im.putalpha(255)
        buf=BytesIO();im.save(buf,format='PNG');node.set('href','data:image/png;base64,'+b64encode(buf.getvalue()).decode())
        tree.write(svg,encoding='utf-8')
        bad=check();self.assertTrue(bad['image_mask_errors']);self.assertEqual(bad['style_fidelity'],'mismatch')
        self.assertIn('Alpha',' '.join(bad['image_mask_errors']))
