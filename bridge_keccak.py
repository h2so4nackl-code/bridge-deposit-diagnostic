"""Keccak-256 for short public ABI signatures (Ethereum padding, not SHA3)."""
MASK=(1<<64)-1
RC=(0x1,0x8082,0x800000000000808a,0x8000000080008000,0x808b,0x80000001,
    0x8000000080008081,0x8000000000008009,0x8a,0x88,0x80008009,0x8000000a,
    0x8000808b,0x800000000000008b,0x8000000000008089,0x8000000000008003,
    0x8000000000008002,0x8000000000000080,0x800a,0x800000008000000a,
    0x8000000080008081,0x8000000000008080,0x80000001,0x8000000080008008)
ROT=((0,36,3,41,18),(1,44,10,45,2),(62,6,43,15,61),(28,55,25,21,56),(27,20,39,8,14))


def rol(x,n):
    return ((x<<n)|(x>>(64-n)))&MASK


def keccak256(data):
    rate=136
    buf=bytearray(data)
    buf.append(1)
    buf.extend(bytes(-len(buf)%rate))
    buf[-1]|=0x80
    a=[0]*25
    for p in range(0,len(buf),rate):
        for i in range(rate//8):
            a[i]^=int.from_bytes(buf[p+8*i:p+8*i+8],"little")
        for rc in RC:
            c=[a[x]^a[x+5]^a[x+10]^a[x+15]^a[x+20] for x in range(5)]
            d=[c[(x-1)%5]^rol(c[(x+1)%5],1) for x in range(5)]
            b=[0]*25
            for y in range(5):
                for x in range(5):
                    b[y+5*((2*x+3*y)%5)]=rol(a[x+5*y]^d[x],ROT[x][y])
            for y in range(5):
                for x in range(5):
                    a[x+5*y]=b[x+5*y]^((~b[(x+1)%5+5*y])&b[(x+2)%5+5*y])
            a[0]^=rc
    return b"".join(v.to_bytes(8,"little") for v in a[:4])


def selector(signature):
    return "0x"+keccak256(signature.encode("ascii"))[:4].hex()
