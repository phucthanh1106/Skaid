from socket import gethostname
from rq import get_current_job
import json
from urllib.request import Request, urlopen
import os
import mysql.connector
from datetime import datetime, timezone

MODEL = os.getenv("MODEL")

# Save one completed assistant message in its conversation.
def save_answer(conversation_id, job_id, answer, response_time_seconds):
    # Open the database connection only when the answer is ready.
    connection = mysql.connector.connect(host=os.environ["MYSQL_HOST"], port=int(os.getenv("MYSQL_PORT", "3306")), user=os.environ["MYSQL_USER"], password=os.environ["MYSQL_PASSWORD"], database=os.environ["MYSQL_DATABASE"], charset="utf8mb4", time_zone="+00:00")
    cursor = connection.cursor()

    try:
        # Link the answer to both its conversation and its processing job.
        cursor.execute("INSERT INTO messages (conversation_id, role, content, job_id, response_time_seconds) VALUES (%s, %s, %s, %s, %s)", (conversation_id, "assistant", answer, job_id, response_time_seconds))
        connection.commit()
    except Exception:
        # Do not leave an incomplete database transaction.
        connection.rollback()
        raise
    finally:
        # Release database resources after this operation.
        cursor.close()
        connection.close()

# Process a prompt; later this function will call the LLM.
def process_prompt(prompt):
    # Build the same request body that worked with curl.
    payload = {
        "model": "qwen2.5:1.5b",
        "prompt": prompt,
        "stream": True,
        "options": {
            "temperature": 0.1,
            "num_predict": 200,
            "num_thread": 4
        }
    }

    # Convert the Python dictionary into JSON bytes for HTTP.
    request = Request("http://localhost:11434/api/generate", data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")

    # Get the current job and current conversation
    job = get_current_job()

    conversation_id = job.meta.get("conversation_id")
    if conversation_id is None:
        raise RuntimeError("This job has no conversation_id.")

    # Intialize the partial answer (streaming)
    r = job.connection
    partial_key = f"partial:{job.id}"
    r.set(partial_key, "", ex=3600)

    # Accumulate the answer while retaining the final timing information.
    answer = ""
    data = None

    with urlopen(request, timeout=300) as ollama_stream:
        # Ollama sends one JSON object per line.
        for line in ollama_stream:
            chunk = json.loads(line.decode("utf-8"))

            # Treat an error inside the stream as a failed job.
            if "error" in chunk:
                raise RuntimeError(chunk["error"])

            # Save the complete text received so far.
            text = chunk.get("response", "")
            if text:
                answer += text
                r.set(partial_key, answer, ex=3600)

            # The final chunk contains completion and timing information.
            if chunk.get("done"):
                data = chunk
                break

    # Do not report success if the connection ended prematurely.
    if data is None:
        raise RuntimeError("Ollama stream ended before completion.")

    #--------------START BENCHMARK--------------
    # Convert Ollama's timing measurements into seconds.
    load_seconds = data["load_duration"] / 1_000_000_000
    prompt_seconds = data["prompt_eval_duration"] / 1_000_000_000
    generation_seconds = data["eval_duration"] / 1_000_000_000

    # Count the input and generated tokens.
    input_tokens = data["prompt_eval_count"]
    output_tokens = data["eval_count"]
    speed = output_tokens / generation_seconds

    # Show which stage consumed the time for this job.
    print(f"Job: {job.id}", flush=True)
    print(f"Load: {load_seconds:.2f}s", flush=True)
    print(f"Prompt: {input_tokens} tokens, {prompt_seconds:.2f}s", flush=True)
    print(f"Generation: {output_tokens} tokens, {generation_seconds:.2f}s", flush=True)
    print(f"Generation speed: {speed:.2f} tokens/s", flush=True)

    # Report reused prompt tokens when this Ollama version provides them.
    if "prompt_eval_cached_count" in data:
        print(f"Cached prompt tokens: {data['prompt_eval_cached_count']}", flush=True)
    #--------------END BENCHMARK--------------

    # Include queue waiting and generation time in the saved response duration.
    response_time_seconds = (datetime.now(timezone.utc) - job.enqueued_at).total_seconds()

    # Persist the answer before telling the frontend it is complete.
    save_answer(conversation_id, job.id, answer, response_time_seconds)

    # Publish the final answer and remove the temporary partial text.
    r.set(f"response:{job.id}", answer, ex=3600)
    r.delete(partial_key)

    return answer
