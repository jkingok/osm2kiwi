import json,sys,hashlib
def openf(prof,img):
    d=json.load(open(prof))
    for e in d['udf_tree']:
        if e['path']=='/ALLDATA.KWI': fe=e['fe'];break
    return open(img,'rb'),(257+fe['ads'][0]['pos'])*2048
P=sys.argv[1]
A=openf('464210-2410_Aus_21_NZ_10.json',P+'464210-2410 Aus 21 NZ 10.iso')
B=openf('464210-2900_Aus_24_NZ_13.json',P+'464210-2900 Aus 24 NZ 13.iso')
def rd(X,sec,n): X[0].seek(X[1]+sec*2048); return X[0].read(n)
for name,sa,sb in [('rec4',255337,279403),('rec6',255343,279408),('rec7',255676,279742),('rec21',523845,547911),('rec27',523877,547942)]:
    a=rd(A,sa,1<<20); b=rd(B,sb,1<<20)
    found=None
    for k in range(0,4096,1):
        probe=a[8192+k:8192+k+512]
        j=b.find(probe)
        if j>=0: found=(8192+k,j);break
    if found:
        ia,ib=found; d=ib-ia
        n=min(len(a),len(b))-abs(d)-1
        x=a[max(0,-d):]; y=b[max(0,d):]; m=min(len(x),len(y))
        print(name,'shift new-old',d,'bytes; equal frac over 1MB %.4f'%(sum(1 for i in range(0,m,7) if x[i]==y[i])/len(range(0,m,7))))
    else: print(name,'no 512B match')
# rec7 whole compare with shift
