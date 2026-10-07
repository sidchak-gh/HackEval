"""Sign up, log in and "who am I": email + password, two roles."""
from datetime import datetime

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from config.db import db
from controllers.auth import create_access_token, hash_password, normalize_role, verify_password
from middlewares.auth_required import auth_required

router = APIRouter(tags=["Authentication"])
users = db["users"]


class SignupBody(BaseModel):
    name: str
    email: str
    password: str
    role: str = "participant"  # "participant" or "organizer"


class LoginBody(BaseModel):
    email: str
    password: str


def public_user(doc: dict) -> dict:
    name = doc.get("name") or f"{doc.get('firstName', '')} {doc.get('lastName', '')}".strip()
    return {
        "id": str(doc["_id"]),
        "name": name or doc.get("email", ""),
        "email": doc.get("email", ""),
        "role": normalize_role(doc.get("role")),
    }


def session_for(doc: dict) -> dict:
    user = public_user(doc)
    token = create_access_token({"id": user["id"], "username": user["email"], "role": user["role"]})
    return {"access_token": token, "user": user}


@router.post("/signup")
async def signup(body: SignupBody):
    name = body.name.strip()
    email = body.email.strip().lower()
    if not name:
        raise HTTPException(400, "Name is required.")
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(400, "Enter a valid email address.")
    if len(body.password) < 6:
        raise HTTPException(400, "Password must be at least 6 characters.")
    if await users.find_one({"email": email}):
        raise HTTPException(400, "An account with this email already exists.")

    first, _, last = name.partition(" ")
    doc = {
        "name": name,
        "firstName": first,  # team member records use first/last name
        "lastName": last.strip(),
        "email": email,
        "username": email,
        "password": hash_password(body.password),
        "role": normalize_role(body.role),
        "created_at": datetime.utcnow(),
    }
    res = await users.insert_one(doc)
    doc["_id"] = res.inserted_id
    return session_for(doc)


@router.post("/login")
async def login(body: LoginBody):
    email = body.email.strip().lower()
    doc = await users.find_one({"email": email})
    if not doc or not verify_password(body.password, doc.get("password", "")):
        raise HTTPException(401, "Incorrect email or password.")
    role = normalize_role(doc.get("role"))
    if doc.get("role") != role:  # older accounts stored "Organiser"/"Developer"
        await users.update_one({"_id": doc["_id"]}, {"$set": {"role": role}})
    return session_for(doc)


@router.get("/me")
async def me(user=Depends(auth_required)):
    doc = await users.find_one({"_id": ObjectId(user["id"])})
    if not doc:
        raise HTTPException(401, "Account not found.")
    return public_user(doc)
