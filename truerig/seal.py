"""Signed results. Anyone with the public key can tell whether a certificate was changed."""
import base64
import hashlib
import json
import os
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat


def canonical(d):
    return json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def file_hash(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


class Sealer:
    def __init__(self, folder):
        p = Path(folder) / "seal.key"
        if p.exists():
            raw = p.read_bytes()
        else:
            raw = Ed25519PrivateKey.generate().private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
            p.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(raw)
        self.key = Ed25519PrivateKey.from_private_bytes(raw)
        self.public = base64.b64encode(self.key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()

    def seal(self, body):
        return dict(body=body, public_key=self.public, signature=base64.b64encode(self.key.sign(canonical(body))).decode())


def verify(cert, trusted):
    """True only if the signature is right and the key is one we trust."""
    try:
        if cert["public_key"] not in trusted:
            return False
        Ed25519PublicKey.from_public_bytes(base64.b64decode(cert["public_key"])).verify(base64.b64decode(cert["signature"]), canonical(cert["body"]))
        return True
    except (InvalidSignature, KeyError, TypeError, ValueError):
        return False
