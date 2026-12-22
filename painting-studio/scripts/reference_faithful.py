"""Reference-faithful oil pass (painting-studio 3.4 skill copy).

Copied from Create Studio 3.4 studio/reference_faithful.py (algorithm unchanged).

The supplied image is an authorized underpainting. This route preserves its observed
composition and details, then adds restrained, direction-aware digital oil marks.
It does not claim physical paint or native brush execution.
"""
from __future__ import annotations
from pathlib import Path
import hashlib, json, math
import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import gaussian_filter, distance_transform_edt, sobel

def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def _clip_color(v):
    return np.clip(v,0,255).astype(np.float32)

def remove_social_overlay(src: np.ndarray):
    """Keep the supplied reference unchanged unless a separate cleanup pass is requested."""
    # Automatic watermark inpainting is intentionally disabled in the faithful
    # route. A wrong patch is more damaging than preserving the source pixels.
    return src.copy(), np.zeros(src.shape[:2], dtype=bool)

class ReferenceFaithfulPainter:
    def __init__(self, source_path, seed=340507, clean_overlay=False, fidelity=0.86):
        self.source_path=Path(source_path)
        self.source_rgb=np.asarray(Image.open(self.source_path).convert('RGB'),dtype=np.uint8)
        self.source_hash=digest(self.source_path)
        self.h,self.w=self.source_rgb.shape[:2]
        self.clean_base,self.overlay_mask=remove_social_overlay(self.source_rgb) if clean_overlay else (self.source_rgb.copy(),np.zeros((self.h,self.w),bool))
        self.canvas=self.clean_base.astype(np.float32)
        self.height=np.zeros((self.h,self.w),dtype=np.float32)
        self.rng=np.random.default_rng(seed)
        self.seed=seed
        self.fidelity=float(np.clip(fidelity,.0,1.0))
        rgb=self.clean_base.astype(np.float32)
        r,g,b=[rgb[:,:,i] for i in range(3)]
        sat=rgb.max(2)-rgb.min(2)
        green=g-(r+b)*.5
        pink=r-(g+b)*.5
        self.green=np.clip((green+2)/46,0,1)*np.clip((sat-8)/75,0,1)
        self.flower=np.clip((pink+2)/48,0,1)*np.clip((sat-10)/78,0,1)
        self.flower*=np.clip((np.arange(self.h)[:,None]/self.h-.57)/.30,0,1)
        self.water=np.clip(1-.72*self.green-.62*self.flower,0,1)
        grey=gaussian_filter(rgb.mean(2),2.5)
        gx=sobel(grey,axis=1);gy=sobel(grey,axis=0)
        self.edge=np.clip(np.hypot(gx,gy)/55,0,1)
        self.tangent=np.arctan2(gy,gx)+math.pi/2
        self.counts={'water':0,'plant':0,'flower':0,'edge':0}
        self._last_source_color=rgb

    def _sample(self,x,y):
        x=int(np.clip(round(x),0,self.w-1));y=int(np.clip(round(y),0,self.h-1))
        return self._last_source_color[y,x].copy()

    def _stroke(self,x,y,length,width,angle,kind='water',alpha=.12,curvature=0.,shift=(0,0,0),broken=.0):
        if length<=0 or width<=0:return
        n=max(3,int(length/3.3))
        t=np.linspace(0,1,n)
        u=(t-.5)*length
        v=curvature*np.sin(np.pi*t)*width
        co,si=math.cos(angle),math.sin(angle)
        px=x+co*u-si*v;py=y+si*u+co*v
        x0=max(0,int(px.min()-width*2-2));x1=min(self.w,int(px.max()+width*2+3))
        y0=max(0,int(py.min()-width*2-2));y1=min(self.h,int(py.max()+width*2+3))
        if x1<=x0 or y1<=y0:return
        mask=Image.new('L',(x1-x0,y1-y0),0);d=ImageDraw.Draw(mask)
        points=[(float(a-x0),float(b-y0)) for a,b in zip(px,py)]
        if broken>0 and n>=6:
            for i in range(n-1):
                if self.rng.random()<broken:continue
                d.line(points[i:i+2],fill=255,width=max(1,int(width)))
        else:
            d.line(points,fill=255,width=max(1,int(width)),joint='curve')
        m=np.asarray(mask,dtype=np.float32)/255.
        m=gaussian_filter(m,.55)
        if broken>0:
            xx=np.linspace(0,1,m.shape[1])[None,:]
            m*=np.clip(.72+.28*np.sin(xx*math.pi*2.0+self.rng.uniform(0,math.tau)),.25,1)
        a=np.clip(m*alpha*(.70+.30*self.rng.random()),0,.42)
        base=self._sample(x,y)
        c=_clip_color(base+np.asarray(shift,dtype=np.float32))
        target=self.canvas[y0:y1,x0:x1]
        target[:]=target*(1-a[...,None])+c*a[...,None]
        self.height[y0:y1,x0:x1]=self.height[y0:y1,x0:x1]*(1-.25*a)+(.20+.75*a)*a
        self.counts[kind]=self.counts.get(kind,0)+1

    def _point(self,mask,tries=80):
        for _ in range(tries):
            y=int(self.rng.integers(0,self.h));x=int(self.rng.integers(0,self.w))
            if mask[y,x]>.30:return x,y
        y=int(self.rng.integers(0,self.h));x=int(self.rng.integers(0,self.w));return x,y

    def paint(self,water_marks=3600,plant_marks=2200,flower_marks=260):
        for i in range(water_marks):
            x,y=self._point(self.water)
            a=float(self.tangent[y,x])
            if y<self.h*.18:a=self.rng.normal(0,.22)
            elif y>self.h*.68:a=self.rng.normal(.02,.38)
            else:a=.72*a+.28*self.rng.normal(-.04,.34)
            shift=self.rng.choice([
                (-11,-8,-2),(-7,4,10),(7,10,12),(11,3,-5),(-5,12,15),
                (8,-5,9),(-13,-3,6),(3,7,-12)
            ]).astype(float)*self.rng.uniform(.25,.85)
            self._stroke(x,y,self.rng.uniform(7,36),self.rng.uniform(.8,4.4),a,'water',
                         self.rng.uniform(.035,.135)*self.fidelity,
                         self.rng.uniform(-.42,.42),shift,self.rng.uniform(.08,.35))
        for i in range(plant_marks):
            x,y=self._point(self.green)
            a=float(self.tangent[y,x]+self.rng.normal(0,.32))
            shift=self.rng.choice([
                (-18,-6,-13),(-8,12,-8),(5,18,-8),(17,20,4),(-10,-1,9),
                (21,7,-7),(10,-5,10)
            ]).astype(float)*self.rng.uniform(.25,.85)
            self._stroke(x,y,self.rng.uniform(4,21),self.rng.uniform(.8,4.0),a,'plant',
                         self.rng.uniform(.06,.20)*self.fidelity,
                         self.rng.uniform(-.65,.65),shift,self.rng.uniform(.03,.22))
        for i in range(flower_marks):
            x,y=self._point(self.flower)
            a=float(self.tangent[y,x]+self.rng.normal(0,.55))
            shift=self.rng.choice([
                (22,-4,2),(28,4,5),(12,-12,9),(32,12,11),(-10,-18,4)
            ]).astype(float)*self.rng.uniform(.20,.75)
            self._stroke(x,y,self.rng.uniform(3,12),self.rng.uniform(.8,2.8),a,'flower',
                         self.rng.uniform(.09,.24)*self.fidelity,
                         self.rng.uniform(-.45,.45),shift,self.rng.uniform(.02,.16))
        for i in range(max(300,int((water_marks+plant_marks)*.12))):
            x,y=self._point(self.edge)
            a=float(self.tangent[y,x]+self.rng.normal(0,.24))
            shift=self.rng.choice([(18,20,18),(21,13,-3),(-16,-8,-2),(-5,15,17)]).astype(float)*self.rng.uniform(.20,.65)
            self._stroke(x,y,self.rng.uniform(3,14),self.rng.uniform(.6,2.0),a,'edge',
                         self.rng.uniform(.025,.10)*self.fidelity,
                         self.rng.uniform(-.35,.35),shift,self.rng.uniform(.10,.4))
        return self

    def save(self,out,preview=True):
        out=Path(out);out.mkdir(parents=True,exist_ok=True)
        final=np.clip(np.rint(self.canvas),0,255).astype(np.uint8)
        source=self.clean_base.astype(np.float32)
        diff=np.abs(final.astype(np.float32)-source)
        changed=np.any(diff>1.0,axis=2)
        Image.fromarray(self.source_rgb).save(out/'source-reference.png')
        Image.fromarray(self.clean_base).save(out/'reference-underpainting.png')
        Image.fromarray(final).save(out/'painting.png')
        height=np.clip(np.rint(gaussian_filter(self.height,0.4)*2048),0,65535).astype(np.uint16)
        Image.fromarray(height).save(out/'height.png')
        Image.fromarray(np.clip(np.rint(np.maximum(diff.mean(2)*8,0)),0,255).astype(np.uint8)).save(out/'paint-delta.png')
        Image.fromarray((self.overlay_mask*255).astype(np.uint8)).save(out/'removed-overlay-mask.png')
        if preview:
            im=Image.fromarray(final);im.thumbnail((800,1000),Image.Resampling.LANCZOS);im.save(out/'preview.png')
        rec={
            'source_sha256':self.source_hash,
            'source_dimensions':[self.w,self.h],
            'output_sha256':digest(out/'painting.png'),
            'height_sha256':digest(out/'height.png'),
            'seed':self.seed,
            'fidelity':self.fidelity,
            'clean_social_overlay':bool(self.overlay_mask.any()),
            'removed_overlay_pixels':int(self.overlay_mask.sum()),
            'changed_pixels':int(changed.sum()),
            'changed_fraction':round(float(changed.mean()),6),
            'mean_abs_rgb_change':round(float(diff.mean()),4),
            'p95_abs_rgb_change':round(float(np.percentile(diff,95)),4),
            'stroke_counts':self.counts,
            'real_brush':False,
            'reference_pixels_used_as_underpainting':True,
            'limitations':'digital directional stroke overlay, not physical oil paint or native brush'
        }
        (out/'render-receipt.json').write_text(json.dumps(rec,ensure_ascii=False,indent=2))
        return rec
