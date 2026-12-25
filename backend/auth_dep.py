from fastapi import HTTPException, Header
import os, time, jwt

SECRET = os.getenv("SECRET_KEY", "dev-secret-please-change")
SWIMMER_TOKEN_TTL = 86400 * 30
PREVIEW_TOKEN_TTL = 3600 * 2


def _decode(authorization: str) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Not authenticated")
    token = authorization.split(" ", 1)[1]
    try:
        return jwt.decode(token, SECRET, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Session expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")


def verify_token(authorization: str = Header(None)):
    """The coach side. A token with no role is a coach's from before roles existed."""
    claims = _decode(authorization)
    if claims.get("role", "coach") != "coach":
        raise HTTPException(status_code=403, detail="This sign-in isn't for the coach side")


def swimmer_token(swimmer_id: int, access_id: int) -> str:
    now = int(time.time())
    return jwt.encode(
        {"role": "swimmer", "swimmer_id": swimmer_id, "access_id": access_id, "iat": now, "exp": now + SWIMMER_TOKEN_TTL},
        SECRET,
        algorithm="HS256",
    )


def preview_token(swimmer_id: int) -> str:
    """The coach looking at one swimmer's side, read-only, for a couple of hours."""
    now = int(time.time())
    return jwt.encode(
        {"role": "swimmer", "swimmer_id": swimmer_id, "preview": True, "iat": now, "exp": now + PREVIEW_TOKEN_TTL},
        SECRET,
        algorithm="HS256",
    )


def land_coach_token(land_coach_id: int, invite_hash: str) -> str:
    """Tied to the link it was signed in with, so a new link signs the old one out."""
    now = int(time.time())
    return jwt.encode(
        {"role": "land_coach", "land_coach_id": land_coach_id, "link": invite_hash[:16], "iat": now, "exp": now + SWIMMER_TOKEN_TTL},
        SECRET,
        algorithm="HS256",
    )


def land_coach_claims(authorization: str = Header(None)) -> dict:
    """The land coach side. Nobody else's token gets in; the row is checked by the caller."""
    claims = _decode(authorization)
    if claims.get("role") != "land_coach" or not claims.get("land_coach_id"):
        raise HTTPException(status_code=401, detail="Sign in with your land coach link")
    return claims


def swimmer_claims(authorization: str = Header(None)) -> dict:
    """The swimmer side. Only a swimmer's token (or the coach's preview of one) gets in;
    the access row is checked by the caller."""
    claims = _decode(authorization)
    if claims.get("role") != "swimmer" or not claims.get("swimmer_id") or not (claims.get("access_id") or claims.get("preview")):
        raise HTTPException(status_code=401, detail="Sign in with your swimmer link")
    return claims
