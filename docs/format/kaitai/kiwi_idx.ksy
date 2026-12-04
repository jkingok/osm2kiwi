meta:
  id: kiwi_idx
  title: Denso DCTR index data (INDEXDAT.KWI header + IDX frame header + DCTF definitions)
  endian: be
  file-extension: [kwi, idx]
doc: |
  Minimal spec for KIWI v1.22 ch.11 index data as written by Denso (AU 2.30).
  All D offsets / SWS sizes are in 2-byte words.  Use type `indexdat` for
  INDEXDAT.KWI and `frame_file` for IDX\*.IDX.  See INDEX_FORMAT.md.
seq:
  - id: magic
    size: 4
instances:
  indexdat:
    pos: 0
    type: indexdat
    if: magic == [0x44, 0x43, 0x54, 0x52]
  frame:
    pos: 0
    type: frame_file
    if: magic != [0x44, 0x43, 0x54, 0x52]
types:
  indexdat:
    seq:
      - id: decl
        contents: DCTR
      - id: version
        type: str
        size: 8
        encoding: ASCII
      - id: date_bcd
        size: 8
      - id: copyright
        type: strz
        size: 32
        encoding: ASCII
      - id: user_size
        type: u4
      - id: user_ofs
        type: u4
      - id: exp_size
        type: u4
      - id: exp_ofs
        type: u4
      - id: num_vol
        type: u4
      - id: vol_size
        type: u4
      - id: vol_ofs
        type: u4
      - id: num_poi
        type: u4
      - id: poi_size
        type: u4
      - id: poi_ofs
        type: u4
      - id: title
        type: char_list
    instances:
      volumes:
        pos: vol_ofs * 2
        type: mgmt_record
        size: vol_size * 2
        repeat: expr
        repeat-expr: num_vol
      pois:
        pos: poi_ofs * 2
        type: mgmt_record
        size: poi_size * 2
        repeat: expr
        repeat-expr: num_poi
  mgmt_record:
    seq:
      - id: decl
        type: str
        size: 4
        encoding: ASCII
      - id: func
        type: str
        size: 4
        encoding: ASCII
      - id: addr_decl
        type: str
        size: 4
        encoding: ASCII
      - id: exp_size
        type: u4
      - id: exp_ofs
        type: u4
      - id: keyboard
        size: 4
      - id: bbox_min
        type: pid
      - id: bbox_max
        type: pid
      - id: frame_size
        type: u4
      - id: frame_addr
        type: u4
      - id: title
        type: char_list
    instances:
      target:
        pos: frame_addr * 2
        type: fnme
  pid:
    doc: sign-magnitude int32 lat, lon; unit 1/2048 arc-second
    seq:
      - id: lat_raw
        type: u4
      - id: lon_raw
        type: u4
    instances:
      lat:
        value: '(lat_raw & 0x7fffffff) / 7372800.0 * ((lat_raw >> 31) == 1 ? -1 : 1)'
      lon:
        value: '(lon_raw & 0x7fffffff) / 7372800.0 * ((lon_raw >> 31) == 1 ? -1 : 1)'
  char_list:
    seq:
      - id: size_words
        type: u2
      - id: body
        size: size_words * 2 - 2
  fnme:
    seq:
      - id: ofs
        type: u4
      - id: name_words
        type: u2
      - id: name
        type: strz
        size: name_words * 2
        encoding: ASCII
  frame_file:
    seq:
      - id: sig
        type: str
        size: 4
        encoding: ASCII
      - id: num_records
        type: u4
      - id: rec_size
        type: u4
      - id: rec_ofs
        type: u4
    instances:
      detail:
        pos: rec_ofs * 2
        size: rec_size * 2
        type: detail
  detail:
    seq:
      - id: sig
        type: str
        size: 4
        encoding: ASCII
      - id: words
        type: u4
        repeat: expr
        repeat-expr: 'sig == "DPOI" ? 8 : 22'
    instances:
      def_fnme:
        pos: words[3] * 2
        type: fnme
      data_fnme:
        pos: words[5] * 2
        type: fnme
        if: words[5] != 0 and words[5] != 0xffffffff
  dctf:
    doc: definition frame; parse at def_fnme.ofs * 2 of the frame file
    seq:
      - id: magic
        contents: DCTF
      - id: data_type
        type: str
        size: 4
        encoding: ASCII
      - id: reserved
        size: 4
      - id: num_fields
        type: u4
      - id: fields
        type: field_def
        repeat: expr
        repeat-expr: num_fields
  field_def:
    seq:
      - id: app
        type: str
        size: 4
        encoding: ASCII
      - id: desc
        type: str
        size: 4
        encoding: ASCII
      - id: type
        type: str
        size: 2
        encoding: ASCII
      - id: count
        size: 2
        doc: N (big endian) or, if desc == VRBL, the 2-char type of the count prefix
      - id: addl
        size: 4
