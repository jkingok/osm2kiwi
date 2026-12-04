meta:
  id: kiwi_graphics
  title: KIWI graphic/pictograph raster bank (magic 0013 0001)
  endian: be
doc: |
  First-pass. Files: PCT2DAT.KWI, PCT256D.KWI, GRA256D.KWI (and VAR256D sub-blocks).
  Header carries a small directory of entry offsets; raster payload follows.
  Body not yet fully decoded -> exposed as opaque for Web IDE inspection.
seq:
  - id: magic                 # 0x0013
    type: u2
  - id: ver_a                 # 0x0001
    type: u2
  - id: ver_b                 # 0x0001
    type: u2
  - id: reserved0
    type: u2
  - id: reserved1
    type: u4
  - id: tag                   # repeats 0x0013
    type: u2
  - id: count                 # entry count (observed 4 / 8)
    type: u2
  - id: dir                   # directory entries (offset table) -- first-pass guess
    type: dir_entry
    repeat: expr
    repeat-expr: count
  - id: rest
    size-eos: true
types:
  dir_entry:
    seq:
      - id: offset
        type: u4
      - id: size
        type: u2
