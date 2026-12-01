from fastapi import APIRouter, Depends, HTTPException
from rq.exceptions import NoSuchJobError
from app.services.auth import get_current_user_id
from app.jobs import get_answer

# Group the message endpoints under their shared URL prefix.
message_router = APIRouter(prefix="/api/messages")

# Require login and return only jobs belonging to the current user.
@message_router.get("/{job_id}")
def get_response(job_id: str, user_id: str = Depends(get_current_user_id)):
    try:
        return get_answer(job_id, user_id)
    except (NoSuchJobError, PermissionError):
        # Use the same response for missing jobs and another user's jobs.
        raise HTTPException(status_code=404, detail="Job not found or expired.")
    except RuntimeError as error:
        raise HTTPException(status_code=500, detail=str(error))