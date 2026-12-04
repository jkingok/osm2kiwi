meta:
  id: kiwi_alldata
  title: KIWI-W ALLDATA.KWI main-map data (physical format KIWI01-06-00)
  file-extension: kwi
  endian: be
  bit-endian: be
  encoding: ISO-8859-1
doc: |
  Reverse-engineering skeleton (v0.2) for the KIWI-W physical storage format
  as found on Toyota/Lexus AU/NZ Denso DVD nav disc 464210-2900 (ver.R24_V13).
  Spec: KIWI-W Consortium "Input for ISO Physical Storage Format" V1.22.

  v0.2 adds value instances aggressively: decimal degrees, SI metres, raw->real
  unit conversions, enums for coded fields, boolean flag views, and clickable
  Google/OSM URLs built from integer coordinates (portable across all targets).
  Calendar dates need leap-year math, so days1997_to_date() stays in kiwi_links.py.

  NO CHECKSUM exists anywhere in this format, so edited records need no integrity
  recomputation -- only self-consistent sizes/addresses.

seq:
  - id: data_volume
    type: data_volume
    size: 2048
  - id: management_header_table
    type: management_header_table
    size: 2048

instances:
  rec1_target_ofs:
    value: management_header_table.records[0].address_dsa * 2048
    doc: Byte offset reached by record #1's DSA (sectors * 2048) -> a 6-byte pointer table.
  rec1_ptr_table:
    pos: management_header_table.records[0].address_dsa * 2048
    type: parcel_ptr_table_preview
    doc: Record #1 lands on an array of 6-byte DSA+BS records (no filename).

enums:
  one_way_code:
    0: none
    1: forward
    2: backward
    3: two_way_prohibited
  node_type:
    0: intermediate_point
    1: start_point
    2: end_point
    3: reserved
  parcel_direction:
    0: upper
    1: upper_right
    2: right
    3: lower_right
    4: lower
    5: lower_left
    6: left
    7: upper_left
  name_type:
    1: road_name
    2: intersection_name
    3: road_name_prefix
    4: road_name_suffix
    5: road_name_prefix_suffix
    6: exit_no
    7: route_number_display

types:

  # ---- common value types -------------------------------------------------

  pid:
    doc: |
      Parcel ID -- latitude & longitude, 2 words each (seconds + 1/8-second).
      lat_deg/lon_deg are signed decimal degrees (feed these to kiwi_links.py
      for Google Maps / OpenStreetMap URLs).
    seq:
      - id: lat_word0
        type: u2
      - id: lat_word1
        type: u2
      - id: lon_word0
        type: u2
      - id: lon_word1
        type: u2
    instances:
      south:
        value: (lat_word0 & 0x8000) != 0
      west:
        value: (lon_word0 & 0x8000) != 0
      lat_seconds:
        value: '((lat_word0 & 0x7fff) << 5) | (lat_word1 >> 11)'
      lat_eighth:
        value: '(lat_word1 >> 8) & 0x7'
      lon_seconds:
        value: '((lon_word0 & 0x7fff) << 5) | (lon_word1 >> 11)'
      lon_eighth:
        value: '(lon_word1 >> 8) & 0x7'
      lat_deg:
        value: '(south ? -1.0 : 1.0) * (lat_seconds + lat_eighth / 8.0) / 3600.0'
        doc: Signed decimal degrees (negative = south).
      lon_deg:
        value: '(west ? -1.0 : 1.0) * (lon_seconds + lon_eighth / 8.0) / 3600.0'
        doc: Signed decimal degrees (negative = west).
      lat_micro:
        value: '(lat_seconds * 8 + lat_eighth) * 1000000 / 28800'
      lon_micro:
        value: '(lon_seconds * 8 + lon_eighth) * 1000000 / 28800'
      lat_str:
        value: '(south ? "-" : "") + (lat_micro / 1000000).to_s + "." + ((lat_micro % 1000000) + 1000000).to_s.substring(1, 7)'
        doc: Signed decimal-degree string built with integer math (portable).
      lon_str:
        value: '(west ? "-" : "") + (lon_micro / 1000000).to_s + "." + ((lon_micro % 1000000) + 1000000).to_s.substring(1, 7)'
      gmaps_url:
        value: '"https://www.google.com/maps?q=" + lat_str + "," + lon_str'
      osm_url:
        value: '"https://www.openstreetmap.org/?mlat=" + lat_str + "&mlon=" + lon_str + "#map=17/" + lat_str + "/" + lon_str'

  mid:
    doc: Manufacturer Identification (12 bytes).
    seq:
      - id: office
        type: pid
      - id: floor
        type: s1
      - id: reserved
        size: 1
      - id: date_days_since_1997
        type: u2
        doc: Days since 1997-01-01. Use kiwi_links.py days1997_to_date().
    instances:
      date_unix:
        value: 'date_days_since_1997 * 86400 + 852076800'
        doc: Unix epoch seconds (1997-01-01 = 852076800). Integer, verifiable.

  mid_c:
    doc: MID followed by a maker-defined 1-byte-string of the remaining length.
    params:
      - id: total_len
        type: u4
    seq:
      - id: ident
        type: mid
      - id: text
        size: total_len - 12
        type: str

  # ---- 5.1 Data Volume ----------------------------------------------------

  data_volume:
    doc: |
      coverage_ll / coverage_ur expose the disc's bounding box in decimal degrees
      (via their pid instances). AU tops out ~154E; a UR longitude out near
      ~178-179E means NZ data is present.
    seq:
      - id: system_specific_id       # 0, MID:C 64  (-> "AFAU:2.3D,AGAU:2.3D")
        type: mid_c(64)
      - id: data_author_id           # 64, MID:C 64 (-> "denso")
        type: mid_c(64)
      - id: system_id                # 128, MID:C 32
        type: mid_c(32)
      - id: format_version           # 160, C 64  (-> "FORMAT VERSION KIWI01-06-00")
        size: 64
        type: str
      - id: data_version             # 224, C 64
        size: 64
        type: str
      - id: disk_title               # 288, CC 128
        size: 128
        type: str
      - id: data_contents            # 416, B 8
        size: 8
      - id: media_version            # 424, C 32  ('*' evades version check)
        size: 32
        type: str
      - id: coverage_ll              # 456, PID 8  lower-left of coverage
        type: pid
      - id: coverage_ur              # 464, PID 8  upper-right of coverage
        type: pid
      - id: logical_sector_size      # 472, N 2
        type: u2
      - id: sector_size              # 474, N 2
        type: u2
      - id: background_default       # 476, B:B 2
        size: 2
      - id: reserved_478             # 478, 14
        size: 14
      - id: level_management_info    # 492, 256  (see 5.1.1 -- not decoded here)
        size: 256
      - id: reserved_748             # 748, 1300
        size: 1300
    instances:
      osm_bbox_url:
        value: '"https://www.openstreetmap.org/?minlon=" + coverage_ll.lon_str + "&minlat=" + coverage_ll.lat_str + "&maxlon=" + coverage_ur.lon_str + "&maxlat=" + coverage_ur.lat_str + "&box=yes"'
        doc: OSM view of the disc's coverage bounding box.
      gmaps_coverage_url:
        value: '"https://www.google.com/maps?q=" + coverage_ll.lat_str + "," + coverage_ll.lon_str'
        doc: Google Maps at the coverage lower-left corner.

  # ---- 5.2 Management Header Table ---------------------------------------

  management_header_table:
    doc: |
      Sequence of 18-byte Management Header Records. Record 1 = parcel-related,
      2 = region (REGION.KWI), 3 = index (INDEXDAT.KWI), 6 = graphics,
      7 = voice (DICVCE*.KWI).
    seq:
      - id: records
        type: management_header_record
        repeat: expr
        repeat-expr: 113   # 2048 / 18 = 113 (trailing bytes ignored)

  management_header_record:
    doc: |
      18-byte record. External-data records carry DSA=0 + a filename (the data
      lives in that file); internal records carry DSA!=0 + an empty name;
      unused slots are DSA=0xFFFFFFFF.
    seq:
      - id: address_dsa              # DSA 4
        type: u4
      - id: size_bs                  # BS 2 -- size in 2048-byte sectors
        type: u2
      - id: name_raw                 # C 12 (00-padded)
        size: 12
    instances:
      is_valid:
        value: address_dsa != 0xffffffff
      has_name:
        value: 'name_raw[0] != 0'
      file_name:
        value: 'name_raw.to_s("ISO-8859-1")'
      byte_size:
        value: size_bs * 2048
      byte_offset:
        value: address_dsa * 2048
        doc: |
          Provisional. Record 1 reads as 2048-sectors (0x300 -> 1.5 MB), but some
          internal records carry a high byte (0x04xxxxxx) that overflows the file
          as sectors -- the internal DSA unit still needs calibration.

  # ---- 6 parcel chain (sketch; pointer/seek based) ------------------------

  block_set_management_record:
    seq:
      - id: header                   # I::N level number + block-set number
        type: u2
      - id: offset_to_block_mgmt     # D 4
        type: u4
      - id: size_of_block_mgmt       # SWS 4
        type: u4
    instances:
      has_block_mgmt:
        value: offset_to_block_mgmt != 0xffffffff

  block_management_record:
    doc: Reference Record of Parcel Management Information.
    seq:
      - id: parcel_mgmt_addr_dsa     # DSA 4 (FFFFFFFF = none)
        type: u4
      - id: parcel_mgmt_size_bs      # BS 2
        type: u2
      - id: parcel_mgmt_file_name    # C 12 (optional)
        size: 12
        type: str
    instances:
      has_parcel:
        value: parcel_mgmt_addr_dsa != 0xffffffff
      byte_offset:
        value: parcel_mgmt_addr_dsa * 2048
      byte_size:
        value: parcel_mgmt_size_bs * 2048

  parcel_ptr:
    doc: 6-byte DSA+BS record (no filename) from a parcel pointer table.
    seq:
      - id: addr_dsa
        type: u4
      - id: size_bs
        type: u2
    instances:
      is_valid:
        value: addr_dsa != 0xffffffff
      as_bytes:
        value: addr_dsa
        doc: addr as a byte offset (hypothesis for an intra-frame displacement).
      as_sectors:
        value: addr_dsa * 2048
        doc: addr as a 2048-sector address (overflows the file for these values).
      byte_size:
        value: size_bs * 2048

  parcel_ptr_table_preview:
    doc: |
      Array of 6-byte DSA+BS records reached by record #1's DSA -- either Block
      Management Records (6.2.1) or Main Map Parcel Management Records type 0
      (6.3.1.1.1). Preview only; true count comes from the distribution header.
    seq:
      - id: entries
        type: parcel_ptr
        repeat: expr
        repeat-expr: 128

  main_map_parcel_mgmt_record_t0:
    doc: Parcel Management Type 0 -> first address + size of Main Map Data Frame.
    seq:
      - id: first_address_dsa        # DSA 4 (FFFFFFFF = no parcel)
        type: u4
      - id: size_bs                  # BS 2
        type: u2
    instances:
      has_parcel:
        value: first_address_dsa != 0xffffffff
      byte_offset:
        value: first_address_dsa * 2048
      byte_size:
        value: size_bs * 2048

  # ---- 7.2 Road Data Frame leaf records -----------------------------------

  road_distribution_header:
    doc: |
      VALIDATED against disc bytes (0x10a5ca1c): header_size (SWS, *2 bytes) ==
      8 + 4*num_display_class_mgmt + 4*count_additional_data. Offsets in the
      display-class records point into the road data list that follows this header.
    seq:
      - id: header_size              # SWS 2 (unit = 2 bytes)
        type: u2
      - id: total_intersections      # N 2 (FFFF invalid)
        type: u2
      - id: num_display_class_mgmt   # N 1 (<=16)
        type: u1
      - id: count_additional_data    # N 1
        type: u1
      - id: route_planning_packed    # 2 -- level in bits 15-10
        type: u2
      - id: display_class_mgmt
        type: display_class_mgmt_record
        repeat: expr
        repeat-expr: num_display_class_mgmt
      - id: additional_data_mgmt
        type: additional_data_mgmt_record
        repeat: expr
        repeat-expr: count_additional_data
    instances:
      intersections_valid:
        value: total_intersections != 0xffff
      header_bytes:
        value: header_size * 2
      route_planning_level:
        value: route_planning_packed >> 10

  additional_data_mgmt_record:
    doc: Offset+size to a passage-code / composite-node / expansion data frame.
    seq:
      - id: offset_to_frame          # D 2 (FFFF = none)
        type: u2
      - id: size                     # SWS 2
        type: u2
    instances:
      has_data:
        value: offset_to_frame != 0xffff

  display_class_mgmt_record:
    seq:
      - id: offset_by_display_class  # D 2 (FFFF = none)
        type: u2
      - id: num_polylines_packed     # B:N 2 (bits 11-0 = polyline count 1-4095)
        type: u2
    instances:
      has_data:
        value: offset_by_display_class != 0xffff
      num_polylines:
        value: num_polylines_packed & 0x0fff

  road_name_record:
    doc: |
      VALIDATED against disc bytes (names table ~0x10a68646+): declared size_sws*2
      closes exactly to each record's byte length. THIS is the record you edit to
      rename a street: change name/name_len_sws/size_sws together and keep size_sws*2
      == header(16) + name_len_sws*2. No checksum, so no recompute beyond sizes.
    seq:
      - id: size_sws              # u2, *2 = total record bytes
        type: u2
      - id: class_code            # 0xC520 local road, 0xE520 main road
        type: u2
      - id: attr                  # 0x0213 constant observed
        type: u2
      - id: reserved              # 0x0000
        type: u2
      - id: coord_x               # parcel-local (0..4095)
        type: u2
      - id: coord_y               # parcel-local (0..4095)
        type: u2
      - id: link_ref              # 0x16xx -- thread back to the MultiLink this names
        type: u2
      - id: name_len_sws          # u2, *2 = name-field bytes (incl 00 pad if odd)
        type: u2
      - id: name_raw
        type: str
        size: name_len_sws * 2
    instances:
      record_bytes:
        value: size_sws * 2
      name_field_bytes:
        value: name_len_sws * 2
      is_main_road:
        value: (class_code & 0xff00) == 0xe500
      size_is_consistent:
        value: size_sws * 2 == 16 + name_len_sws * 2

  locality_name_record:
    doc: |
      Place/suburb name ("A=LAKELANDS, PERTH, WESTERN AUSTRALIA"). Same skeleton as
      road_name_record but class 0x0420 and a 0201 0201 ffff 0000 middle (no coords).
    seq:
      - id: size_sws              # u2, *2 = total record bytes
        type: u2
      - id: class_code            # 0x0420 observed
        type: u2
      - id: attr1                 # 0x0201
        type: u2
      - id: attr2                 # 0x0201
        type: u2
      - id: link_ref              # 0xffff = none
        type: u2
      - id: reserved              # 0x0000
        type: u2
      - id: name_len_sws          # u2, *2 = name-field bytes (incl pad)
        type: u2
      - id: name_raw
        type: str
        size: name_len_sws * 2
    instances:
      record_bytes:
        value: size_sws * 2
      size_is_consistent:
        value: size_sws * 2 == 14 + name_len_sws * 2

  multilink_management_header:
    doc: First 4 bytes of a MultiLink Header (32 bits, MSB-first).
    seq:
      - id: delete_flag
        type: b1
      - id: temporal_flag
        type: b1
      - id: expansion_data_record_flag
        type: b1
      - id: expansion_header_flag
        type: b1
      - id: multilink_size            # units of 2 bytes, 1-4095
        type: b12
      - id: street_addr_exists
        type: b1
      - id: reserved
        type: b7
      - id: multilink_header_size     # units of 2 bytes, 1-255
        type: b8
    instances:
      multilink_size_bytes:
        value: multilink_size * 2
      multilink_header_size_bytes:
        value: multilink_header_size * 2

  node_info_management_header:
    seq:
      - id: reserved
        type: b5
      - id: num_nodes                 # 1-511
        type: b11

  link_attribute:
    doc: 2-byte Link Attribute of a Link Shape Data record.
    seq:
      - id: validated_one_way
        type: b1
      - id: one_way
        type: b2
        enum: one_way_code
      - id: building_planned
        type: b1
      - id: tunnel
        type: b1
      - id: bridge
        type: b1
      - id: num_intermediate_points   # 0-1023
        type: b10

  coordinate:
    doc: 2-byte parcel-local coordinate; basic parcel is 4096x4096.
    seq:
      - id: integrated_parcel_pos     # bits 15-13 (0-7)
        type: b3
      - id: value                     # bits 12-0 (0-4095 within basic parcel)
        type: b13
    instances:
      grid_fraction:
        value: value / 4096.0
        doc: Fraction across the basic parcel on this axis (0.0-1.0).

  offset_coordinate_record:
    doc: Intermediate shape point as signed 1-byte X/Y deltas (parcel-grid units).
    seq:
      - id: dx
        type: s1
      - id: dy
        type: s1

  link_shape_data:
    doc: |
      One node of a MultiLink polyline: attribute + absolute X/Y in the parcel
      grid + a run of signed-delta intermediate points. To get ground lat/lon,
      combine x.value / y.value with the parcel's lower-left reference PID and
      the Real-length scale (done in kiwi_links.py, needs parcel context).
    seq:
      - id: attribute
        type: link_attribute
      - id: x
        type: coordinate
      - id: y
        type: coordinate
      - id: intermediate_points
        type: offset_coordinate_record
        repeat: expr
        repeat-expr: attribute.num_intermediate_points

  node_record:
    doc: |
      One node in Node & Link Connection Information. node_attribute encodes how
      segments join at intersections; the has_* flags below gate which optional
      fields exist in the Additional Node Record.
    seq:
      - id: node_attribute
        type: node_attribute
      - id: change_flag
        type: u2
      - id: offset_to_additional_node # D 2
        type: u2
    instances:
      has_street_name:
        value: (change_flag & 0x1000) != 0
      has_street_address:
        value: (change_flag & 0x0800) != 0
      has_passage_regulation:
        value: (change_flag & 0x0400) != 0
      is_navigable:
        value: (change_flag & 0x0020) != 0
      has_signal:
        value: (change_flag & 0x0008) != 0
      link_type_code:
        value: change_flag & 0x0007

  node_attribute:
    doc: 4-byte identical-node info / node attribute (32 bits, MSB-first).
    seq:
      - id: node_type
        type: b2
        enum: node_type
      - id: on_boundary
        type: b1
      - id: median_closed
        type: b1
      - id: connected_parcel_pos
        type: b3
        enum: parcel_direction
      - id: crossing_display_class     # 0-15
        type: b4
      - id: crossing_multilink_num     # 0-4095 (4095 invalid)
        type: b12
      - id: node_num_in_crossing       # 0-511
        type: b9
    instances:
      crossing_valid:
        value: crossing_multilink_num != 4095

  # ---- SI-unit leaf records (ready to wire) --------------------------------

  link_length_information:
    doc: 2-byte link length (9-4). length_m is the real distance in metres.
    seq:
      - id: packed
        type: u2
    instances:
      unit_code:
        value: '(packed >> 12) & 0x7'
      length_raw:
        value: packed & 0x0fff
      unit_metres:
        value: '1 << (2 * ((packed >> 12) & 0x7))'
        doc: Unit per LSB in metres (code 0=1m,1=4m,2=16m,...,6=4096m).
      length_m:
        value: '(packed & 0x0fff) * (1 << (2 * ((packed >> 12) & 0x7)))'
        doc: Real link length in metres.

  altitude_information_record:
    doc: Altitude record (7.2.2.1.1.5.1). altitude_m is metres above sea level.
    seq:
      - id: size_packed
        type: u2
      - id: altitude_packed
        type: u2
    instances:
      num_sequential_points:
        value: size_packed & 0x0fff
      altitude_m:
        value: (altitude_packed & 0x3fff) - 4096
        doc: Altitude in metres (stored value carries a +4096 m offset).

  geomagnetic:
    doc: Geomagnetic strength/declination from the Main Map Distribution Header.
    seq:
      - id: strength_raw              # I 2, unit 100 nT
        type: s2
      - id: declination_raw           # I 2, unit 0.1 degree
        type: s2
    instances:
      strength_nt:
        value: strength_raw * 100
        doc: Field strength in nanotesla.
      declination_deg:
        value: declination_raw * 0.1
        doc: Declination in degrees (0=true north, + west, - east).

  # ============================================================================
  # PARCEL (Main Map Data Frame) container -- VALIDATED by byte-identical
  # round-trip of parcel 6/51/9/280 (kiwi_parcel.py). All offsets in SWS (*2).
  # Reached via the §6 management hierarchy (DSA address of the parcel).
  # ============================================================================
  main_map_distribution_header:
    doc: |
      Per-parcel header (§7.1.1). header_size*2 bytes. Carries the Lower-Left
      Reference PID (-> WGS84 via `pid`) and the Basic Data Frame Management
      Records that point at the road/background/name sub-frames (which tile the
      parcel contiguously). Fields between PID and the frame-mgmt records
      (location/mgmt/data-source/real-length/geomagnetic) are not yet individually
      pinned; modelled as opaque in the serializer.
    seq:
      - id: header_size               # SWS
        type: u2
      - id: ll_reference_pid          # Lower-Left Reference PID -> parcel origin
        type: pid
    instances:
      header_bytes:
        value: header_size * 2

  basic_data_frame_mgmt_record:
    doc: |
      6-byte record in the Main Map Distribution Header. Sequence points at the
      Road(1), Background(2), Name(3) [, AddlA, AddlB] sub-frames in order; each
      tiles immediately after the previous. offset==0xffff terminates.
    seq:
      - id: reserved                  # observed 0x0000
        type: u2
      - id: offset_sws                # *2 = byte offset from parcel start
        type: u2
      - id: size_sws                  # *2 = byte size of the sub-frame
        type: u2
    instances:
      present:   {value: 'offset_sws != 0xffff'}
      offset_bytes: {value: offset_sws * 2}
      size_bytes:   {value: size_sws * 2}

  # Road Data List layout (within the Road Data Frame, after road_distribution_header):
  #   per display class @ road_frame_start + DisplayClass.offset_sws*2:
  #     [u2 display_scale_flag (observed 0xe000)] [ multilink_header + body ... ]
  #   display classes are contiguous in ascending index.

  multilink_header:
    doc: |
      First bytes of a MultiLink Data Record (one road polyline). Header is
      hdr_size*2 bytes; whole record is size*2 bytes. Body (shape/connection/
      additional-node) after the header is NOT yet fully decoded -- see STATUS.md.
    seq:
      - id: mgmt                      # 4 B packed
        type: u4
      - id: node_info                 # bits10-0 = node count
        type: u2
      - id: shape_info_mgmt           # SWS size of shape info
        type: u2
      - id: addl_node_mgmt            # SWS size of additional node info
        type: u2
      - id: altitude_mgmt
        type: u2
      - id: passage_mgmt
        type: u2
    instances:
      is_deleted:   {value: '(mgmt >> 31) != 0'}
      size_sws:     {value: '(mgmt >> 16) & 0x0fff'}
      size_bytes:   {value: '((mgmt >> 16) & 0x0fff) * 2'}
      street_addr:  {value: '(mgmt >> 15) & 1'}
      hdr_size_sws: {value: 'mgmt & 0xff'}
      hdr_bytes:    {value: '(mgmt & 0xff) * 2'}
      node_count:   {value: 'node_info & 0x7ff'}

  node_record:
    doc: |
      8-byte Node Record (§7.2.2.1.1.3) in a MultiLink's Node & Link Connection Info.
      VALIDATED on parcel 280. Carries the routing topology (crossing-MultiLink refs)
      and flags for name/navigable. Sequence length = MultiLink node count.
    seq:
      - id: attr                 # u4: node type + boundary + crossing refs
        type: u4
      - id: change_flag          # u2: feature-present flags
        type: u2
      - id: addl_node_offset     # D: from road data frame start to additional node record
        type: u2
    instances:
      node_type:              {value: 'attr >> 30'}          # 0=mid,1=start,2=end
      on_boundary:            {value: '(attr >> 29) & 1'}
      crossing_display_class: {value: '(attr >> 21) & 0xf'}
      crossing_multilink:     {value: '(attr >> 9) & 0xfff'} # 0xfff = invalid
      crossing_node:          {value: 'attr & 0x1ff'}        # 0x1ff = invalid
      has_street_name:        {value: '(change_flag >> 12) & 1'}
      navigable:              {value: '(change_flag >> 5) & 1'}  # on route-planning net
      has_signal:             {value: '(change_flag >> 3) & 1'}
      link_type:              {value: 'change_flag & 7'}

  additional_node_record:
    doc: |
      Pointed to by node_record.addl_node_offset (from road data frame start). Holds
      optional per-node data; when node change_flag bit12 is set, includes a Name Offset
      = displacement from the NAME data frame start to the road's name record (§7.4).
    seq:
      - id: raw
        size-eos: true
