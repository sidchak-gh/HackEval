"""
MongoDB connection, configured from backend/.env.

Set ONE of:
    MONGODB_URI   full connection string, e.g.
                  mongodb+srv://user:pass@cluster0.xxxxx.mongodb.net/   (Atlas)
                  mongodb://localhost:27017                             (local)
or:
    MONGODB_USERNAME + MONGODB_PASSWORD + MONGODB_HOST
                  (MONGODB_HOST is the Atlas host, e.g. cluster0.xxxxx.mongodb.net)

MONGODB_DB is the database name (default: hackeval).
"""
import os
from urllib.parse import quote_plus

from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient

load_dotenv()


def get_mongo_uri() -> str:
    uri = os.getenv("MONGODB_URI")
    if uri:
        return uri

    username = os.getenv("MONGODB_USERNAME")
    password = os.getenv("MONGODB_PASSWORD")
    host = os.getenv("MONGODB_HOST")
    if username and password and host:
        return (
            f"mongodb+srv://{quote_plus(username)}:{quote_plus(password)}@{host}/"
            "?retryWrites=true&w=majority"
        )

    raise RuntimeError(
        "MongoDB is not configured: set MONGODB_URI in backend/.env "
        "(or MONGODB_USERNAME, MONGODB_PASSWORD and MONGODB_HOST)"
    )


MONGO_URI = get_mongo_uri()
DB_Name = os.getenv("MONGODB_DB", "hackeval")

client = AsyncIOMotorClient(MONGO_URI)
db = client[DB_Name]
