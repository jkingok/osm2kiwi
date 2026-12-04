meta:
  id: kiwi_region
  title: KIWI REGION.KWI route-planning / routing network (magic 0041)
  endian: be
doc: |
  First-pass skeleton for REGION.KWI (1.37 GB routing data). Only the leading
  header words are identified; the route-planning network (nodes/links/costs,
  the generalised hierarchy) is the next major RE target -> body is opaque here.
seq:
  - id: h0                    # 0x0041
    type: u2
  - id: h1
    type: u2
  - id: h2
    type: u2
  - id: h3
    type: u2
  - id: count_or_ver
    type: u2
  - id: first_offset          # observed 0x4f0b...
    type: u2
  - id: rest
    size-eos: true
