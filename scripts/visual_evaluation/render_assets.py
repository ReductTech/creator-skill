"""Wait for real browser assets and record decoded image-content evidence."""

from base64 import b64decode
from hashlib import sha256


def rgba_fingerprint(width,height,rgba):
    return sha256(f"{width}x{height}:RGBA:".encode()+rgba).hexdigest()


def wait_for_assets(page,timeout_ms,max_image_pixels):
    result=page.evaluate(r"""async ({timeout,maxPixels})=>{
      const attempts=[];
      const label=source=>source.startsWith('data:')?source.slice(0,source.indexOf(','))+' ('+source.length+' chars)':source;
      const job=(async()=>{
        await document.fonts.ready;
        for (const face of document.fonts) if(face.status==='error') attempts.push({
          kind:'font',status:'error',family:face.family,reason:'FontFace reported error'});
        for(const node of document.querySelectorAll('img,image')){
          const source=node.localName==='img'?(node.currentSrc||node.src):node.getAttribute('href')||node.getAttribute('xlink:href')||'';
          const entry={kind:node.localName,reference:source,resource:label(source),status:'loaded'};
          try{
            const image=node.localName==='img'?node:new Image();
            if(node.localName!=='img') image.src=new URL(source,node.baseURI).href;
            await image.decode();
            if(!image.naturalWidth || !image.naturalHeight) throw Error('Decoded image has zero size');
            entry.width=image.naturalWidth;entry.height=image.naturalHeight;
            if(entry.width*entry.height>maxPixels) entry.fingerprint_status='too_large';
            else {
              try {
                const canvas=new OffscreenCanvas(entry.width,entry.height);
                const ctx=canvas.getContext('2d',{willReadFrequently:true});
                ctx.drawImage(image,0,0);
                const rgba=ctx.getImageData(0,0,entry.width,entry.height).data;
                let binary='';
                for(let i=0;i<rgba.length;i+=32768) binary+=String.fromCharCode(...rgba.subarray(i,i+32768));
                entry.rgba_base64=btoa(binary);entry.fingerprint_status='decoded';
              } catch(error) {entry.fingerprint_status='unavailable';entry.fingerprint_reason=String(error);}
            }
          }catch(error){entry.status='error';entry.reason=String(error);}
          attempts.push(entry);
        }
        await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
        return {status:attempts.some(x=>x.status==='error')?'error':'ready',assets:attempts};
      })();
      let timer;
      const timed=new Promise(resolve=>{timer=setTimeout(()=>resolve({status:'timeout',assets:attempts}),timeout)});
      const value=await Promise.race([job,timed]);
      clearTimeout(timer);
      return value;
    }""",{"timeout":timeout_ms,"maxPixels":max_image_pixels})
    for asset in result["assets"]:
        data=asset.pop("rgba_base64",None)
        if data is not None:
            asset["rgba_sha256"]=rgba_fingerprint(asset["width"],asset["height"],b64decode(data))
        reference=asset.get("reference","")
        if reference.startswith("data:") and "," in reference:
            header,body=reference.split(",",1)
            if ";base64" in header:
                try:
                    asset["embedded_bytes_sha256"]=sha256(b64decode(body)).hexdigest()
                except ValueError:
                    asset["embedded_bytes_sha256"]=None
            asset["reference_sha256"]=sha256(reference.encode()).hexdigest()
            asset.pop("reference",None)
    return result
