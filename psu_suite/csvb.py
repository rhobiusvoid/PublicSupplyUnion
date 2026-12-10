import struct,re,collections
def parse(path):
    return parse_bytes(open(path,'rb').read())
def parse_bytes(b):
    assert b[:8]==b'CSVBv4.3',b[:8]
    nt,toff,e1,e2,e3,doff=struct.unpack_from('<6I',b,8)   # nt tables; type array off; ...; descriptor off
    descs=[]
    for i in range(nt):
        o=doff+40*i
        name=b[o:o+16].split(b'\0')[0].decode('latin1')
        typ,rows,stride,ncol,coloff,dataoff=struct.unpack_from('<6I',b,o+16)
        descs.append(dict(name=name,typ=typ,rows=rows,stride=stride,ncol=ncol,coloff=coloff,dataoff=dataoff))
    # column type array: one u32 per column, ordered by table
    ci=0
    ctypes=[struct.unpack_from('<I',b,toff+4*i)[0] for i in range(sum(d['ncol'] for d in descs))]
    for d in descs:
        d['ctypes']=ctypes[ci:ci+d['ncol']]; ci+=d['ncol']
    return b,descs,(toff,e1,e2,e3,doff)
if __name__=='__main__' and False:
    import sys,glob
    seen=collections.defaultdict(set)
    for p in sorted(glob.glob('/tmp/claude-0/bp/*.bin')):
        try: b,ds,hdr=parse(p)
        except Exception as e: print(p,'ERR',e); continue
        print(p.split('/')[-1],len(b),'tables',len(ds),[hex(x) for x in hdr], 'last data end',max(d['dataoff']+d['rows']*d['stride'] for d in ds))
        for d in ds:
            seen[tuple(d['ctypes'])].add(d['stride'])
    print('distinct col type sets:',len(seen))
    ts=collections.Counter(t for k in seen for t in k); print('types seen',sorted(ts.items()))

# Type 25 is a 4-byte word (a hash or flags), not 8: read as 8 it pushed every later column of its row 4 bytes off,
# so values sat under the previous column's name (unit_param UNIQUE, weapon_param UNIQUE). Rows are padded to 8.
SZ={2:4,3:4,5:2,6:1,10:4,25:4,27:8,28:2}
FMT={2:'<i',3:'<f',5:'<h',6:'<B',10:'<i',25:'<I',27:'<Q',28:'<h'}
def layout(d):
    offs=[];o=0
    for t in d['ctypes']:
        s=SZ[t]; o=(o+s-1)//s*s; offs.append(o); o+=s
    return offs,o
_ROWFMT={}
def row_struct(d):
    """One struct for a whole row (padding included), cached per column layout and stride."""
    k=(tuple(d['ctypes']),d['stride'])
    if k not in _ROWFMT:
        offs,_=layout(d); f='<'; o=0
        for t,off in zip(d['ctypes'],offs):
            f+='x'*(off-o)+FMT[t][1]; o=off+SZ[t]
        f+='x'*(d['stride']-o)
        _ROWFMT[k]=struct.Struct(f)
    return _ROWFMT[k]
def rows(b,hdr,d,only=None):
    """Every row of table d (or just row `only`, as a one-row list)."""
    e1=hdr[1]; st=row_struct(d); ct=d['ctypes']
    strs=[i for i,t in enumerate(ct) if t==27]; flts=[i for i,t in enumerate(ct) if t==3]
    if only is None:
        raw=st.iter_unpack(b[d['dataoff']:d['dataoff']+d['rows']*d['stride']]) if d['rows'] else []
    else:
        raw=[st.unpack_from(b,d['dataoff']+only*d['stride'])]
    out=[]
    for v in raw:
        row=list(v)
        for i in strs: row[i]=cstr(b,e1,row[i])
        for i in flts: row[i]=round(row[i],5)
        out.append(row)
    return out
def cstr(b,e1,v):
    if v==0: return ''
    p=e1+v
    if 0<=v<len(b)-e1:
        e=b.find(b'\0',p)
        s=b[p:e]
        # 4000, not 200: skill descriptions run longer
        if len(s)<4000 and all(c>=32 or c in (9,10) for c in s): return s.decode('utf-8','replace')
    return f'@{v:#x}'

def meta_names(b,hdr,drows):
    e1=hdr[1]; out=[]
    for r in drows:  # meta row: name hash (25), column index (2), name (27), ...
        out.append(r[2] if isinstance(r[2],str) and not r[2].startswith('@') else '')
    return out
def export_all(path,outdir):
    import os,csv,json
    b,ds,h=parse(path); by={d['name']:d for d in ds}
    n=os.path.basename(path)[:-4]; os.makedirs(f'{outdir}/{n}',exist_ok=True)
    for d in ds:
        if d['name'].endswith('_') and d['name'][:-1] in by: continue
        r=rows(b,h,d); hdrn=None
        m=by.get(d['name']+'_')
        if m: hdrn=meta_names(b,h,rows(b,h,m))
        with open(f"{outdir}/{n}/{d['name']}.csv",'w',newline='',encoding='utf-8') as f:
            w=csv.writer(f)
            w.writerow(hdrn if hdrn and len(hdrn)==len(d['ctypes']) else [f'c{i}_t{t}' for i,t in enumerate(d['ctypes'])])
            w.writerows(r)


if __name__=='__main__':
    # usage: python csvb.py <folder with *_param.bin> <output folder>
    import sys,glob,os
    src,dst=sys.argv[1],sys.argv[2]
    for p in sorted(glob.glob(os.path.join(src,'*.bin'))):
        try: export_all(p,dst); print('ok  ',os.path.basename(p))
        except Exception as e: print('skip',os.path.basename(p),e)
