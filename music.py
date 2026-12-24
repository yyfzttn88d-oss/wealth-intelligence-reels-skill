import numpy as np, sys, wave
SR=44100
def note(n): return 440*2**((n-69)/12)
def pad(freqs,dur):
    t=np.arange(int(dur*SR))/SR;s=np.zeros_like(t)
    for f in freqs:
        for det in(-0.15,0.15):s+=np.sin(2*np.pi*(f+det)*t)+0.25*np.sin(2*np.pi*2*(f+det)*t+0.3)
    env=np.minimum(1,t/0.8)*np.minimum(1,(dur-t)/0.8)
    return s*env/len(freqs)
def pluck(f,dur=1.2):
    t=np.arange(int(dur*SR))/SR
    return (np.sin(2*np.pi*f*t)+0.3*np.sin(2*np.pi*2*f*t))*np.exp(-t*4.5)*np.minimum(1,t/0.004)
def make(total,ticks=(),chimes=(),out='m.wav',seed=0):
    N=int(total*SR);mix=np.zeros(N+SR*6)
    chords=[[57,60,64,67],[53,57,60,64],[48,55,59,64],[55,59,62,64]]  # Am7 Fmaj7 Cmaj7 G6
    cl=2.72;beat=cl/8
    k=0;t0=0.0
    while t0<total:
        ch=chords[k%4];p=pad([note(n) for n in ch],cl+0.9)*0.16
        i=int(t0*SR);mix[i:i+len(p)]+=p
        bass=pluck(note(ch[0]-12),2.5)*0.22;mix[i:i+len(bass)]+=bass
        arp=[ch[0]+12,ch[1]+12,ch[2]+12,ch[3]+12,ch[2]+12,ch[1]+12,ch[3]+12,ch[2]+12]
        for j,n in enumerate(arp):
            if t0+j*beat<total:
                pl=pluck(note(n))*(0.07 if j%2 else 0.1);ii=int((t0+j*beat)*SR);mix[ii:ii+len(pl)]+=pl
        k+=1;t0+=cl
    for tt in ticks:
        tk=pluck(note(88),0.15)*0.25;ii=int(tt*SR);mix[ii:ii+len(tk)]+=tk
    for tt in chimes:
        for n,a in((76,0.18),(81,0.14),(84,0.12)):
            c=pluck(note(n),1.8)*a;ii=int(tt*SR);mix[ii:ii+len(c)]+=c
    # simple echo
    d=int(0.27*SR);mix[d:]+=mix[:-d]*0.25
    mix=mix[:N];fade=np.minimum(1,np.minimum(np.arange(N)/(0.3*SR),(N-np.arange(N))/(1.2*SR)))
    mix*=fade;mix/=np.max(np.abs(mix))*1.12
    st=np.stack([mix,np.roll(mix,int(0.011*SR))],1)
    with wave.open(out,'wb') as w:
        w.setnchannels(2);w.setsampwidth(2);w.setframerate(SR);w.writeframes((st*32767*0.8).astype('<i2').tobytes())
#make(21.5,ticks=(13.5,14.5,15.5),chimes=(16.5,),out='rev_music.wav')
#make(22.0,chimes=(8.75,),out='anc_music.wav')
