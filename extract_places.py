#!/usr/bin/env python3
"""OSM place nodes (city/town/village/suburb/locality/hamlet) for KIWI name frames."""
import osmium, pickle, sys
RANK = {'city':0,'town':1,'suburb':2,'village':2,'hamlet':3,'locality':3,'island':3,'neighbourhood':4}
out=[]
class H(osmium.SimpleHandler):
    def node(self, n):
        p = n.tags.get('place')
        if p in RANK and n.tags.get('name'):
            pop = n.tags.get('population','')
            try: pop = int(pop.replace(',',''))
            except ValueError: pop = 0
            out.append(dict(id=n.id, place=p, rank=RANK[p], name=n.tags['name'], pop=pop,
                            lon=n.location.lon, lat=n.location.lat))
H().apply_file(sys.argv[1])
pickle.dump(out, open('places.pkl','wb'))
from collections import Counter
print(len(out), Counter(o['place'] for o in out))
