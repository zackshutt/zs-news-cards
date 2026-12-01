import base64,glob,sys,random
from playwright.sync_api import sync_playwright
D='/home/claude/newscards/2026-11-30/01-nextfest/'
def u(p,m='image/jpeg'): return f"data:{m};base64,"+base64.b64encode(open(p,'rb').read()).decode()
caps=[u(p) for p in sorted(glob.glob(D+'wall/v_*.jpg'))]
def build(w,h,mode,quote,sub,out):
    random.seed(3)
    if mode=='wall':
        tiles=''.join(f'<img src="{caps[i%len(caps)]}">' for i in range(48))
        bg=f'''<div class="wall">{tiles}</div><div class="tint"></div>'''
    else:  # flood
        tiles=''
        for i in range(110):
            x=random.uniform(-120,w*0.95); y=random.uniform(-200,h*0.95); r=random.uniform(-35,35); s=random.uniform(120,200)
            tiles+=f'<img src="{caps[i%len(caps)]}" style="left:{x:.0f}px;top:{y:.0f}px;width:{s:.0f}px;transform:rotate({r:.0f}deg)">'
        bg=f'''<div class="field"></div><div class="flood">{tiles}</div><div class="tint2"></div>'''
    gh=h*0.84; 
    html=f'''<html><head><style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{width:{w}px;height:{h}px;overflow:hidden;position:relative;background:#0b1220;font-family:'Inter Display','Inter',sans-serif}}
.wall{{position:absolute;left:-180px;top:-120px;width:{w+420}px;display:grid;grid-template-columns:repeat(8,1fr);gap:14px;transform:perspective(900px) rotateY(-16deg) rotateX(6deg);transform-origin:70% 50%}}
.wall img{{width:100%;border-radius:10px;box-shadow:0 8px 18px rgba(0,0,0,.6)}}
.tint{{position:absolute;inset:0;background:radial-gradient(ellipse at 62% 42%,rgba(20,60,110,.05) 0%,rgba(8,18,36,.45) 60%,rgba(5,10,20,.8) 100%)}}
.field{{position:absolute;inset:0;background:radial-gradient(circle at 65% 40%,#5fb2ee 0%,#2a7fc4 30%,#17508a 60%,#0c2747 100%)}}
.flood img{{position:absolute;border-radius:10px;box-shadow:0 14px 26px rgba(0,0,0,.55)}}
.tint2{{position:absolute;inset:0;background:linear-gradient(100deg,rgba(8,20,40,.15) 0%,rgba(8,20,40,.35) 55%,rgba(8,20,40,.1) 100%)}}
.gabe{{position:absolute;height:{gh:.0f}px;right:{-w*0.10:.0f}px;bottom:{-h*0.02:.0f}px;filter:drop-shadow(0 0 28px rgba(102,192,244,.55)) drop-shadow(0 18px 30px rgba(0,0,0,.7))}}
.bub{{position:absolute;left:{w*0.04:.0f}px;top:{h*0.08:.0f}px;width:{w*0.47:.0f}px;background:#fff;border-radius:34px;padding:30px 34px 26px;box-shadow:0 20px 50px rgba(0,0,0,.6);transform:rotate(-2deg)}}
.bub:after{{content:"";position:absolute;right:-46px;top:58%;border-width:26px 0 26px 64px;border-style:solid;border-color:transparent transparent transparent #fff;transform:rotate(18deg)}}
.bub q{{display:block;font-weight:900;font-size:{int(w*0.058)}px;line-height:1.02;color:#0b0b0b;letter-spacing:-1px;text-transform:uppercase;quotes:"\\201C" "\\201D"}}
.bub q span{{background:#FFD60A;padding:0 6px;border-radius:6px}}
.src{{display:flex;align-items:center;gap:10px;margin-top:16px;font-weight:800;font-size:{int(w*0.022)}px;color:#1b2838;letter-spacing:1px}}
.src img{{width:{int(w*0.034)}px;height:{int(w*0.034)}px}}
</style></head><body>{bg}
<img class="gabe" src="{u(D+'gabe-cut.png','image/png')}">
<div class="bub"><q>{quote}</q><div class="src"><img src="{u(D+'steam.svg','image/svg+xml')}">{sub}</div></div>
</body></html>'''
    with sync_playwright() as p:
        b=p.chromium.launch(); pg=b.new_page(viewport={"width":w,"height":h}); pg.set_content(html); pg.wait_for_timeout(400); pg.screenshot(path=out); b.close()
if __name__=='__main__':
    q1="We're <span>canceling</span> this edition"; s1="VALVE, NOV 30"
    q2="<span>Significant delays</span> in our review process"; s2="VALVE, NOV 30"
    build(1080,851,'wall',q1,s1,D+'bg-wall-fb.png'); build(1080,968,'wall',q1,s1,D+'bg-wall-tall.png')
    build(1080,851,'flood',q2,s2,D+'bg-flood-fb.png'); build(1080,968,'flood',q2,s2,D+'bg-flood-tall.png')
    print('ok')
