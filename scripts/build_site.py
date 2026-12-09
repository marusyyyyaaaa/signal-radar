"""Build the public showcase: site code + data encrypted with SITE_KEY.
Clutch and investors data are already encrypted and are copied as they are."""
import base64, gzip, json, os, pathlib, shutil, sys
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "_site")
KEY = os.environ.get("SITE_KEY", "").strip()
if not KEY:
    sys.exit("SITE_KEY is not set")
ITER = 150_000
RAW_DIRS = ("data/clutch/", "data/investors/")

if OUT.exists():
    shutil.rmtree(OUT)
OUT.mkdir(parents=True)
for p in ROOT.iterdir():
    if p.is_file() and p.suffix in (".html", ".js", ".css", ".svg", ".png", ".ico", ".webmanifest"):
        shutil.copy2(p, OUT / p.name)
for sub in ("assets", "img"):
    if (ROOT / sub).is_dir():
        shutil.copytree(ROOT / sub, OUT / sub)

bundle = {}
for p in sorted((ROOT / "data").rglob("*")):
    rel = p.relative_to(ROOT).as_posix()
    if not p.is_file():
        continue
    if rel.startswith(RAW_DIRS):
        (OUT / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, OUT / rel)
    elif p.suffix == ".json":
        bundle[rel] = p.read_text(encoding="utf-8")

salt = os.urandom(16)
key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITER).derive(KEY.encode())
iv = os.urandom(12)
blob = gzip.compress(json.dumps(bundle, ensure_ascii=False).encode(), 9)
(OUT / "data").mkdir(exist_ok=True)
(OUT / "data/bundle.bin").write_bytes(iv + AESGCM(key).encrypt(iv, blob, None))
(OUT / "data/bundle.json").write_text(json.dumps({"salt": base64.b64encode(salt).decode(), "iterations": ITER, "files": len(bundle)}))
(OUT / ".nojekyll").write_text("")
(OUT / "robots.txt").write_text("User-agent: *\nDisallow: /\n")
print(f"site built: {len(bundle)} data files encrypted, {sum(1 for _ in OUT.rglob('*'))} paths")
