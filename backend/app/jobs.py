from rq.job import Job
from app.services.queue_connection import redis_server, toLLM
from app.rag.retrieve import retrieve_pages
from app.rag.generate import build_rag_prompt


# Retrieve evidence, build the prompt, and queue generation.
def submit_prompt(prompt, user_id, conversation_id):
    results = retrieve_pages(prompt)
    rag_prompt = build_rag_prompt(prompt, results)

    # Preserve ownership and store metadata
    metadata = {"user_id": user_id, "conversation_id": conversation_id}
    return toLLM.enqueue("tasks.process_prompt", rag_prompt, meta=metadata, job_timeout=360)


# Check ownership before reading either the answer or the job status.
def get_answer(job_id, user_id):
    job = Job.fetch(job_id, connection=redis_server)

    if job.meta.get("user_id") != user_id:
        raise PermissionError("This job belongs to another user.")

    # Read status before answer keys to handle concurrent completion (race condition)
    # This is to handle the case when we the full answer (not partial) is None but right after that the job status is finished => return ({"status": "finished", "answer": None})
    job_status = job.get_status(refresh=True)

    # Return a cached answer only after verifying ownership.
    answer = redis_server.get(f"response:{job_id}")
    if answer is not None:
        return {"status": "finished", "answer": answer.decode("utf-8")}

    # Preserve the existing handling of pending and failed jobs.
    if job_status in ("failed", "stopped", "canceled"): 
        raise RuntimeError("Job ended without an answer. Check the worker logs.")

    # Partial text can exist while the job remains started.
    partial = redis_server.get(f"partial:{job_id}")
    if partial is not None:
        return {"status": job_status, "answer": partial.decode("utf-8")}

    return {"status": job_status, "answer": None}
