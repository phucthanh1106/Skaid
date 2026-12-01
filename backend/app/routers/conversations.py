from datetime import timezone
from fastapi import APIRouter, Depends, HTTPException
from app.services.auth import get_current_user_id
from app.services.database import get_database
from app.jobs import submit_prompt

# Group conversation endpoints under one URL prefix.
conversation_router = APIRouter(prefix="/api/conversations")


# Create a conversation owned by the authenticated user.
@conversation_router.post("", status_code=201)
def create_conversation(payload: dict, user_id: str = Depends(get_current_user_id), database=Depends(get_database)):
    # Use a default title when the request does not provide one.
    title = payload.get("title", "New conversation")

    # Reject invalid titles before writing to MySQL.
    if not isinstance(title, str) or not title.strip() or len(title.strip()) > 255:
        raise HTTPException(status_code=400, detail="Title must contain 1 to 255 characters.")

    title = title.strip()
    cursor = database.cursor()

    try:
        # Take ownership from the verified login, never from the request body.
        cursor.execute("INSERT INTO conversations (user_id, title) VALUES (%s, %s)", (user_id, title))
        conversation_id = cursor.lastrowid
        database.commit()
    except Exception:
        # Undo the transaction if saving fails.
        database.rollback()
        raise
    finally:
        cursor.close()

    return {"id": conversation_id, "title": title}


# List only conversations belonging to the authenticated user.
@conversation_router.get("")
def list_conversations(user_id: str = Depends(get_current_user_id), database=Depends(get_database)):
    cursor = database.cursor(dictionary=True)

    try:
        # Return the newest conversations first.
        cursor.execute("SELECT id, title, created_at FROM conversations WHERE user_id = %s ORDER BY id DESC", (user_id,))
        conversations = cursor.fetchall()
    finally:
        cursor.close()

    return conversations


# Return saved messages only if the current user owns the conversation.
@conversation_router.get("/{conversation_id}/messages")
def get_messages(conversation_id: int, user_id: str = Depends(get_current_user_id), database=Depends(get_database)):
    cursor = database.cursor(dictionary=True)

    try:
        # Verify ownership before reading any messages.
        cursor.execute("SELECT id FROM conversations WHERE id = %s AND user_id = %s", (conversation_id, user_id))
        conversation = cursor.fetchone()

        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found.")

        # Read timestamps in UTC and include the saved response duration.
        cursor.execute("SET time_zone = '+00:00'")
        cursor.execute("SELECT id, role, content, created_at, response_time_seconds FROM messages WHERE conversation_id = %s ORDER BY id ASC", (conversation_id,))
        messages = cursor.fetchall()

        # Include the timezone so browsers display the correct local time.
        for message in messages:
            message["created_at"] = message["created_at"].replace(tzinfo=timezone.utc).isoformat()
        return messages
    finally:
        # Release the cursor; get_database handles closing the connection.
        cursor.close()


# Save a user message and queue an answer for this conversation.
@conversation_router.post("/{conversation_id}/messages", status_code=202)
def send_prompt(conversation_id: int, payload: dict, user_id: str = Depends(get_current_user_id), database=Depends(get_database)):
    # Reject empty or invalid prompts.
    prompt = payload.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise HTTPException(status_code=400, detail="A non-empty prompt is required.")

    prompt = prompt.strip()
    cursor = database.cursor()

    try:
        # Verify ownership before saving a message or creating a job.
        cursor.execute("SELECT id FROM conversations WHERE id = %s AND user_id = %s", (conversation_id, user_id))
        conversation = cursor.fetchone()

        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found.")

        # Save the user's original question, not the expanded RAG prompt.
        cursor.execute("INSERT INTO messages (conversation_id, role, content) VALUES (%s, %s, %s)", (conversation_id, "user", prompt))
        database.commit()
    except Exception:
        # Undo incomplete database changes.
        database.rollback()
        raise
    finally:
        cursor.close()

    # Attach the conversation ID before the worker can receive the job.
    job = submit_prompt(prompt, user_id, conversation_id)
    return {"job_id": job.id}
