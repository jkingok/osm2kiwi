import json,sys
prof,img,path=sys.argv[1:4]
d=json.load(open(prof))
for e in d['udf_tree']:
    if e['path']==path:
        fe=e['fe'];f=open(img,'rb');out=b'';n=fe['info_len']
        for ad in fe['ads']:
            f.seek((257+ad['pos'])*2048);out+=f.read(min(ad['len'],n));n-=ad['len']
        sys.stdout.buffer.write(out)
