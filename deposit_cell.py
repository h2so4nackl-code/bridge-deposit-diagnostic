"""Conservative TVM BOC representation hashing for ordinary level-zero cells."""
import hashlib
from deposit_diagnostic import require

BOC_MAGIC=bytes.fromhex("b5ee9c72")
MAX_BYTES=96*1024
MAX_CELLS=512
MAX_DEPTH=256


def crc32c(raw):
    n=0xffffffff
    for byte in raw:
        n^=byte
        for _ in range(8):
            n=(n>>1) ^ (0x82f63b78 if n&1 else 0)
    return n^0xffffffff


def parse_cells(raw):
    """Read the bounded, single-root BOC profile; return reachable entries."""
    require(isinstance(raw,bytes) and 10<=len(raw)<=MAX_BYTES and raw[:4]==BOC_MAGIC,
            "unsupported or oversized BOC")
    flags, off=raw[4:6]
    has_crc=bool(flags & 0x40)
    require(flags & 0xb8 == 0,"indexed, cached or extended BOC format is unsupported")
    size=flags & 7
    require(1<=size<=4 and 1<=off<=4,"invalid BOC count widths")
    if has_crc:
        require(crc32c(raw[:-4])==int.from_bytes(raw[-4:],"little"),"BOC CRC32C mismatch")
        raw=raw[:-4]
    pos=6
    def read(n):
        nonlocal pos
        require(0<=n<=len(raw)-pos,"truncated BOC")
        val=raw[pos:pos+n]
        pos+=n
        return val
    def count(n):
        return int.from_bytes(read(n),"big")
    cells,roots,absent,total=count(size),count(size),count(size),count(off)
    require(1<=cells<=MAX_CELLS and roots==1 and absent==0,"unsupported BOC cell or root count")
    root=count(size)
    require(root==0 and total==len(raw)-pos,"invalid BOC root index or payload length")
    entries=[]
    for i in range(cells):
        descriptors=read(2)
        d1,d2=descriptors
        require(d1<=4,"only ordinary level-zero cells with up to four references are supported")
        data=read((d2+1)//2)
        if d2&1:
            require(data and data[-1] not in (0,0x80),"invalid TVM top-up bit padding")
        refs=[count(size) for _ in range(d1)]
        require(all(i<r<cells for r in refs),"invalid or nonforward BOC reference")
        entries.append((descriptors,data,refs))
    require(pos==len(raw),"unexpected BOC trailing bytes")
    used={root}
    pending=[root]
    while pending:
        for i in entries[pending.pop()][2]:
            if i not in used:
                used.add(i)
                pending.append(i)
    require(len(used)==cells,"BOC contains unreferenced cells")
    return entries


def representation_hash(raw):
    entries=parse_cells(raw)
    results={}
    for i in reversed(range(len(entries))):
        ds,data,refs=entries[i]
        depth=0 if not refs else 1+max(results[r][0] for r in refs)
        require(depth<=MAX_DEPTH,"BOC cell depth exceeds allowed bound")
        rep=(ds+data+b"".join(results[r][0].to_bytes(2,"big") for r in refs)
             +b"".join(results[r][1] for r in refs))
        results[i]=depth,hashlib.sha256(rep).digest()
    return results[0][1].hex()
