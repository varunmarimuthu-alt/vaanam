# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Authenticode-sign a Windows PE file (SHA-256, PKCS#7 SignedData), pure Python + cryptography.

    python3 sign_pe.py in.exe out.exe cert.pem key.pem [--name "Vanam Setup"] [--url https://...]

Implements the structures from Microsoft's "Windows Authenticode Portable Executable Signature Format":
SpcIndirectDataContent with SpcPeImageData, signed attributes (contentType, messageDigest, SpcSpOpusInfo,
SpcStatementType), WIN_CERTIFICATE appended at an 8-byte boundary, security directory + PE checksum updated.
No timestamp (needs a time-stamping server)."""
import hashlib
import struct
import sys

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding


# ------------------------------------------------------------------ DER
def _len(n):
    if n < 0x80:
        return bytes([n])
    b = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(b)]) + b


def tlv(tag, content):
    return bytes([tag]) + _len(len(content)) + content


def seq(*parts):
    return tlv(0x30, b"".join(parts))


def set_of(*parts):
    return tlv(0x31, b"".join(sorted(parts)))   # DER: SET OF sorted by encoding


def oid(dotted):
    nums = [int(x) for x in dotted.split(".")]
    out = bytes([40 * nums[0] + nums[1]])
    for n in nums[2:]:
        enc = [n & 0x7F]
        n >>= 7
        while n:
            enc.append(0x80 | (n & 0x7F))
            n >>= 7
        out += bytes(reversed(enc))
    return tlv(0x06, out)


def integer(n):
    b = n.to_bytes((n.bit_length() + 8) // 8 or 1, "big")
    return tlv(0x02, b)


def octets(b):
    return tlv(0x04, b)


def explicit(n, content):
    return tlv(0xA0 | n, content)


def body(der):
    """The content of a DER element, without its tag and length."""
    return der[2:] if der[1] < 0x80 else der[2 + (der[1] & 0x7F):]


NULL = b"\x05\x00"
SHA256 = seq(oid("2.16.840.1.101.3.4.2.1"), NULL)
RSA = seq(oid("1.2.840.113549.1.1.1"), NULL)
SPC_INDIRECT_DATA = "1.3.6.1.4.1.311.2.1.4"
SPC_PE_IMAGE_DATA = "1.3.6.1.4.1.311.2.1.15"
SPC_SP_OPUS_INFO = "1.3.6.1.4.1.311.2.1.12"
SPC_STATEMENT_TYPE = "1.3.6.1.4.1.311.2.1.11"
SPC_INDIVIDUAL = "1.3.6.1.4.1.311.2.1.21"


def bmp(s):
    return s.encode("utf-16-be")


# ------------------------------------------------------------------ PE
class PE:
    def __init__(self, data: bytes):
        self.d = bytearray(data)
        e = struct.unpack_from("<I", self.d, 0x3C)[0]
        assert self.d[e:e + 4] == b"PE\0\0", "not a PE file"
        self.coff = e + 4
        self.nsec = struct.unpack_from("<H", self.d, self.coff + 2)[0]
        opt_size = struct.unpack_from("<H", self.d, self.coff + 16)[0]
        self.opt = self.coff + 20
        magic = struct.unpack_from("<H", self.d, self.opt)[0]
        self.pe32plus = magic == 0x20B
        self.checksum_off = self.opt + 64
        dd = self.opt + (112 if self.pe32plus else 96)
        self.sec_dir_off = dd + 4 * 8
        self.size_of_headers = struct.unpack_from("<I", self.d, self.opt + 60)[0]
        self.sections_off = self.opt + opt_size

    def security_dir(self):
        return struct.unpack_from("<II", self.d, self.sec_dir_off)

    def sections(self):
        out = []
        for i in range(self.nsec):
            o = self.sections_off + 40 * i
            size_raw, ptr_raw = struct.unpack_from("<II", self.d, o + 16)
            if size_raw:
                out.append((ptr_raw, size_raw))
        return sorted(out)

    def authenticode_hash(self):
        """Per the specification: headers (without checksum and security entry), sections in file order,
        then any remaining data up to the certificate table."""
        h = hashlib.sha256()
        d = bytes(self.d)
        h.update(d[:self.checksum_off])
        h.update(d[self.checksum_off + 4:self.sec_dir_off])
        h.update(d[self.sec_dir_off + 8:self.size_of_headers])
        end = self.size_of_headers
        for ptr, size in self.sections():
            h.update(d[ptr:ptr + size])
            end = max(end, ptr + size)
        cert_off, cert_size = self.security_dir()
        stop = cert_off if cert_off else len(d)
        if stop > end:
            h.update(d[end:stop])
        return h.digest()

    def checksum(self):
        d = bytes(self.d)
        if len(d) % 2:
            d += b"\0"
        total = 0
        for (w,) in struct.iter_unpack("<H", d):
            total += w
            total = (total & 0xFFFF) + (total >> 16)
        # the checksum field itself counts as zero
        cs = struct.unpack_from("<I", self.d, self.checksum_off)[0]
        for w in (cs & 0xFFFF, cs >> 16):
            total -= w
            if total < 0:
                total += 0xFFFF
        total = (total & 0xFFFF) + (total >> 16)
        total = (total & 0xFFFF) + (total >> 16)
        return (total + len(self.d)) & 0xFFFFFFFF


def sign(data: bytes, cert_pem: bytes, key_pem: bytes, name="", url=""):
    pe = PE(data)
    if pe.security_dir()[0]:
        raise SystemExit("already signed")
    while len(pe.d) % 8:            # the certificate table starts on an 8-byte boundary
        pe.d.append(0)
    digest = pe.authenticode_hash()

    # SpcIndirectDataContent
    obsolete = tlv(0x80, bmp("<<<Obsolete>>>"))          # SpcString unicode [0] IMPLICIT BMPString
    spc_link = tlv(0xA2, obsolete)                       # SpcLink file [2] EXPLICIT SpcString
    pe_image_data = seq(tlv(0x03, b"\x00"), tlv(0xA0, spc_link))   # flags BIT STRING (empty), file [0]
    indirect = seq(seq(oid(SPC_PE_IMAGE_DATA), pe_image_data), seq(SHA256, octets(digest)))
    # messageDigest covers the content of SpcIndirectDataContent WITHOUT its outer tag and length
    md = hashlib.sha256(body(indirect)).digest()

    opus_parts = b""
    if name:
        opus_parts += explicit(0, tlv(0x80, bmp(name)))
    if url:
        opus_parts += explicit(1, tlv(0x80, url.encode()))
    attrs = [
        seq(oid("1.2.840.113549.1.9.3"), set_of(oid(SPC_INDIRECT_DATA))),
        seq(oid(SPC_SP_OPUS_INFO), set_of(seq(opus_parts))),
        seq(oid(SPC_STATEMENT_TYPE), set_of(seq(oid(SPC_INDIVIDUAL)))),
        seq(oid("1.2.840.113549.1.9.4"), set_of(octets(md))),
    ]
    signed_attrs_set = set_of(*attrs)                    # what gets signed (tag 0x31)
    key = serialization.load_pem_private_key(key_pem, None)
    signature = key.sign(signed_attrs_set, padding.PKCS1v15(), hashes.SHA256())

    cert = x509.load_pem_x509_certificate(cert_pem)
    cert_der = cert.public_bytes(serialization.Encoding.DER)
    issuer = cert.issuer.public_bytes()
    signer_info = seq(
        integer(1),
        seq(issuer, integer(cert.serial_number)),
        SHA256,
        tlv(0xA0, body(signed_attrs_set)),             # [0] IMPLICIT SET OF attributes
        RSA,
        octets(signature),
    )
    signed_data = seq(
        integer(1),
        set_of(SHA256),
        seq(oid(SPC_INDIRECT_DATA), explicit(0, indirect)),
        tlv(0xA0, cert_der),
        set_of(signer_info),
    )
    pkcs7 = seq(oid("1.2.840.113549.1.7.2"), explicit(0, signed_data))

    blob = pkcs7
    while (len(blob) + 8) % 8:
        blob += b"\0"
    win_cert = struct.pack("<IHH", len(blob) + 8, 0x0200, 0x0002) + blob
    cert_off = len(pe.d)
    pe.d += win_cert
    struct.pack_into("<II", pe.d, pe.sec_dir_off, cert_off, len(win_cert))
    struct.pack_into("<I", pe.d, pe.checksum_off, 0)
    struct.pack_into("<I", pe.d, pe.checksum_off, pe.checksum())
    return bytes(pe.d), digest


if __name__ == "__main__":
    a = sys.argv[1:]
    name = a[a.index("--name") + 1] if "--name" in a else ""
    url = a[a.index("--url") + 1] if "--url" in a else ""
    out, dg = sign(open(a[0], "rb").read(), open(a[2], "rb").read(), open(a[3], "rb").read(), name, url)
    open(a[1], "wb").write(out)
    print("signed", a[1], "authenticode sha256", dg.hex())
