#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""iso_sub.py - build a burnable test ISO by substituting a file IN PLACE.

Overwrites a file's data extent in a copy of the original UDF-bridge ISO and pads to the
original length, so NO ISO9660/UDF metadata changes are needed (both filesystems keep the
same extent+length). Replacement must be <= the original file's extent length.

Usage: python3 iso_sub.py <orig.iso> <out.iso> /PATH.KWI <replacement_file> [more /PATH file ...]
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, os, shutil
from iso_read import ISO
SS=2048
def substitute(orig, out, subs):
    iso=ISO(orig); plan=[]
    for path,repl in subs:
        lb=iso.find(path)
        if not lb: raise SystemExit(f"{path} not found in {orig}")
        lba,length=lb; rs=os.path.getsize(repl)
        if rs>length: raise SystemExit(f"{repl} ({rs:,}B) exceeds {path} extent ({length:,}B) - needs rebuild, not substitution")
        plan.append((path,repl,lba,length,rs))
    print("substitution plan:")
    for path,repl,lba,length,rs in plan:
        print(f"  {path}: extent LBA {lba} len {length:,} <- {repl} ({rs:,}B, +{length-rs:,} pad)")
    print(f"copying {orig} -> {out} ...")
    shutil.copyfile(orig,out)
    with open(out,"r+b") as w:
        for path,repl,lba,length,rs in plan:
            w.seek(lba*SS)
            with open(repl,"rb") as r:
                copied=0
                while True:
                    c=r.read(1<<22)
                    if not c: break
                    w.write(c); copied+=len(c)
            # zero-pad remainder of the extent
            pad=length-copied; z=bytes(1<<20)
            while pad>0:
                n=min(pad,len(z)); w.write(z[:n]); pad-=n
            print(f"  wrote {path}: {copied:,}B + {length-copied:,} pad")
    # verify
    v=ISO(out)
    for path,repl,lba,length,rs in plan:
        head=v.extract(*v.find(path))[:16]
        exp=open(repl,"rb").read(16)
        print(f"  verify {path}: {'OK' if head==exp else 'MISMATCH'}")
    print(f"done: {out} ({os.path.getsize(out):,} B)")
if __name__=="__main__":
    orig,out=sys.argv[1],sys.argv[2]; rest=sys.argv[3:]
    subs=[(rest[i],rest[i+1]) for i in range(0,len(rest),2)]
    substitute(orig,out,subs)
