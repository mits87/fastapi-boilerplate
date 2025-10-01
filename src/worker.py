import asyncio
import inspect
import os
import json
from redis.asyncio import Redis
from src.utils import ensure_awaitable, job_key

REDIS_URL = os.getenv("REDIS_URL", "")
REDIS_PROCESS_CHANNEL = os.getenv("REDIS_PROCESS_CHANNEL", "process_jobs")

async def long_running_job(file_path: str) -> str:
    print(f"⏳ Processing file: {file_path}")
    await asyncio.sleep(10)  # simulate long job
    return f"✅ Processed {os.path.basename(file_path)}"

async def handle_message(redis: Redis, message):
    try:
        data = json.loads(message["data"])
        job_id = data["job_id"]
        file_path = data["file_path"]

        key = job_key(job_id)

        await ensure_awaitable(redis.hset(key, mapping={"status": "processing"}))

        result = await long_running_job(file_path)

        await ensure_awaitable(redis.hset(key, mapping={
            "status": "done",
            "result": result
        }))

        try:
            if os.path.exists(file_path):
                os.remove(file_path)
                print(f"🧹 Deleted temp file: {file_path}")
        except Exception as cleanup_err:
            print(f"⚠️ Failed to delete temp file {file_path}: {cleanup_err}")

        print(f"✅ Job {job_id} completed")

    except Exception as e:
        print(f"❌ Worker error: {e}")

async def main():
    redis = Redis.from_url(REDIS_URL, encoding="utf-8", decode_responses=True)
    pubsub = redis.pubsub()
    await ensure_awaitable(pubsub.subscribe(REDIS_PROCESS_CHANNEL))

    print(f"👂 Listening for jobs on channel '{REDIS_PROCESS_CHANNEL}'...")

    async for message in pubsub.listen():
        if message["type"] == "message":
            await handle_message(redis, message)

if __name__ == "__main__":
    asyncio.run(main())
