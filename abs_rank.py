import csv, openpyxl, pickle, re, sys
wb=openpyxl.load_workbook('abs/2021Census_geog_desc_1st_2nd_3rd_release.xlsx',read_only=True)
geo={}
for ws in (wb['2021_ASGS_Non_ABS_Structures'],):
    for r in ws.iter_rows(min_row=2,values_only=True):
        if r[0] in ('SAL','LGA'): geo[str(r[1])]=(r[0],r[3],r[4] or 0)
def norm(n):
    n=re.sub(r'\s*\((WA|Western Australia|[^)]*WA[^)]*)\)\s*$','',n,flags=re.I)
    return n.upper().strip()
out={'SAL':{},'LGA':{}}
for kind,f in (('SAL','abs/2021Census_G01_WA_SAL.csv'),('LGA','abs/2021Census_G01_WA_LGA.csv')):
    for r in csv.DictReader(open(f)):
        c=r[kind+'_CODE_2021']; k,name,area=geo[c]; p=int(r['Tot_P_P'])
        out[kind][norm(name)]=(p,area,p/area if area else 0,name)
pickle.dump(out,open('abs_rank.pkl','wb'))
for k in out: print(k,len(out[k]), sorted(out[k].items(),key=lambda x:-x[1][2])[:5])
