#!/usr/bin/env python3
import base64, json, os, subprocess, sys, time, uuid, tempfile

CLIENT_ID = os.environ.get("FAPI_CLIENT_ID", "YOUR_CLIENT_ID")
KID = "pqc-key-1"

def b64url_encode(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode("ascii").rstrip("=")

def openssl_sign_raw(message: bytes, privkey_path: str) -> bytes:
    with tempfile.NamedTemporaryFile(delete=False) as f_msg:
        f_msg.write(message); msg_path = f_msg.name
    with tempfile.NamedTemporaryFile(delete=False) as f_sig:
        sig_path = f_sig.name
    try:
        cmd = ["openssl","pkeyutl","-sign","-inkey",privkey_path,"-rawin","-in",msg_path,"-out",sig_path]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip() or r.stdout.strip() or "OpenSSL sign failed")
        return open(sig_path,"rb").read()
    finally:
        for p in (msg_path, sig_path):
            try: os.unlink(p)
            except OSError: pass

def make_client_assertion(aud: str, alg: str, privkey: str) -> str:
    now = int(time.time())
    header = {"typ":"JWT","alg":alg,"kid":KID}
    payload = {"iss":CLIENT_ID,"sub":CLIENT_ID,"aud":aud,"iat":now,"exp":now+300,"jti":str(uuid.uuid4())}
    h = b64url_encode(json.dumps(header,separators=(",",":")).encode())
    p = b64url_encode(json.dumps(payload,separators=(",",":")).encode())
    signing_input = (h + "." + p).encode("ascii")
    sig = openssl_sign_raw(signing_input, privkey)
    s = b64url_encode(sig)
    return h+"."+p+"."+s

# Usage: ./make_assertion_pqc.py token <aud_url> <ALG> <PRIVKEY>
if __name__ == "__main__":
    if len(sys.argv) != 5:
        print("Usage: make_assertion_pqc.py token <aud_url> <ALG> <PRIVKEY>", file=sys.stderr)
        sys.exit(2)
    aud = sys.argv[2]
    alg = sys.argv[3]
    privkey = sys.argv[4]
    print(make_client_assertion(aud, alg, privkey))
