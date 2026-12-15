import jwt
import time
import uuid
import sys
import os

CLIENT_ID = os.environ.get("FAPI_CLIENT_ID", "YOUR_CLIENT_ID")
KID = "fapi-client-key1"

# Decide audience based on first argument:
#   par  -> PAR endpoint
#   token -> Token endpoint
mode = sys.argv[1] if len(sys.argv) > 1 else "par"

if mode == "par":
    AUD = "https://localhost:8443/api/par"
elif mode == "token":
    AUD = "https://localhost:8443/api/token"
else:
    raise SystemExit("Usage: make_assertion.py [par|token]")

with open(os.path.join(os.path.dirname(__file__), "certs", "classical", "fapi-client-ec256.key"), "r") as f:
    private_key_pem = f.read()

now = int(time.time())

claims = {
    "iss": CLIENT_ID,
    "sub": CLIENT_ID,
    "aud": AUD,
    "jti": str(uuid.uuid4()),
    "iat": now,
    "exp": now + 600
}

headers = {
    "alg": "ES256",
    "kid": KID,
    "typ": "JWT"
}

assertion = jwt.encode(
    claims,
    private_key_pem,
    algorithm="ES256",
    headers=headers
)

print(assertion)
