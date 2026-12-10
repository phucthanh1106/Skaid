// Submit a prompt and report job status while polling for its answer.
export async function sendPrompt(prompt, conversationId, onStatus, onPartial) {
    const submitted = await fetch(`/api/conversations/${conversationId}/messages`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ prompt: prompt })
    });

    if (!submitted.ok) {
        throw new Error(`Could not submit prompt: HTTP ${submitted.status}`);
    }

    // Wait up to six minutes after receiving the job ID.
    const job = await submitted.json();
    const jobId = job.job_id;
    const deadline = Date.now() + 360000;

    while (Date.now() < deadline) {
        const response = await fetch(`/api/messages/${encodeURIComponent(jobId)}`);

        // Display the backend's failure explanation when one is available.
        if (!response.ok) {
            const error = await response.json().catch(() => ({}));
            throw new Error(error.detail || `Could not retrieve job: HTTP ${response.status}`);
        }

        // Accept both the backend's "Finished" and RQ's lowercase statuses.
        const result = await response.json();
        const status = result.status.toLowerCase();
        onStatus(status);

        // Give React the complete answer received so far.
        if (typeof result.answer === "string") {
            onPartial(result.answer);
        }

        // Return text rather than the entire result object to the chat.
        if (status === "finished") {
            return result.answer;
        }

        // Also handle failures if the API returns them as status objects.
        if (["failed", "stopped", "canceled"].includes(status)) {
            throw new Error(result.error || `Job ${status}.`);
        }

        // Pause between status requests without blocking the browser.
        await new Promise(resolve => setTimeout(resolve, 1000));
    }

    // Stop waiting without canceling the worker's job.
    throw new Error(`Timed out waiting for job ${jobId}.`);
}

// Load the authenticated user's saved conversations.
export async function getConversations() {
    const response = await fetch("/api/conversations");
    if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        throw new Error(error.detail || "Could not load conversations.");
    }
    return response.json();
}

// Create a conversation; the backend determines its owner.
export async function createConversation(title) {
    const response = await fetch("/api/conversations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: title })
    });
    if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        throw new Error(error.detail || "Could not create a conversation.");
    }
    return response.json();
}

// Load all saved messages belonging to a conversation.
export async function getMessages(conversationId) {
    const response = await fetch(`/api/conversations/${conversationId}/messages`);

    // Report the backend's error if the request fails.
    if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        throw new Error(error.detail || "Could not load messages.");
    }

    // Map saved database fields to the names used by the chat UI.
    const messages = await response.json();
    return messages.map(message => ({ ...message, timestamp: message.created_at, elapsedSeconds: message.response_time_seconds }));
}
