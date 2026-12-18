#!/usr/bin/env python3
"""What changed in each sequence since the baseline: removed and added source ranges, with the words.

Usage: python3 prproj_diff.py [sequence-prefix ...]     e.g. python3 prproj_diff.py 1.6 1.7
Baseline: exports/prproj/baseline sequences (2026-11-24 11-39).json   Words: exports/timeline/export transcript.tsv
"""
import csv, json, sys
import read_prproj
BASE = "exports/prproj/baseline sequences (2026-11-24 11-39).json"
def F(s): s=int(round(s)); return f"{s//60}:{s%60:02d}"
def S(t):
    p=[float(x) for x in t.split(':')]; return p[0]*3600+p[1]*60+p[2]
def subtract(a,b,cuts):
    out=[(a,b)]
    for c,d in cuts:
        nxt=[]
        for x,y in out:
            if d<=x or c>=y: nxt.append((x,y)); continue
            if c>x: nxt.append((x,c))
            if d<y: nxt.append((d,y))
        out=nxt
    return [(x,y) for x,y in out if y-x>=0.4]
def pieces(A,B):
    """parts of what is on screen in A whose source range is on no track of B; returned in A's sequence time"""
    res=[]
    Bp=read_prproj.speech(B)
    for c in read_prproj.speech(A):
        same=[(min(d['src_in'],d['src_out']),max(d['src_in'],d['src_out'])) for d in list(B)+Bp if d['name']==c['name']]
        for x,y in subtract(c['src_in'],c['src_out'],same):
            res.append((c['start']+x-c['src_in'], c['start']+y-c['src_in'], c['name'], x))
    return res
def main():
    base=json.load(open(BASE)); cur=read_prproj.read()
    words={}
    for r in csv.DictReader(open('exports/timeline/export transcript.tsv'),delimiter='\t',quoting=csv.QUOTE_NONE):
        if not r['in_section']: continue
        words.setdefault(r['section'],[]).append((S(r['in_section']),r['text']))
    pre=sys.argv[1:]
    for k in sorted(base):
        if k not in cur or (pre and not any(k.startswith(p) for p in pre)): continue
        rem=pieces(base[k]['clips'],cur[k]['clips']); add=pieces(cur[k]['clips'],base[k]['clips'])
        if not rem and not add: continue
        print(f"\n## {k}   {F(base[k]['duration_s'])} -> {F(cur[k]['duration_s'])}")
        for a,b,n,_ in rem:
            txt=' '.join(t for s,t in words.get(k,[]) if a-0.7<=s<b-0.7)
            print(f"  CUT  {F(a)}-{F(b)} ({b-a:.0f}s) {n[:28]} | {txt[:230]}")
        for a,b,n,x in add:
            print(f"  ADD  at {F(a)} ({b-a:.0f}s) {n[:28]} source {F(x)}")
if __name__=='__main__': main()
