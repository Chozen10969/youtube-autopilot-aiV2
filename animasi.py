"""Two-format animated 2D renderer for Indonesian kids music."""
import math, re, subprocess, tempfile
from pathlib import Path
import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont

FPS=18
MAX_SECONDS=180
THEMES=[("#8ED8F8","#79C96F","#FFD166"),("#F9C9DE","#8EDBC2","#A78BFA"),("#B9B7F5","#8CCB8B","#FFE08A")]
COLORS=["#FF8A65","#FFD54F","#64B5F6","#BA68C8","#81C784"]

def font(size):
    p="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    return ImageFont.truetype(p,size) if Path(p).exists() else ImageFont.load_default()

def audio_seconds(path):
    r=subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),"-i",str(path)],capture_output=True,text=True)
    m=re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)",r.stderr)
    if not m: raise RuntimeError("Durasi audio tidak dapat dibaca FFmpeg.")
    h,mi,s=m.groups()
    return min(int(h)*3600+int(mi)*60+float(s),MAX_SECONDS)

def character(d,cx,cy,scale,color,t,phase,kind,bpm):
    beat=max(60,min(int(bpm or 110),160))/60
    r=58*scale
    cy-=abs(math.sin(t*beat*math.pi*2+phase))*17*scale
    outline="#493B55"
    if kind==0:
        for dx in (-.62,.62):
            d.ellipse((cx+dx*r-r*.28,cy-r*1.13,cx+dx*r+r*.28,cy-r*.60),fill=outline)
    elif kind==1:
        for dx in (-.48,.48):
            d.ellipse((cx+dx*r-r*.2,cy-r*1.75,cx+dx*r+r*.2,cy-r*.45),fill=color,outline=outline,width=max(2,int(3*scale)))
    else:
        for dx in (-.68,.68):
            d.ellipse((cx+dx*r-r*.25,cy-r*1.22,cx+dx*r+r*.25,cy-r*.72),fill=color,outline=outline,width=max(2,int(3*scale)))
    arm=math.sin(t*beat*math.pi+phase)*24*scale
    d.line((cx-r*.72,cy+8*scale,cx-r*1.22,cy-18*scale+arm),fill=color,width=max(5,int(15*scale)))
    d.line((cx+r*.72,cy+8*scale,cx+r*1.22,cy-18*scale-arm),fill=color,width=max(5,int(15*scale)))
    d.ellipse((cx-r,cy-r,cx+r,cy+r),fill=color,outline=outline,width=max(2,int(4*scale)))
    for dx in (-.34,.34):
        d.ellipse((cx+dx*r-r*.12,cy-r*.22,cx+dx*r+r*.12,cy+r*.08),fill="white")
        d.ellipse((cx+dx*r-r*.055,cy-r*.12,cx+dx*r+r*.055,cy+r*.02),fill="#292536")
    if math.sin(t*beat*math.pi*2+phase)>.12:
        d.ellipse((cx-r*.19,cy+r*.25,cx+r*.19,cy+r*.58),fill="#7B334A")
    else:
        d.arc((cx-r*.2,cy+r*.18,cx+r*.2,cy+r*.53),5,175,fill=outline,width=max(2,int(3*scale)))
    d.ellipse((cx-r*.72,cy+r*.18,cx-r*.48,cy+r*.34),fill="#F7A6A6")
    d.ellipse((cx+r*.48,cy+r*.18,cx+r*.72,cy+r*.34),fill="#F7A6A6")

def wrap_text(d,text,f,max_width):
    out=[]; current=""
    for word in str(text).split():
        test=(current+" "+word).strip()
        if current and d.textlength(test,font=f)>max_width:
            out.append(current); current=word
        else: current=test
    if current: out.append(current)
    return out or [""]

def frame(t,duration,lyrics,title,w,h,seed,bpm):
    sky,ground,accent=THEMES[int(t//24)%len(THEMES)]
    img=Image.new("RGB",(w,h),sky); d=ImageDraw.Draw(img)
    scale=min(w/960,h/540); sun=int(42*scale)
    d.ellipse((w-sun*3,sun,w-sun,sun*3),fill=accent)
    for i in range(3):
        x=int(((i*370+t*18)%(w+220))-110); y=int(h*(.15+.08*(i%2)))
        for dx,rr in ((0,24),(28,32),(62,22)):
            r=int(rr*scale); d.ellipse((x+int(dx*scale)-r,y-r,x+int(dx*scale)+r,y+r),fill="white")
    gy=int(h*.70)
    d.ellipse((-w*.25,gy-h*.08,w*.65,h*1.12),fill=ground)
    d.ellipse((w*.35,gy-h*.02,w*1.25,h*1.12),fill=ground)
    nf=font(max(18,int(42*scale)))
    for i,glyph in enumerate(("♪","♫","♪")):
        x=int(w*(.18+.32*i)+math.sin(t*1.7+i)*18*scale)
        y=int(h*(.24+.06*(i%2))+math.cos(t*1.4+i)*12*scale)
        d.text((x,y),glyph,font=nf,fill="white",stroke_width=1,stroke_fill="#7A5798")
    if w>h: centers=[int(w*.32),int(w*.5),int(w*.68)]; cs=scale*1.05; by=int(h*.60)
    else: centers=[int(w*.25),int(w*.5),int(w*.75)]; cs=scale*.82; by=int(h*.55)
    for i,cx in enumerate(centers): character(d,cx,by,cs,COLORS[(i+seed)%len(COLORS)],t,i*1.7,i,bpm)
    intro=min(3,duration*.05)
    if t<intro: text=title
    else:
        step=max(duration-intro,.1)/max(len(lyrics),1)
        text=lyrics[min(int((t-intro)/step),len(lyrics)-1)]
    ch=int(h*(.17 if w>h else .14)); cy=h-ch-int(h*.055); margin=int(w*.055)
    d.rounded_rectangle((margin,cy,w-margin,cy+ch),radius=max(14,int(ch*.22)),fill="white")
    fs=max(18,int(min(w*.052,ch*.42))); f=font(fs)
    lines=wrap_text(d,text,f,w-margin*2-int(w*.05))[:2]; lh=int(fs*1.22)
    sy=cy+(ch-lh*len(lines))/2
    for i,line in enumerate(lines): d.text((w/2,sy+i*lh),line,font=f,fill="#29304F",anchor="mm")
    sf=font(max(12,int(18*scale)))
    d.rounded_rectangle((margin,int(h*.045),min(w-margin,margin+int(w*.48)),int(h*.045+36*scale)),radius=12,fill="white")
    d.text((margin+12*scale,int(h*.045+18*scale)),"MUSIK ANAK CERIA",font=sf,fill="#493B55",anchor="lm")
    return img

def render(audio,output,lines,title,w=960,h=540,seed=0,bpm=110,intro=None):
    duration=audio_seconds(audio); output=Path(output); output.parent.mkdir(parents=True,exist_ok=True)
    proc=subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(),"-y","-loglevel","error","-f","rawvideo","-pix_fmt","rgb24","-s",f"{w}x{h}","-r",str(FPS),"-i","-","-i",str(audio),"-map","0:v:0","-map","1:a:0","-c:v","libx264","-preset","veryfast","-crf","25","-pix_fmt","yuv420p","-af","loudnorm=I=-14:TP=-1.5","-ar","44100","-c:a","aac","-b:a","160k","-t",str(duration),"-movflags","+faststart",str(output)],stdin=subprocess.PIPE)
    try:
        for n in range(int(duration*FPS)):
            proc.stdin.write(frame(n/FPS,duration,lines or [title],title,w,h,seed,bpm).tobytes())
        proc.stdin.close(); code=proc.wait()
    except Exception:
        proc.kill(); raise
    if code: raise RuntimeError(f"FFmpeg gagal merender {output.name} (exit {code}).")
    return duration

def render_variants(mp3_bytes,lines,title,output_dir,seed=0,formats="both",bpm=110):
    output_dir=Path(output_dir); output_dir.mkdir(parents=True,exist_ok=True)
    requested={"youtube","shorts"} if formats=="both" else {x.strip() for x in formats.split(",") if x.strip()}
    if not requested or not requested.issubset({"youtube","shorts"}): raise ValueError("Format harus both, youtube, atau shorts.")
    results={}
    with tempfile.TemporaryDirectory() as td:
        audio=Path(td)/"song.mp3"; audio.write_bytes(mp3_bytes)
        for name,dims in (("youtube",(960,540)),("shorts",(540,960))):
            if name not in requested: continue
            filename="kids-review-16x9.mp4" if name=="youtube" else "kids-review-9x16.mp4"
            target=output_dir/filename
            duration=render(audio,target,lines,title,*dims,seed=seed,bpm=bpm)
            results[name]={"path":str(target),"filename":filename,"duration_seconds":round(duration,2),"width":dims[0],"height":dims[1]}
    return results

def render_mp3(mp3_bytes,lines,title):
    with tempfile.TemporaryDirectory() as tmp:
        result=render_variants(mp3_bytes,lines,title,tmp,formats="youtube")
        return Path(result["youtube"]["path"]).read_bytes()
