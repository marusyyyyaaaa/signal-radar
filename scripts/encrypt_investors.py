"""Encrypt the investor base for the site: AES-GCM, key from the passphrase with PBKDF2-SHA256 (same scheme as Clutch).
Usage: INVESTORS_PASS=... python encrypt_investors.py plain.json   (writes data/investors/meta.json and data.bin)"""
import base64, gzip, json, os, secrets, sys
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "investors")
os.makedirs(OUT, exist_ok=True)
data = json.load(open(sys.argv[1], encoding="utf-8"))
salt, iters = secrets.token_bytes(16), 200000
key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=iters).derive(os.environ["INVESTORS_PASS"].encode())
aes = AESGCM(key)
raw = gzip.compress(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(), 9)
iv = secrets.token_bytes(12)
open(os.path.join(OUT, "data.bin"), "wb").write(iv + aes.encrypt(iv, raw, None))
check = aes.encrypt(b"\0" * 12, b"signal-radar-ok", None)
json.dump({"salt": base64.b64encode(salt).decode(), "iterations": iters, "check": base64.b64encode(check).decode(),
           "total": data.get("total", 0), "built": data.get("built", "")}, open(os.path.join(OUT, "meta.json"), "w"))
print("encrypted", data.get("total"), "investors,", len(raw) // 1024, "KB gz")
