# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Independent check of an Authenticode signature written by sign_pe.py (parsing with asn1crypto-free code)."""
import hashlib, struct, sys
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding

d = open(sys.argv[1], "rb").read()
e = struct.unpack_from("<I", d, 0x3C)[0]
opt = e + 24
assert struct.unpack_from("<H", d, opt)[0] == 0x20B
cs_off, sec = opt + 64, opt + 112 + 32
off, size = struct.unpack_from("<II", d, sec)
assert off + size == len(d) and off % 8 == 0, (off, size, len(d))
length, rev, typ = struct.unpack_from("<IHH", d, off)
assert (length, rev, typ) == (size, 0x200, 2)
# 1) simple sequential hash (osslsigncode style) - must equal the digest inside the signature
h = hashlib.sha256(d[:cs_off] + d[cs_off + 4:sec] + d[sec + 8:off]).digest()

def parse(b, i=0):
    tag = b[i]; l = b[i + 1]; j = i + 2
    if l & 0x80:
        n = l & 0x7F; l = int.from_bytes(b[j:j + n], "big"); j += n
    return tag, j, j + l   # tag, content start, end

def children(b, s, e):
    out = []
    while s < e:
        t, cs, ce = parse(b, s); out.append((t, s, cs, ce)); s = ce
    return out

p7 = d[off + 8:off + size]
t, cs, ce = parse(p7)                       # ContentInfo
ci = children(p7, cs, ce)
_, _, s0, e0 = ci[1]                        # [0]
t, cs, ce = parse(p7, s0)                   # SignedData
sd = children(p7, cs, ce)
eci = children(p7, sd[2][2], sd[2][3])      # encapContentInfo
_, s1, cs1, ce1 = eci[1]
ind_t, ind_cs, ind_ce = parse(p7, cs1)      # SpcIndirectDataContent
ind = children(p7, ind_cs, ind_ce)
dig = children(p7, ind[1][2], ind[1][3])
embedded = p7[dig[1][2]:dig[1][3]]
assert embedded == h, "Authenticode digest mismatch"
cert_der = p7[sd[3][2]:sd[3][3]]
cert = x509.load_der_x509_certificate(cert_der)
si = children(p7, sd[4][2], sd[4][3])[0]
sic = children(p7, si[2], si[3])
attrs_tlv = p7[sic[3][1]:sic[3][3]]
signed = b"\x31" + attrs_tlv[1:]           # [0] IMPLICIT -> SET for signature check
sig = p7[sic[5][2]:sic[5][3]]
cert.public_key().verify(sig, signed, padding.PKCS1v15(), hashes.SHA256())
md_ok = hashlib.sha256(p7[ind_cs:ind_ce]).digest() in attrs_tlv
assert md_ok, "messageDigest attribute mismatch"
# 2) PE checksum, classic algorithm
buf = bytearray(d); struct.pack_into("<I", buf, cs_off, 0)
s = 0
for (w,) in struct.iter_unpack("<H", bytes(buf) + (b"\0" if len(buf) % 2 else b"")):
    s += w; s = (s & 0xFFFF) + (s >> 16)
s = (s & 0xFFFF) + (s >> 16)
assert (s + len(d)) & 0xFFFFFFFF == struct.unpack_from("<I", d, cs_off)[0], "PE checksum wrong"
print("OK: Authenticode digest, signature over attributes, messageDigest and PE checksum all verify;",
      "signer:", cert.subject.rfc4514_string())
