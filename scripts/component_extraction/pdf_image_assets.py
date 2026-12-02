"""Recover image opacity from the original PDF resource, never from alpha guesses.

MuPDF pixmaps use premultiplied samples. A decoded file having an alpha channel
does not establish whether /SMask was applied (including /Matte and JPX alpha).
For masked images we render the actual Image XObject once in an isolated PDF.
This preserves PDF Decode, interpolation, differing mask dimensions and native
alpha semantics. PNG encoding unpremultiplies the renderer's samples for SVG.
"""
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import pymupdf
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (DictionaryObject, NameObject, DecodedStreamObject,
                          IndirectObject)


class ImageMaskError(ValueError):
    pass


def asset(root, name):
    path = (Path(root) / name).resolve()
    if not path.is_relative_to(Path(root).resolve()) or not path.is_file():
        raise ImageMaskError('Missing or unsafe image/mask resource: ' + str(name))
    return path


def locate_pdf(source, root, supplied=None):
    for candidate in (supplied, source.get('file'), Path(root) / 'source.pdf'):
        if candidate and Path(candidate).is_file():
            path = Path(candidate)
            if sha256(path.read_bytes()).hexdigest() == source.get('sha256'):
                return path
    raise ImageMaskError('Original PDF with matching SHA-256 required for SMask recovery')


def recover_image(primitive, source, root, source_pdf=None):
    base_path = asset(root, primitive['image_file'])
    original = base_path.read_bytes()
    masked = bool(primitive.get('mask_xref') or primitive.get('mask_file'))
    if not masked:
        xref = primitive.get('xref') or primitive.get('source', {}).get('xref')
        if xref and source.get('sha256'):
            # Detect an omitted extraction link too, rather than trusting the
            # absence of mask metadata to mean the PDF has no soft mask.
            try:
                pdf = locate_pdf(source, root, source_pdf)
            except ImageMaskError:
                pdf = None  # Preserve legacy offline export for mask-free assets.
            if pdf:
                with pymupdf.open(pdf) as document:
                    kind,value = document.xref_get_key(xref,'SMask')
                    if kind=='xref':
                        raise ImageMaskError('Original PDF SMask missing from extraction metadata: '+value)
        return original, primitive['image_format'], None
    if not primitive.get('mask_xref') or not primitive.get('mask_file'):
        raise ImageMaskError('Incomplete SMask source reference for ' + primitive['primitive_id'])
    mask_path = asset(root, primitive['mask_file'])
    pdf = locate_pdf(source, root, source_pdf)
    reader = PdfReader(pdf)
    xref = primitive.get('xref') or primitive.get('source', {}).get('xref')
    if not isinstance(xref, int) or xref not in reader.xref.get(0, {}):
        raise ImageMaskError('Image object reference unavailable or unsupported generation')
    ref = IndirectObject(xref, 0, reader)
    image = ref.get_object()
    color_space = image.get('/ColorSpace')
    if isinstance(color_space, str) and color_space not in ('/DeviceGray','/DeviceRGB','/DeviceCMYK'):
        raise ImageMaskError('Unresolved named image colorspace requires its original resource scope: '+color_space)
    mask_ref = image.raw_get('/SMask') if '/SMask' in image else None
    if (str(image.get('/Subtype')) != '/Image' or not isinstance(mask_ref, IndirectObject)
            or mask_ref.idnum != primitive['mask_xref']):
        raise ImageMaskError('SMask reference differs from original PDF image resource')
    mask = mask_ref.get_object()
    if str(mask.get('/ColorSpace')) != '/DeviceGray' or mask.get('/ImageMask', False):
        raise ImageMaskError('Unsupported SMask colorspace/channels; grayscale image required')
    width, height = int(image['/Width']), int(image['/Height'])
    mask_size = [int(mask['/Width']), int(mask['/Height'])]
    if min(width, height, *mask_size) <= 0:
        raise ImageMaskError('Invalid image/mask dimensions')
    # Check archived mask against the PDF, not against the exporter's own proof.
    with pymupdf.open(pdf) as document:
        saved_mask = Image.open(mask_path)
        pdf_mask = Image.open(BytesIO(document.extract_image(mask_ref.idnum)['image']))
        if saved_mask.mode != pdf_mask.mode or saved_mask.size != pdf_mask.size or saved_mask.tobytes() != pdf_mask.tobytes():
            raise ImageMaskError('Archived mask does not match original PDF SMask')
        source_image = document.extract_image(xref)['image']
    writer = PdfWriter()
    page = writer.add_blank_page(width=width, height=height)
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/XObject'):
        DictionaryObject({NameObject('/PFImage'): ref.clone(writer)})})
    stream = DecodedStreamObject()
    stream.set_data(f'q {width} 0 0 {height} 0 0 cm /PFImage Do Q'.encode('ascii'))
    page[NameObject('/Contents')] = writer._add_object(stream)
    buffer = BytesIO()
    writer.write(buffer)
    with pymupdf.open(stream=buffer.getvalue(), filetype='pdf') as isolated:
        pixmap = isolated[0].get_pixmap(alpha=True, annots=False)
        data = pixmap.tobytes('png')
    expected = Image.open(BytesIO(data)).convert('RGBA')
    saved = Image.open(BytesIO(original)).convert('RGBA')
    decoded = Image.open(BytesIO(source_image)).convert('RGBA')
    if saved.size != expected.size or not (
            saved.tobytes() == decoded.tobytes() or saved.tobytes() == expected.tobytes()):
        raise ImageMaskError('Archived image differs from both PDF base and PDF composed RGBA')
    alpha = expected.getchannel('A')
    proof = {'status': 'verified_pdf_resource_rendered_once',
        'pdf_sha256': source['sha256'], 'image_reference': [xref, 0],
        'mask_reference': [mask_ref.idnum, mask_ref.generation],
        'image_size': [width, height], 'mask_size': mask_size,
        'mask_decode': list(mask.get('/Decode', [0, 1])),
        'mask_matte': list(mask.get('/Matte', [])),
        'smask_in_data': image.get('/SMaskInData', 0),
        'saved_alpha_extrema': list(saved.getchannel('A').getextrema()),
        'output_alpha_extrema': list(alpha.getextrema()),
        'output_rgba_sha256': sha256(expected.tobytes()).hexdigest(),
        'mask_asset_sha256': sha256(mask_path.read_bytes()).hexdigest(),
        'method': 'Original Image XObject including SMask/Decode/Matte rendered once; no guessed alpha multiplication'}
    return data, 'png', proof
