meta:
  id: kiwi_voice
  title: KIWI DICVCE56.KWI voice data (magic 0f61 3c00)
  endian: be
  encoding: ISO-8859-1
doc: |
  First-pass. Same 0f.. container family as data_volume but a distinct sub-magic.
  Header holds a table of DSA/size offsets to voice clip banks; audio payload opaque.
seq:
  - id: magic                 # 0f 61 3c 00
    type: u4
  - id: magic2                # 3c 35 7d 00
    type: u4
  - id: ver                   # 0000 0166
    type: u4
  - id: entries               # offset/size table (first-pass: raw words)
    type: u4
    repeat: expr
    repeat-expr: 8
  - id: rest
    size-eos: true
