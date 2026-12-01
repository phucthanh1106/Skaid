import React, { useEffect, useRef, useState } from "react";
import { sendPrompt, getConversations, createConversation } from "./api.js";

// Format elapsed seconds as minutes and seconds.
function formatDuration(seconds) {
    return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

// Display the conversation and send one prompt at a time.
export default function App() {
    const [messages, setMessages] = useState([]);
    const [prompt, setPrompt] = useState("");
    const [waiting, setWaiting] = useState(false);
    const [error, setError] = useState("");
    const [jobStatus, setJobStatus] = useState("submitting");
    const [elapsedSeconds, setElapsedSeconds] = useState(0);
    const [partialAnswer, setPartialAnswer] = useState(""); // Hold the growing answer until it becomes a completed message.
    // Store sidebar data and keep this tab's messages separate by conversation.
    const [conversations, setConversations] = useState([]);
    const [selectedConversationId, setSelectedConversationId] = useState(null);
    const [newTitle, setNewTitle] = useState("");
    const [loadingConversations, setLoadingConversations] = useState(true);
    const [creatingConversation, setCreatingConversation] = useState(false);
    const [conversationError, setConversationError] = useState("");
    const sessionMessages = useRef({});
    const selectedConversation = conversations.find(item => item.id === selectedConversationId);
    const conversation = useRef(null);
    const requestStartedAt = useRef(0);

    // Describe the worker state without claiming generation has already started.
    const statusLabels = {
        submitting: "Sending prompt…",
        queued: "Waiting for a worker…",
        started: "Skaid is working…",
        deferred: "Waiting for a dependency…",
        scheduled: "Waiting for scheduled execution…",
        finished: "Answer ready."
    };

    // Load sidebar titles once the authenticated chat is mounted.
    useEffect(() => {
        loadConversations();
    }, []);

    // Retrieve only conversation metadata; saved message history is a later step.
    async function loadConversations() {
        setLoadingConversations(true);
        setConversationError("");
        try {
            const items = await getConversations();
            setConversations(items);
            if (items.length > 0) {
                setSelectedConversationId(current => current ?? items[0].id);
            }
        } catch (error) {
            setConversationError(error.message);
        } finally {
            setLoadingConversations(false);
        }
    }

    // Preserve this tab's messages before opening another conversation.
    function selectConversation(item) {
        if (waiting || item.id === selectedConversationId) return;
        if (selectedConversationId !== null) {
            sessionMessages.current[selectedConversationId] = messages;
        }
        setSelectedConversationId(item.id);
        setMessages(sessionMessages.current[item.id] || []);
        setPrompt("");
        setPartialAnswer("");
        setError("");
        setElapsedSeconds(0);
    }

    // Save a new conversation through the existing API and select it.
    async function handleCreateConversation(event) {
        event.preventDefault();
        if (waiting || loadingConversations || creatingConversation) return;
        setCreatingConversation(true);
        setConversationError("");
        try {
            const item = await createConversation(newTitle.trim() || "New conversation");
            setConversations(current => [item, ...current]);
            selectConversation(item);
            setNewTitle("");
        } catch (error) {
            setConversationError(error.message);
        } finally {
            setCreatingConversation(false);
        }
    }

    // Update elapsed waiting time once per second and clean up after completion.
    useEffect(() => {
        if (!waiting) return;
        const timer = setInterval(() => {
            setElapsedSeconds(Math.floor((performance.now() - requestStartedAt.current) / 1000));
        }, 1000);
        return () => clearInterval(timer);
    }, [waiting]);

    // Keep the newest message visible as the conversation grows.
    useEffect(() => {
        conversation.current.scrollTop = conversation.current.scrollHeight;
    }, [messages, waiting, error, partialAnswer]);

    // Add the user's message, then wait for the API helper's answer.
    async function handleSubmit(event) {
        event.preventDefault();
        const text = prompt.trim();
        if (!text || waiting || selectedConversationId === null) return;

        // Timestamp submission and start the total waiting-time clock.
        requestStartedAt.current = performance.now();
        setJobStatus("submitting");
        setElapsedSeconds(0);
        setMessages(current => [...current, { role: "user", content: text, timestamp: new Date().toISOString() }]);
        setPrompt("");
        setError("");
        setWaiting(true);
        setPartialAnswer("");

        try {
            const answer = await sendPrompt(text, selectedConversationId, setJobStatus, setPartialAnswer);

            // Timestamp receipt and retain the full response time, including queue waiting.
            const elapsedSeconds = Math.floor((performance.now() - requestStartedAt.current) / 1000);
            setMessages(current => [...current, { role: "assistant", content: answer, timestamp: new Date().toISOString(), elapsedSeconds: elapsedSeconds }]);
            setPartialAnswer("");
        } catch (error) {
            setError(error.message || "Could not get an answer. Please try again.");
            setPrompt(text);
        } finally {
            setWaiting(false);
        }
    }

    // Send with Enter; use Shift+Enter to insert a new line.
    function handleKeyDown(event) {
        if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
            event.preventDefault();
            event.currentTarget.form.requestSubmit();
        }
    }

    return (
        <div className="workspace">
            {/* Titles are saved by the API; messages remain local to this tab for now. */}
            <aside className="sidebar" aria-label="Conversations">
                <div className="sidebar-heading">
                    <p className="eyebrow">YOUR WORKSPACE</p>
                    <h2>Conversations</h2>
                </div>

                {/* An optional title makes new conversations easy to recognize. */}
                <form className="new-conversation" onSubmit={handleCreateConversation}>
                    <label className="sr-only" htmlFor="conversation-title">New conversation title</label>
                    <input id="conversation-title" type="text" placeholder="Conversation title (optional)" value={newTitle} onChange={event => setNewTitle(event.target.value)} maxLength={255} disabled={waiting || loadingConversations || creatingConversation} />
                    <button type="submit" disabled={waiting || loadingConversations || creatingConversation}>{creatingConversation ? "Creating…" : "+ New conversation"}</button>
                </form>

                {/* Keep loading, failure, and an empty list distinct. */}
                {loadingConversations && <p className="sidebar-note" role="status">Loading conversations…</p>}
                {conversationError && (
                    <div className="sidebar-error" role="alert">
                        <p>{conversationError}</p>
                        <button type="button" onClick={loadConversations} disabled={waiting || loadingConversations || creatingConversation}>Try again</button>
                    </div>
                )}
                {!loadingConversations && !conversationError && conversations.length === 0 && <p className="sidebar-note">Create your first conversation to begin.</p>}

                {/* Switching is paused during generation to keep responses in the right chat. */}
                <ul className="conversation-list">
                    {conversations.map(item => (
                        <li key={item.id}>
                            <button type="button" className={item.id === selectedConversationId ? "conversation-item selected" : "conversation-item"} aria-pressed={item.id === selectedConversationId} onClick={() => selectConversation(item)} disabled={waiting || loadingConversations || creatingConversation} title={item.title}>
                                <span className="conversation-item-title">{item.title}</span>
                                <span className="conversation-item-id">Conversation {item.id}</span>
                            </button>
                        </li>
                    ))}
                </ul>

                <p className="sidebar-footnote">Conversation titles are saved. Messages stay in this tab for now.</p>
            </aside>

        <main className="chat">
            <header className="header">
                <div><p className="eyebrow">YOUR PERSONAL TEACHING ASSISTANT</p><h1>Skaid Chat<span>.</span></h1></div>
                <img className="wordmark" src="/skidmore-logo.svg" alt="Skidmore College" />
            </header>

            <p className="active-conversation">{selectedConversation?.title || "Choose a conversation"}</p>

            {/* Render model output as plain text, including line breaks. */}
            <section className="conversation" ref={conversation} role="log" aria-label="Conversation" aria-live="polite">
                {messages.length === 0 && (
                    <div className="empty"><img className="mark" src="/skidmore-seal.png" alt="Skidmore College seal" /><h2>Start a conversation.</h2><p>{selectedConversationId === null ? "Create or select a conversation to begin." : "Ask a question or explore an idea."}</p></div>
                )}
                {messages.map((message, index) => (
                    <article className={`message ${message.role}`} key={index}>
                        {/* Show each message's timestamp in the browser's local timezone. */}
                        <div className="message-heading">
                            <p className="speaker">{message.role === "user" ? "YOU" : "SKAID"}</p>
                            <time className="timestamp" dateTime={message.timestamp} title={new Date(message.timestamp).toLocaleString()}>{new Date(message.timestamp).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}</time>
                        </div>
                        <p className="content">{message.content}</p>
                        {message.role === "assistant" && <p className="response-time">Response time {formatDuration(message.elapsedSeconds)}</p>}
                    </article>
                ))}
                {/* Display the growing answer separately from completed messages. */}
                {partialAnswer && (
                    <article className="message assistant">
                        <p className="speaker">SKAID · partial answer</p>
                        <p className="content">{partialAnswer}</p>
                    </article>
                )}
                {/* Keep the visual timer quiet for screen readers as it changes each second. */}
                {waiting && <p className="waiting" role="status">{statusLabels[jobStatus] || "Waiting for an answer…"} <span aria-hidden="true">· {formatDuration(elapsedSeconds)} elapsed</span></p>}
            </section>

            {/* Keep API failures visible and allow the prompt to be retried. */}
            {error && <p className="error" role="alert">{error}</p>}

            {/* Submit prompts using the button or Enter. */}
            <form className="composer" onSubmit={handleSubmit}>
                <label className="sr-only" htmlFor="prompt">Your message</label>
                <textarea id="prompt" rows="2" placeholder="Message Skaid…" value={prompt} onChange={event => setPrompt(event.target.value)} onKeyDown={handleKeyDown} disabled={waiting || selectedConversationId === null || creatingConversation || loadingConversations} />
                <button type="submit" disabled={waiting || !prompt.trim() || selectedConversationId === null || creatingConversation || loadingConversations}>{waiting ? "Waiting…" : "Send ↗"}</button>
            </form>
            <p className="footnote">Enter to send · Shift+Enter for a new line · Model answers can be incorrect</p>
        </main>
        </div>
    );
}
