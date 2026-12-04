"""Minimal OSM PBF reader (no pyosmium needed).

The OSMPBF protobuf schema is built at import time with descriptor_pb2, so only
the already-installed `protobuf` package (upb C backend) and numpy are needed.
Supports zlib and raw blobs (what Geofabrik ships). Blocks are independent, so
callers can fan them out over a multiprocessing pool via blob_offsets()/read_block().
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import struct
import zlib

import numpy as np
from google.protobuf import descriptor_pb2, descriptor_pool, message_factory

_F = descriptor_pb2.FieldDescriptorProto
_OPT, _REP = _F.LABEL_OPTIONAL, _F.LABEL_REPEATED
_T = {"bytes": _F.TYPE_BYTES, "string": _F.TYPE_STRING, "int32": _F.TYPE_INT32, "uint32": _F.TYPE_UINT32,
      "int64": _F.TYPE_INT64, "sint64": _F.TYPE_SINT64, "sint32": _F.TYPE_SINT32, "msg": _F.TYPE_MESSAGE,
      "bool": _F.TYPE_BOOL}

# name -> [(field name, number, type, repeated?, packed?, msg type)]
_SCHEMA = {
    "BlobHeader": [("type", 1, "string", 0, 0, None), ("indexdata", 2, "bytes", 0, 0, None),
                   ("datasize", 3, "int32", 0, 0, None)],
    "Blob": [("raw", 1, "bytes", 0, 0, None), ("raw_size", 2, "int32", 0, 0, None),
             ("zlib_data", 3, "bytes", 0, 0, None), ("lzma_data", 4, "bytes", 0, 0, None),
             ("lz4_data", 6, "bytes", 0, 0, None), ("zstd_data", 7, "bytes", 0, 0, None)],
    "StringTable": [("s", 1, "bytes", 1, 0, None)],
    "PrimitiveBlock": [("stringtable", 1, "msg", 0, 0, "StringTable"),
                       ("primitivegroup", 2, "msg", 1, 0, "PrimitiveGroup"),
                       ("granularity", 17, "int32", 0, 0, None), ("lat_offset", 19, "int64", 0, 0, None),
                       ("lon_offset", 20, "int64", 0, 0, None)],
    "PrimitiveGroup": [("nodes", 1, "msg", 1, 0, "Node"), ("dense", 2, "msg", 0, 0, "DenseNodes"),
                       ("ways", 3, "msg", 1, 0, "Way"), ("relations", 4, "msg", 1, 0, "Relation")],
    "Node": [("id", 1, "sint64", 0, 0, None), ("keys", 2, "uint32", 1, 1, None),
             ("vals", 3, "uint32", 1, 1, None), ("lat", 8, "sint64", 0, 0, None),
             ("lon", 9, "sint64", 0, 0, None)],
    "DenseNodes": [("id", 1, "sint64", 1, 1, None), ("lat", 8, "sint64", 1, 1, None),
                   ("lon", 9, "sint64", 1, 1, None), ("keys_vals", 10, "int32", 1, 1, None)],
    "Way": [("id", 1, "int64", 0, 0, None), ("keys", 2, "uint32", 1, 1, None),
            ("vals", 3, "uint32", 1, 1, None), ("refs", 8, "sint64", 1, 1, None)],
    "Relation": [("id", 1, "int64", 0, 0, None), ("keys", 2, "uint32", 1, 1, None),
                 ("vals", 3, "uint32", 1, 1, None), ("roles_sid", 8, "int32", 1, 1, None),
                 ("memids", 9, "sint64", 1, 1, None), ("types", 10, "int32", 1, 1, None)],
}


def _build():
    fd = descriptor_pb2.FileDescriptorProto(name="kiwi_osmpbf.proto", package="kiwiosmpbf", syntax="proto2")
    for mname, fields in _SCHEMA.items():
        m = fd.message_type.add(name=mname)
        for fname, num, typ, rep, packed, mt in fields:
            f = m.field.add(name=fname, number=num, type=_T[typ], label=_REP if rep else _OPT)
            if mt:
                f.type_name = ".kiwiosmpbf." + mt
            if packed:
                f.options.packed = True
    pool = descriptor_pool.DescriptorPool()
    pool.Add(fd)
    return {n: message_factory.GetMessageClass(pool.FindMessageTypeByName("kiwiosmpbf." + n)) for n in _SCHEMA}


M = _build()


def blob_offsets(path):
    """Yield (offset, size) of every OSMData blob."""
    with open(path, "rb") as f:
        pos = 0
        while True:
            h = f.read(4)
            if len(h) < 4:
                return
            hl = struct.unpack(">I", h)[0]
            bh = M["BlobHeader"].FromString(f.read(hl))
            pos += 4 + hl
            if bh.type == "OSMData":
                yield pos, bh.datasize
            f.seek(bh.datasize, 1)
            pos += bh.datasize


def read_block(path, off, size):
    with open(path, "rb") as f:
        f.seek(off)
        blob = M["Blob"].FromString(f.read(size))
    if blob.HasField("zlib_data"):
        data = zlib.decompress(blob.zlib_data)
    elif blob.HasField("raw"):
        data = blob.raw
    else:
        raise ValueError("unsupported blob compression (only zlib/raw)")
    return M["PrimitiveBlock"].FromString(data)


def block_strings(pb):
    return [s.decode("utf-8", "replace") for s in pb.stringtable.s]


def nano_to_e7(nano):
    """int64 nanodegrees -> int64 1e-7 deg, round half even (exact integer arithmetic)."""
    nano = np.asarray(nano, dtype=np.int64)
    q = nano // 100
    r = nano - q * 100
    return q + ((r > 50) | ((r == 50) & (q % 2 == 1)))


def dense_e7(pb, grp):
    """Return (ids int64, lat int64, lon int64 in 1e-7 deg) of a DenseNodes group (exact)."""
    d = grp.dense
    gran = pb.granularity or 100
    ids = np.cumsum(np.array(d.id, dtype=np.int64))
    lat = nano_to_e7(pb.lat_offset + gran * np.cumsum(np.array(d.lat, dtype=np.int64)))
    lon = nano_to_e7(pb.lon_offset + gran * np.cumsum(np.array(d.lon, dtype=np.int64)))
    return ids, lat, lon


def node_e7(pb, n):
    """(lat, lon) of a plain Node in int 1e-7 deg (exact)."""
    gran = pb.granularity or 100
    return (int(nano_to_e7(pb.lat_offset + gran * n.lat)), int(nano_to_e7(pb.lon_offset + gran * n.lon)))


def dense_arrays(pb, grp):
    """Return (ids int64, lat float64, lon float64) of a DenseNodes group; the floats are the
    nearest doubles to the exact 1e-7-degree values (one correctly rounded division each)."""
    ids, lat, lon = dense_e7(pb, grp)
    return ids, lat / 1e7, lon / 1e7


def dense_tags(grp, strings):
    """Yield (index, tags dict) for dense nodes that carry tags."""
    kv = grp.dense.keys_vals
    if not len(kv):
        return
    i, n, idx = 0, len(kv), 0
    kv = list(kv)
    while i < n:
        if kv[i] == 0:
            i += 1
            idx += 1
            continue
        tags = {}
        while kv[i] != 0:
            tags[strings[kv[i]]] = strings[kv[i + 1]]
            i += 2
        yield idx, tags
        i += 1
        idx += 1


def obj_tags(o, strings):
    return {strings[k]: strings[v] for k, v in zip(o.keys, o.vals)}
