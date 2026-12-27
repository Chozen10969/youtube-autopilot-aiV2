"""Offline 2D cartoon renderer for Indonesian kids music (no paid video API)."""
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

def character(d,cx,cy,scale,outfit,t,phase,kind,bpm):
    """Draw a distinct panda, cartoon child, or rabbit with gentle looping motion."""
    beat=max(60,min(int(bpm or 110),160))/60
    cycle=t*beat*math.pi*2+phase
    r=58*scale
    # Every character gets a slightly different dance: hop, sway and alternating foot taps.
    bob=(abs(math.sin(cycle))*15 + max(0,math.sin(cycle*0.5))*5)*scale
    cx += math.sin(cycle*.5)*13*scale
    cy -= bob
    outline="#493B55"
    skin="#F6C49D"
    dark="#393447"
    # Legs and shoes move gently; torso is visible rather than a floating face.
    swing=math.sin(cycle)*13*scale
    torso_top=cy+r*.72
    torso_bottom=cy+r*1.72
    d.rounded_rectangle((cx-r*.62,torso_top,cx+r*.62,torso_bottom),radius=int(18*scale),fill=outfit,outline=outline,width=max(2,int(3*scale)))
    d.line((cx-r*.30,torso_bottom,cx-r*.34+swing,cy+r*2.05),fill=outline,width=max(5,int(10*scale)))
    d.line((cx+r*.30,torso_bottom,cx+r*.34-swing,cy+r*2.05),fill=outline,width=max(5,int(10*scale)))
    d.ellipse((cx-r*.58+swing,cy+r*1.96,cx-r*.12+swing,cy+r*2.18),fill="#FFF4E8",outline=outline,width=max(1,int(2*scale)))
    d.ellipse((cx+r*.12-swing,cy+r*1.96,cx+r*.58-swing,cy+r*2.18),fill="#FFF4E8",outline=outline,width=max(1,int(2*scale)))
    # Arms alternate between waving high and swinging outward on the beat.
    wave=math.sin(cycle)
    left_y=cy+r*(.52-.42*wave)
    right_y=cy+r*(.52+.42*wave)
    left_x=cx-r*(1.02+.10*math.cos(cycle))
    right_x=cx+r*(1.02+.10*math.cos(cycle))
    d.line((cx-r*.55,cy+r*.88,left_x,left_y),fill=outfit,width=max(6,int(14*scale)))
    d.line((cx+r*.55,cy+r*.88,right_x,right_y),fill=outfit,width=max(6,int(14*scale)))
    d.ellipse((left_x-r*.12,left_y-r*.12,left_x+r*.12,left_y+r*.12),fill=skin if kind==1 else "#FFF4E8",outline=outline,width=max(1,int(2*scale)))
    d.ellipse((right_x-r*.12,right_y-r*.12,right_x+r*.12,right_y+r*.12),fill=skin if kind==1 else "#FFF4E8",outline=outline,width=max(1,int(2*scale)))

    # Ears and hair are drawn behind the face to make each cast member recognizable.
    if kind==0:  # panda
        d.ellipse((cx-r*.88,cy-r*1.02,cx-r*.35,cy-r*.48),fill=dark,outline=outline,width=max(1,int(2*scale)))
        d.ellipse((cx+r*.35,cy-r*1.02,cx+r*.88,cy-r*.48),fill=dark,outline=outline,width=max(1,int(2*scale)))
        face="#FFF9EF"
    elif kind==1:  # child
        face=skin
        d.pieslice((cx-r*.98,cy-r*1.12,cx+r*.98,cy+r*.25),180,360,fill="#5B382B",outline=outline,width=max(1,int(2*scale)))
        d.ellipse((cx-r*.92,cy-r*.42,cx-r*.70,cy-r*.08),fill=skin,outline=outline,width=max(1,int(2*scale)))
        d.ellipse((cx+r*.70,cy-r*.42,cx+r*.92,cy-r*.08),fill=skin,outline=outline,width=max(1,int(2*scale)))
    else:  # rabbit
        d.ellipse((cx-r*.72,cy-r*1.92,cx-r*.08,cy-r*.48),fill="#FFF9EF",outline=outline,width=max(2,int(3*scale)))
        d.ellipse((cx+r*.08,cy-r*1.92,cx+r*.72,cy-r*.48),fill="#FFF9EF",outline=outline,width=max(2,int(3*scale)))
        d.ellipse((cx-r*.56,cy-r*1.72,cx-r*.24,cy-r*.66),fill="#F5A9B8")
        d.ellipse((cx+r*.24,cy-r*1.72,cx+r*.56,cy-r*.66),fill="#F5A9B8")
        face="#FFF9EF"

    d.ellipse((cx-r,cy-r,cx+r,cy+r),fill=face,outline=outline,width=max(2,int(4*scale)))
    if kind==0:
        for dx in (-.38,.38):
            d.ellipse((cx+dx*r-r*.24,cy-r*.34,cx+dx*r+r*.24,cy+r*.18),fill=dark)
    elif kind==1:
        d.pieslice((cx-r*.94,cy-r*1.08,cx+r*.94,cy-r*.08),180,350,fill="#5B382B")
    blink = (t + phase*.23) % 3.7 < .16
    for dx in (-.34,.34):
        ex=cx+dx*r
        if blink:
            d.line((ex-r*.12,cy-r*.015,ex+r*.12,cy-r*.015),fill=dark,width=max(2,int(3*scale)))
        else:
            d.ellipse((ex-r*.105,cy-r*.18,ex+r*.105,cy+r*.12),fill="white")
            d.ellipse((ex-r*.045,cy-r*.10,ex+r*.045,cy+r*.07),fill=dark)
            d.ellipse((ex-r*.018,cy-r*.075,ex+r*.005,cy-r*.045),fill="white")
    mouth_open = math.sin(t*beat*math.pi*2+phase) > .05
    if kind==2:
        d.ellipse((cx-r*.10,cy+r*.12,cx+r*.10,cy+r*.27),fill="#E98E9E")
        d.line((cx-r*.10,cy+r*.26,cx-r*.28,cy+r*.36),fill=outline,width=max(1,int(2*scale)))
        d.line((cx+r*.10,cy+r*.26,cx+r*.28,cy+r*.36),fill=outline,width=max(1,int(2*scale)))
    elif mouth_open:
        d.ellipse((cx-r*.18,cy+r*.20,cx+r*.18,cy+r*.55),fill="#7B334A")
    else:
        d.arc((cx-r*.20,cy+r*.16,cx+r*.20,cy+r*.52),5,175,fill=outline,width=max(2,int(3*scale)))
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
    intro=min(3,duration*.05)
    lyric_step=max(duration-intro,.1)/max(len(lyrics),1)
    lyric_index=0 if t<intro else min(int((t-intro)/lyric_step),len(lyrics)-1)
    sky,ground,accent=THEMES[(lyric_index//2+seed)%len(THEMES)]
    img=Image.new("RGB",(w,h),sky); d=ImageDraw.Draw(img)
    scale=min(w/960,h/540); sun=int(42*scale)
    d.ellipse((w-sun*3,sun,w-sun,sun*3),fill=accent)
    for i in range(3):
        x=int(((i*370+t*(24+i*7))%(w+220))-110); y=int(h*(.15+.08*(i%2))+math.sin(t*.8+i)*5*scale)
        for dx,rr in ((0,24),(28,32),(62,22)):
            r=int(rr*scale); d.ellipse((x+int(dx*scale)-r,y-r,x+int(dx*scale)+r,y+r),fill="white")
    gy=int(h*.70)
    d.ellipse((-w*.25,gy-h*.08,w*.65,h*1.12),fill=ground)
    d.ellipse((w*.35,gy-h*.02,w*1.25,h*1.12),fill=ground)
    nf=font(max(18,int(42*scale)))
    for i,glyph in enumerate(("♪","♫","♪","✦")):
        x=int(w*(.14+.24*i)+math.sin(t*1.7+i)*18*scale)
        y=int(h*(.22+.07*(i%2))+math.cos(t*1.4+i)*12*scale)
        d.text((x,y),glyph,font=nf,fill="white",stroke_width=1,stroke_fill="#7A5798")
    # A gently scrolling foreground creates parallax.
    for i in range(7):
        fx=int(((i*173-t*13)%(w+80))-40); fy=int(h*.88)
        d.ellipse((fx-18*scale,fy-5*scale,fx+18*scale,fy+5*scale),fill="#5BA85B")
    # Small flowers and stars add visual detail without external image assets.
    for i in range(6):
        fx=int(w*(.06+.18*i)+math.sin(t*.9+i)*8*scale); fy=int(h*.83)
        d.line((fx,fy,fx,fy-int(22*scale)),fill="#397D4B",width=max(2,int(3*scale)))
        fr=max(3,int(5*scale))
        d.ellipse((fx-fr,fy-int(27*scale)-fr,fx+fr,fy-int(27*scale)+fr),fill="#FFF2A8")
    if w>h: centers=[int(w*.32),int(w*.5),int(w*.68)]; cs=scale*.78; by=int(h*.49)
    else: centers=[int(w*.25),int(w*.5),int(w*.75)]; cs=scale*1.05; by=int(h*.45)
    for i,cx in enumerate(centers):
        drift=math.sin(t*max(60,min(int(bpm or 110),160))/60*math.pi+i*1.9)*w*.012
        character(d,int(cx+drift),by,cs,COLORS[(i+seed)%len(COLORS)],t,i*1.7,i,bpm)
    if t<intro: text=title
    else: text=lyrics[lyric_index]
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
            t=n/FPS
            image=frame(t,duration,lines or [title],title,w,h,seed,bpm)
            zoom=1.0+0.009*(0.5+0.5*math.sin(t*max(60,min(int(bpm or 110),160))/60*math.pi*2))
            zw,zh=int(w/zoom),int(h/zoom)
            left=(w-zw)//2; top=(h-zh)//2
            image=image.crop((left,top,left+zw,top+zh)).resize((w,h),Image.Resampling.BILINEAR)
            proc.stdin.write(image.tobytes())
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
