from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from controllers.auth import decode_access_token, normalize_role

security = HTTPBearer(auto_error=False)


async def auth_required(credentials: HTTPAuthorizationCredentials | None = Depends(security)):
    if not credentials:
        raise HTTPException(401, "Not logged in.")
    payload = decode_access_token(credentials.credentials)
    if not payload or not payload.get("id"):
        raise HTTPException(401, "Session expired. Please log in again.")
    return {
        "id": payload["id"],
        "username": payload.get("username"),
        "role": normalize_role(payload.get("role")),
    }


async def organizer_required(user=Depends(auth_required)):
    if user["role"] != "organizer":
        raise HTTPException(403, "Only organizers can do this.")
    return user


async def participant_required(user=Depends(auth_required)):
    if user["role"] != "participant":
        raise HTTPException(403, "Only participants can do this.")
    return user


# Older modules import this name.
get_user = auth_required
