"""Uniform final-grid SVG conversion; registration/score parameters are external."""
from math import ceil
from .coordinate_normalizer import compose
from .render_assets import wait_for_assets


def leaf_state(page,root_selector="svg"):
    return page.locator(root_selector).evaluate("""root=>[...root.querySelectorAll('rect,path,text,image')].filter(n=>!n.closest('defs')).map((n,i)=>{
      const b=n.getBoundingClientRect(),m=n.getScreenCTM(),s=getComputedStyle(n);
      return {id:n.id||('ordinal-'+i),kind:n.localName,box:[b.x,b.y,b.x+b.width,b.y+b.height],
        ctm:[m.a,m.b,m.c,m.d,m.e,m.f],
        style:{fontFamily:s.fontFamily,fontWeight:s.fontWeight,fontSize:s.fontSize,
          fill:s.fill,stroke:s.stroke,strokeWidth:s.strokeWidth,strokeLinecap:s.strokeLinecap,
          strokeLinejoin:s.strokeLinejoin,strokeDasharray:s.strokeDasharray,
          opacity:s.opacity,fillOpacity:s.fillOpacity,strokeOpacity:s.strokeOpacity,
          clipPath:s.clipPath,mask:s.mask,filter:s.filter},
        characters:n.localName==='text'?Array.from({length:n.getNumberOfChars()},(_,i)=>{let p=n.getStartPositionOfChar(i).matrixTransform(m);return [p.x,p.y]}):null,
        d:n.getAttribute('d'),text:n.localName==='text'?n.textContent:null};
    })""")


def svg_final_grid(page,matrix,original_ctm,*,selector="svg",pixels_per_pt=4,dpr=3,canvas=(-16,-16,1000,2252)):
    """Keep M exactly. Apply M*original SVG CTM inside an integer CSS viewport.

    This current Figure has a single axis-aligned SVG root. All internal vector
    geometry, embedded fonts, images, opacity and order are cloned intact. It is
    not a general HTML-to-SVG converter.
    """
    ox,oy,w,h=canvas
    if page.locator(selector).count()!=1:
        raise ValueError("最终SVG转换需要唯一的Figure容器")
    assert matrix[0]>0 and matrix[0]==matrix[3] and matrix[1:3]==[0.0,0.0]
    assert abs(original_ctm[1])+abs(original_ctm[2])<1e-10
    combined=compose(matrix,original_ctm)
    css_w,css_h=ceil(w/dpr),ceil(h/dpr)
    vb=[ox/pixels_per_pt,oy/pixels_per_pt,css_w*dpr/pixels_per_pt,css_h*dpr/pixels_per_pt]
    record=page.evaluate("""({selector,t,w,h,vb})=>{
      if(!document.body)throw Error('纯SVG文档尚未验证；当前模式要求HTML中的SVG容器');
      const original=document.querySelector(selector),copy=original.cloneNode(true),ns=original.namespaceURI;
      if(!original.viewBox || !original.viewBox.baseVal.width)throw Error('Requires one SVG with viewBox');
      const v=original.viewBox.baseVal,computed=getComputedStyle(original);
      if(computed.opacity!=='1'||computed.filter!=='none'||computed.clipPath!=='none'||computed.mixBlendMode!=='normal'||computed.boxShadow!=='none'||computed.maskImage!=='none')
        throw Error('此转换尚未验证SVG根透明度、滤镜、复杂裁剪或混合效果；不应输出有效分数');
      if(!['hidden','clip'].includes(computed.overflow))throw Error('未受根视口裁剪的SVG溢出绘制尚未验证；不评分');
      if(original.querySelector('foreignObject'))throw Error('SVG foreignObject中的HTML内容尚未验证；不评分');
      const rootBounds=original.getBoundingClientRect();
      const intersects=b=>b.width>0&&b.height>0&&b.right>rootBounds.left&&b.left<rootBounds.right&&b.bottom>rootBounds.top&&b.top<rootBounds.bottom;
      const outside=[];
      const walk=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
      for(let n=walk.nextNode();n;n=walk.nextNode()) {
        const parent=n.parentElement;
        if(!n.textContent.trim()||original.contains(n)||parent.closest('script,style,noscript,template'))continue;
        const s=getComputedStyle(parent);if(s.display==='none'||s.visibility!=='visible'||Number(s.opacity)===0)continue;
        const range=document.createRange();range.selectNode(n);
        if(intersects(range.getBoundingClientRect()))outside.push({kind:'HTML文字',text:n.textContent.slice(0,80)});
      }
      for(const n of document.querySelectorAll('img,canvas,video,iframe')) {
        if(original.contains(n))continue;const s=getComputedStyle(n);
        if(s.display!=='none'&&s.visibility==='visible'&&Number(s.opacity)>0&&intersects(n.getBoundingClientRect()))outside.push({kind:n.localName});
      }
      const alphaVisible=color=>color!=='transparent'&&!/rgba\\([^)]*,\\s*0\\)$/.test(color);
      for(const n of [document.documentElement,document.body,...document.body.querySelectorAll('*')]) {
        if(original.contains(n)||n.namespaceURI==='http://www.w3.org/2000/svg'||n.closest('script,style,template'))continue;
        const s=getComputedStyle(n);if(s.display==='none'||s.visibility!=='visible'||Number(s.opacity)===0)continue;
        if(n.contains(original)) {
          if(s.opacity!=='1'||s.filter!=='none'||s.boxShadow!=='none'||s.mixBlendMode!=='normal')outside.push({kind:'未验证的HTML祖先透明度、滤镜或混合效果'});
          if(alphaVisible(s.backgroundColor)&&!['rgb(255, 255, 255)','rgba(255, 255, 255, 1)'].includes(s.backgroundColor))outside.push({kind:'非白色HTML祖先背景'});
          const b=n.getBoundingClientRect();
          if((['hidden','clip'].includes(s.overflowX)&&(rootBounds.left<b.left-.01||rootBounds.right>b.right+.01))||
             (['hidden','clip'].includes(s.overflowY)&&(rootBounds.top<b.top-.01||rootBounds.bottom>b.bottom+.01)))outside.push({kind:'未验证的HTML祖先裁剪'});
        } else if(intersects(n.getBoundingClientRect()) &&
          (alphaVisible(s.backgroundColor)||s.backgroundImage!=='none'||s.boxShadow!=='none'||['Top','Right','Bottom','Left'].some(k=>parseFloat(s['border'+k+'Width'])>0)))outside.push({kind:'SVG外部HTML绘制',tag:n.localName});
      }
      if(alphaVisible(computed.backgroundColor)&&!['rgb(255, 255, 255)','rgba(255, 255, 255, 1)'].includes(computed.backgroundColor))outside.push({kind:'未验证的SVG根背景绘制'});
      if(outside.length)throw Error('SVG外部HTML内容与Figure区域重叠，当前模式不支持且不输出有效分数：'+JSON.stringify(outside));
      // Native viewport coordinates are derived from the ACTUAL current CTM,
      // including any old experimental outer transform. They preserve SVG
      // viewport clipping even when preserveAspectRatio leaves letterboxes.
      const now=original.getScreenCTM();
      if(Math.abs(now.b)+Math.abs(now.c)>1e-10||now.a<=0||now.d<=0)throw Error('旋转或镜像根视口的裁剪尚未验证');
      const viewport=[(rootBounds.left-now.e)/now.a,(rootBounds.top-now.f)/now.d,
        (rootBounds.right-now.e)/now.a,(rootBounds.bottom-now.f)/now.d];
      const sourceTexts=[...original.querySelectorAll('text')].filter(n=>!n.closest('defs,symbol,clipPath,mask,pattern,marker'));
      const textLayouts=sourceTexts.map(n=>{
        const s=getComputedStyle(n),m=now.inverse().multiply(n.getScreenCTM());
        return {id:n.id,text:n.textContent,children:n.children.length,
          points:Array.from({length:n.getNumberOfChars()},(_,i)=>{const p=n.getStartPositionOfChar(i);return [p.x,p.y]}),
          matrix:[m.a,m.b,m.c,m.d,m.e,m.f],style:{fontFamily:s.fontFamily,fontWeight:s.fontWeight,fontSize:s.fontSize,
            writingMode:s.writingMode,direction:s.direction,fontFeatureSettings:s.fontFeatureSettings},
          complex:!!n.getAttribute('textLength')||!!n.getAttribute('rotate')};
      });
      const info={viewBox:[v.x,v.y,v.width,v.height],overflow:computed.overflow,nativeViewportClip:viewport,
        nativeSelector:selector,sourceRootId:original.id};
      window.__paperFigureOriginal={node:original,parent:original.parentNode,next:original.nextSibling,
        documentStyle:document.documentElement.getAttribute('style')};
      original.remove();document.documentElement.style.transform='none';
      const outer=document.createElementNS(ns,'svg');outer.id='paperfigure-final-grid';
      outer.setAttribute('width',String(w));outer.setAttribute('height',String(h));
      outer.setAttribute('viewBox',vb.join(' '));
      outer.style.cssText='position:fixed;left:0;top:0;width:'+w+'px;height:'+h+'px;max-width:none;max-height:none;overflow:hidden;background:white;z-index:2147483647';
      const group=document.createElementNS(ns,'g');group.setAttribute('transform','matrix('+t.join(',')+')');
      const defs=document.createElementNS(ns,'defs'),clip=document.createElementNS(ns,'clipPath'),clipRect=document.createElementNS(ns,'rect');
      let clipId='paperfigure-original-viewport';
      while(document.getElementById(clipId)||copy.querySelector('#'+clipId))clipId+='x';
      clip.id=clipId;clip.setAttribute('clipPathUnits','userSpaceOnUse');
      for(const [k,value] of Object.entries({x:viewport[0],y:viewport[1],width:viewport[2]-viewport[0],height:viewport[3]-viewport[1]}))clipRect.setAttribute(k,String(value));
      clip.append(clipRect);defs.append(clip);outer.append(defs);group.setAttribute('clip-path','url(#'+clipId+')');
      copy.setAttribute('x',String(v.x));copy.setAttribute('y',String(v.y));
      copy.setAttribute('width',String(v.width));copy.setAttribute('height',String(v.height));
      copy.style.cssText='width:'+v.width+'px;height:'+v.height+'px;max-width:none;max-height:none;overflow:visible;transform:none;position:static';
      group.append(copy);outer.append(group);document.body.append(outer);
      window.__paperFigureTextLayouts={layouts:textLayouts,copy,t};
      return info;
    }""",{"selector":selector,"t":combined,"w":css_w,"h":css_h,"vb":vb})
    assets=wait_for_assets(page,30000,4000000)
    if assets["status"]!="ready":raise RuntimeError("资源未就绪，不评分")
    layout_check=page.evaluate("""()=>{
      const saved=window.__paperFigureTextLayouts,copy=saved.copy;
      const nodes=[...copy.querySelectorAll('text')].filter(n=>!n.closest('defs,symbol,clipPath,mask,pattern,marker'));
      if(nodes.length!==saved.layouts.length)throw Error('文字对象数在转换中发生变化');
      const root=copy.getScreenCTM(),t=new DOMMatrix(saved.t);let maxAfter=0;const changed=[];
      const distance=(a,b)=>Math.max(Math.abs(a.x-b.x),Math.abs(a.y-b.y));
      const measure=(n,old,m)=>{
        let error=0;
        if(n.getNumberOfChars()!==old.points.length)throw Error('文字字符数在转换中变化');
        for(let i=0;i<old.points.length;i++) {
          const p=new DOMPoint(...old.points[i]).matrixTransform(new DOMMatrix(old.matrix)).matrixTransform(t);
          const point=n.getStartPositionOfChar(i);
          const q=new DOMPoint(point.x,point.y).matrixTransform(m).matrixTransform(t);
          error=Math.max(error,distance(p,q));
        }
        return error;
      };
      nodes.forEach((n,index)=>{
        const old=saved.layouts[index],s=getComputedStyle(n),relative=root.inverse().multiply(n.getScreenCTM());
        const m=[relative.a,relative.b,relative.c,relative.d,relative.e,relative.f];
        if(m.some((v,i)=>Math.abs(v-old.matrix[i])>1e-7))throw Error('文字局部矩阵受HTML外部样式影响，当前转换不支持');
        for(const k of ['fontFamily','fontWeight','fontSize','writingMode','direction','fontFeatureSettings'])if(s[k]!==old.style[k])throw Error('转换改变了文字样式：'+k);
        const before=measure(n,old,relative);
        if(before>1e-4) {
          if(old.children||old.complex||s.writingMode!=='horizontal-tb'||s.direction!=='ltr'||s.fontFeatureSettings!=='normal'||/[^\\x20-\\x7e]/.test(old.text)||/(ff|fi|fl)/i.test(old.text))throw Error('复杂文字发生重排，当前实现尚不能保证保持布局，不评分');
          n.setAttribute('x',old.points.map(p=>p[0]).join(' '));n.setAttribute('y',old.points.map(p=>p[1]).join(' '));
          n.removeAttribute('dx');n.removeAttribute('dy');n.style.textAnchor='start';n.style.fontKerning='none';
          const after=measure(n,old,relative);
          if(after>1e-4)throw Error('物化原始文字布局后仍不符合既定矩阵，不评分');
          changed.push({id:old.id,text:old.text,before_error_pt:before,after_error_pt:after,
            reason:'保留输入浏览器测得的原字符位置；未使用PDF目标或像素分数调字'});
          maxAfter=Math.max(maxAfter,after);
        } else maxAfter=Math.max(maxAfter,before);
      });
      return {checked_text_nodes:nodes.length,materialized_text_nodes:changed.length,max_character_error_pt:maxAfter,details:changed};
    }""")
    page.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
    return {"SVG局部到PDF矩阵":combined,"HTML文档到PDF矩阵":matrix,
        "原始SVG到文档矩阵":original_ctm,"固定CSS视口":[css_w,css_h],
        "最终SVG评估视口":vb,"评分画布像素原点":[ox,oy],"评分画布像素尺寸":[w,h],
        "原始视口与裁剪":record,"资源":assets,"原始文字排布保持":layout_check}


def restore_original(page):
    page.evaluate("""()=>{
      const s=window.__paperFigureOriginal;document.getElementById('paperfigure-final-grid').remove();
      s.parent.insertBefore(s.node,s.next);
      if(s.documentStyle===null)document.documentElement.removeAttribute('style');
      else document.documentElement.setAttribute('style',s.documentStyle);
    }""")
    return wait_for_assets(page,30000,4000000)



