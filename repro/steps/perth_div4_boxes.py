#!/usr/bin/env python3
"""perth_div4_boxes.py OUT.json - sub-boxes of the Perth L2 slot (115.5-116E, 32-31.667S)
re-divided 2x2 -> 4x4 (keys 'div2:r,c'). Verbatim from the display recipe (C5)."""
import json, sys
ax, ay = 115.5, -32.0; w = 0.5; h = 1/3; ux, uy = w/4096, h/4096
boxes = [dict(level=2, key='div2:%d,%d' % (r, c), anchor=[ax, ay], unit=[ux, uy],
              box=[ax+c*w/4, ay+r*h/4, ax+(c+1)*w/4, ay+(r+1)*h/4]) for r in range(4) for c in range(4)]
json.dump(boxes, open(sys.argv[1], 'w'))
