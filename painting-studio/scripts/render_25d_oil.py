from PIL import Image, ImageFilter
import numpy as np
from scipy.ndimage import gaussian_filter
from pathlib import Path
import hashlib, json

src=Path('examples/reference.webp')
out=Path('painting.png')
img=Image.open(src).convert('RGB')
a=np.asarray(img).astype(np.float32)/255.0
rng=np.random.default_rng(340507)
# luminance and multiscale paint relief
lum=0.2126*a[...,0]+0.7152*a[...,1]+0.0722*a[...,2]
small=gaussian_filter(lum, 1.2)
large=gaussian_filter(lum, 5.0)
high=small-large
# Directional brush relief: combine luminance relief and existing microtexture
# texture scale is low enough to keep original composition and silhouettes unchanged
micro=lum-gaussian_filter(lum, 2.4)
# anisotropic-ish directional response from x/y derivatives
sx=gaussian_filter(lum, 1.0, order=(0,1))
sy=gaussian_filter(lum, 1.0, order=(1,0))
grad=np.hypot(sx,sy)
noise=rng.normal(0,1,lum.shape).astype(np.float32)
noise=gaussian_filter(noise, 1.0)
noise/=noise.std()+1e-6
height=0.48*high + 0.25*micro + 0.14*grad + 0.045*noise
height=(height-height.mean())/(height.std()+1e-6)
height=np.clip(height,-2.5,2.5)*0.055
# normals from height map
hy,hx=np.gradient(height)
nx=-hx*12.0; ny=-hy*12.0; nz=np.ones_like(height)
norm=np.sqrt(nx*nx+ny*ny+nz*nz)
nx/=norm; ny/=norm; nz/=norm
# broad grazing light, intentionally subtle
L=np.array([-0.35,-0.55,0.76],dtype=np.float32); L/=np.linalg.norm(L)
diff=np.clip(nx*L[0]+ny*L[1]+nz*L[2],0,1)
# rough pigment grain: multiscale, chroma-neutral and extremely restrained
g1=gaussian_filter(rng.normal(0,1,lum.shape).astype(np.float32),0.45)
g2=gaussian_filter(rng.normal(0,1,lum.shape).astype(np.float32),2.0)
grain=(0.65*g1/(g1.std()+1e-6)+0.35*g2/(g2.std()+1e-6))
# slight directional paint modulation, not a redraw
relief=(diff-0.62)*0.28
paintgrain=grain*0.026
# Preserve source albedo; only add material relief and grain
res=a*(1.0+relief[...,None]) + paintgrain[...,None]
# tiny warm/cool pigment variation coupled to original color (avoid neon)
res[...,0]+=paintgrain*0.10
res[...,2]-=paintgrain*0.08
res=np.clip(res,0,1)
# blend conservative amount with source to guarantee fidelity
res=0.74*a+0.26*res
out_img=Image.fromarray(np.round(res*255).astype(np.uint8),'RGB')
out_img.save(out,quality=95)
# diagnostic maps
Image.fromarray(np.uint8(np.clip((height/0.11+0.5)*255,0,255))).save('height.png')
# visual delta and receipt
src_bytes=src.read_bytes(); out_bytes=out.read_bytes()
orig=np.asarray(img).astype(np.int16); new=np.asarray(out_img).astype(np.int16)
changed=float(np.mean(np.any(np.abs(new-orig)>2,axis=2)))
receipt={
 'version':'Create Studio 3.5 2.5D oil material pass',
 'source':str(src), 'output':str(out), 'size':list(img.size),
 'source_sha256':hashlib.sha256(src_bytes).hexdigest(),
 'output_sha256':hashlib.sha256(out_bytes).hexdigest(),
 'changed_fraction_over_2_levels':changed,
 'real_brush':False,
 'method':'locked albedo + height-derived normals + subtle grazing light + pigment grain',
 'token_model_calls':0,
 'note':'deterministic local render; composition and objects are not regenerated'
}
Path('render-receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2))
print(json.dumps(receipt,ensure_ascii=False,indent=2))
