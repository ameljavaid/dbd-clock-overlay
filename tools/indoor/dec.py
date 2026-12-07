import gzip, sys, numpy as np
A='abcdefghijkmnopqrstuvwxyz2345678'
def dec(s, n, cw, ch):
    s=s.replace(' ','').replace('\n','')
    bits=0; v=0; out=bytearray()
    for c in s:
        v=(v<<5)|A.index(c); bits+=5
        if bits>=8: out.append((v>>(bits-8))&255); bits-=8
    raw=gzip.decompress(bytes(out[:n]))
    return np.frombuffer(raw,np.uint8).reshape(ch,cw)
