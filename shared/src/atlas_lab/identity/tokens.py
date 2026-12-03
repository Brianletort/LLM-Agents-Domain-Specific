"""Short-lived lab tokens.

This issuer is enough to show audience, signature, expiry, and scope checks.
It is not an OAuth authorization server and it is not a production identity design.
Private keys are generated under the state root and are not committed.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from atlas_lab.errors import TokenRejected

ISSUER = "atlas-lab-issuer"
AUD_MCP = "atlas-mcp"
AUD_SERVICES = "atlas-services"
AUD_EVENTS = "atlas-events"


def key_dir(state_root: Path) -> Path:
    return state_root / "keys"


def ensure_keys(state_root: Path) -> tuple[str, str]:
    folder = key_dir(state_root)
    folder.mkdir(parents=True, exist_ok=True)
    private_path = folder / "lab-private.pem"
    public_path = folder / "lab-public.pem"
    if not private_path.exists():
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        private_path.write_bytes(
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )
        public_path.write_bytes(
            key.public_key().public_bytes(
                serialization.Encoding.PEM,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
        )
    return private_path.read_text(encoding="utf-8"), public_path.read_text(encoding="utf-8")


def mint_token(
    state_root: Path,
    *,
    subject: str,
    audience: str,
    scopes: list[str],
    tenant: str = "atlas-lab",
    ttl_seconds: int = 900,
    expires_at: datetime | None = None,
) -> str:
    private, _public = ensure_keys(state_root)
    now = datetime.now(timezone.utc)
    exp = expires_at or (now + timedelta(seconds=ttl_seconds))
    payload = {
        "iss": ISSUER,
        "sub": subject,
        "aud": audience,
        "tenant": tenant,
        "scope": " ".join(scopes),
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    return jwt.encode(payload, private, algorithm="RS256")


def decode_token(state_root: Path, token: str, *, audience: str) -> dict:
    _private, public = ensure_keys(state_root)
    if not token:
        raise TokenRejected("missing_token")
    try:
        claims = jwt.decode(
            token,
            public,
            algorithms=["RS256"],
            audience=audience,
            issuer=ISSUER,
        )
    except jwt.ExpiredSignatureError as exc:
        raise TokenRejected("expired") from exc
    except jwt.InvalidAudienceError as exc:
        raise TokenRejected("wrong_audience") from exc
    except jwt.InvalidIssuerError as exc:
        raise TokenRejected("wrong_issuer") from exc
    except jwt.InvalidSignatureError as exc:
        raise TokenRejected("bad_signature") from exc
    except jwt.PyJWTError as exc:
        raise TokenRejected("invalid_token") from exc
    claims["scopes"] = [item for item in str(claims.get("scope", "")).split() if item]
    return claims


def require_scope(claims: dict, scope: str) -> None:
    if scope not in claims.get("scopes", []):
        raise TokenRejected("insufficient_scope")


def exchange_for_service(state_root: Path, mcp_claims: dict) -> str:
    """Mint a downstream token. The MCP token is not forwarded.

    A broad service account is not used. The new token keeps the caller's
    subject and scopes and carries the service audience only.
    """
    return mint_token(
        state_root,
        subject=mcp_claims["sub"],
        audience=AUD_SERVICES,
        scopes=list(mcp_claims.get("scopes", [])),
        tenant=mcp_claims.get("tenant", "atlas-lab"),
    )
