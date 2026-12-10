// Import the effect used to dismiss notifications.
import React, { useEffect, useState } from "react";

// Load the existing chatbot interface.
import App from "../App.jsx";
import { requestSignupOtp, verifySignupOtp } from "../api/otp.js";

// Display the login or signup mockup.
export default function Auth() {
    const [isSignup, setIsSignup] = useState(false);

    // Track a successful login for the current page visit.
    const [isLoggedIn, setIsLoggedIn] = useState(false);

    // Wait for the cookie check before showing login or chat.
    const [checkingSession, setCheckingSession] = useState(true);
    const [email, setEmail] = useState("");
    const [password, setPassword] = useState("");
    const [confirmPassword, setConfirmPassword] = useState("");
    const [showPassword, setShowPassword] = useState(false);
    const [message, setMessage] = useState("");

    // Keep the OTP input and the countdown for this email.
    const [otp, setOtp] = useState("");
    const [otpState, setOtpState] = useState(null);
    const [secondsLeft, setSecondsLeft] = useState(0);
    const [submitting, setSubmitting] = useState(false);

    // Choose the notification color and dismiss it automatically.
    const [messageType, setMessageType] = useState("error");

    useEffect(() => {
        if (!message) return;

        const timer = setTimeout(() => setMessage(""), 6000);
        return () => clearTimeout(timer);
    }, [message]);

    // Use the deadline so the countdown stays accurate if the tab sleeps.
    useEffect(() => {
        if (!otpState || otpState.expiresAt <= Date.now()) return;

        const timer = setInterval(() => {
            const remaining = Math.max(0, Math.ceil((otpState.expiresAt - Date.now()) / 1000));
            setSecondsLeft(remaining);
            if (remaining === 0) clearInterval(timer);
        }, 1000);

        return () => clearInterval(timer);
    }, [otpState]);

    // Restore the session when the page is opened or refreshed.
    useEffect(() => {
        async function checkSession() {
            try {
                const response = await fetch("/api/users/me", {
                    credentials: "include"
                });

                // A 401 means login is needed; other failures need an explanation.
                if (!response.ok && response.status !== 401) {
                    throw new Error("Session check failed.");
                }

                setIsLoggedIn(response.ok);
            } catch (error) {
                setMessageType("error");
                setMessage("Couldn't check your session. Please try logging in.");
            } finally {
                setCheckingSession(false);
            }
        }

        checkSession();
    }, []);

    // Check each signup password requirement as the user types.
    const passwordRules = [
        { label: "At least 8 characters", valid: password.length >= 8 },
        { label: "At least 1 uppercase letter", valid: /[A-Z]/.test(password) },
        { label: "At least 1 number", valid: /[0-9]/.test(password) },
        { label: "At least 1 symbol", valid: /[^A-Za-z0-9\s]/.test(password) }
    ];

    // Use Redis's remaining time and attempts from the API response.
    function updateOtpState(data, deliveryFailed = false) {
        setOtp("");
        setSecondsLeft(data.retry_after);
        setOtpState({
            expiresAt: Date.now() + data.retry_after * 1000,
            attemptsLeft: deliveryFailed ? 0 : data.attempts_left
        });
    }

    // Clear the previous verification attempt when leaving the form or changing email.
    function resetOtp() {
        setOtp("");
        setOtpState(null);
        setSecondsLeft(0);
    }

    // Validate the form before sending credentials to the backend.
    async function handleSubmit(event) {
        // Clear the previous notification and default to error styling.
        event.preventDefault();
        if (submitting) return;
        setMessage("");
        setMessageType("error");

        // Allow signup only with a Skidmore College email.
        if (isSignup && !isSkidmoreEmail) {
            setMessage("Please use your @skidmore.edu email to sign up.");
            return;
        }

        if (isSignup && !passwordRules.every(rule => rule.valid)) {
            setMessage("Please meet all four password requirements.");
            return;
        }

        if (isSignup && password !== confirmPassword) {
            setMessage("Passwords do not match.");
            return;
        }

        // Request a code first, then submit the OTP with the signup credentials.
        const requestingOtp = isSignup && (!otpState || secondsLeft === 0);
        if (isSignup && !requestingOtp && (otpState.attemptsLeft === 0 || !/^[0-9]{6}$/.test(otp))) return;

        setSubmitting(true);
        try {
            let response;
            if (requestingOtp) {
                response = await requestSignupOtp(email.trim());
            } else if (isSignup) {
                response = await verifySignupOtp(email.trim(), password, otp);
            } else {
                response = await fetch("/api/users/login", {
                    method: "POST",
                    credentials: "include",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ email: email.trim(), password })
                });
            }

            // FastAPI returns the HTTPException payload under detail.
            const data = await response.json().catch(() => ({}));
            if (!response.ok) {
                const detail = data.detail;
                const hasOtpState = isSignup && Number.isInteger(detail?.retry_after) && Number.isInteger(detail?.attempts_left);
                if (hasOtpState) {
                    updateOtpState(detail, response.status === 503);
                    throw new Error(detail.message);
                }

                // Display validation errors and hide unexpected server details.
                const errorMessage = Array.isArray(detail) ? detail.map(error => error.msg).join(" ") : detail;
                if (response.status >= 500) {
                    throw new Error("The server couldn't complete your request. Please try again.");
                }
                throw new Error(errorMessage || "Please check your email and password and try again.");
            }

            // Keep the form open and show the OTP field after sending a code.
            if (requestingOtp) {
                if (!Number.isInteger(data.retry_after) || !Number.isInteger(data.attempts_left)) {
                    throw new Error("Couldn't read the verification status. Please try again.");
                }
                updateOtpState(data);
                setMessageType("success");
                setMessage("Code sent. Check your Skidmore email.");
                return;
            }

            // Clear passwords and switch successful signups to the login form.
            setPassword("");
            setConfirmPassword("");
            setShowPassword(false);

            // Return signups to login; open the chatbot after successful login.
            if (isSignup) {
                resetOtp();
                setIsSignup(false);
            } else {
                setIsLoggedIn(true);
            }

            // Confirm success with an instruction appropriate to the form.
            setMessageType("success");
            setMessage(isSignup ? "Account created! Please log in." : "You’re logged in successfully.");
        } catch (error) {
            // Explain connection failures or show the backend's validation message.
            setMessageType("error");
            setMessage(
                error instanceof TypeError
                    ? "Can't reach the server. Check your connection and try again."
                    : error.message
            );
        } finally {
            setSubmitting(false);
        }
    }

    // Clear form values when switching between login and signup.
    function switchForm() {
        setIsSignup(!isSignup);
        resetOtp();
        setEmail("");
        setPassword("");
        setConfirmPassword("");
        setShowPassword(false);
        setMessage("");
    }

    // Avoid briefly displaying the login form while checking the cookie.
    if (checkingSession) {
        return <main className="auth-page"><p role="status">Checking your session…</p></main>;
    }

    // Replace the authentication form with the chatbot after login.
    if (isLoggedIn) {
        return <App />;
    }

    // Check the email format and exact Skidmore domain for the signup indicator.
    const isSkidmoreEmail = /^[^@\s]+@skidmore\.edu$/i.test(email.trim());
    const otpLocked = otpState && (otpState.attemptsLeft === 0 || secondsLeft === 0);

    return (
        <main className="auth-page">
            {/* Keep the existing Skaid branding above the form. */}
            <section className="auth-card">
                <h2>{isSignup ? "Create your account" : "Welcome back"}</h2>

                {/* Use browser validation for required fields and email format. */}
                <form onSubmit={handleSubmit}>
                    <label htmlFor="email">Email</label>
                    <input id="email" type="email" autoComplete="email" placeholder="you@example.com" value={email} onChange={event => { setEmail(event.target.value); resetOtp(); }} readOnly={submitting} required />

                    {/* Show the email requirement only during signup. */}
                    {isSignup && (
                        <ul className="password-rules">
                            <li className={isSkidmoreEmail ? "rule-met" : ""}>
                                {isSkidmoreEmail ? "✓" : "•"} Must be a Skidmore email
                            </li>
                        </ul>
                    )}

                    <label htmlFor="password">Password</label>
                    <input id="password" type={showPassword ? "text" : "password"} autoComplete={isSignup ? "new-password" : "current-password"} value={password} onChange={event => setPassword(event.target.value)} readOnly={submitting} required />

                    {/* Show which signup requirements have been met. */}
                    {isSignup && (
                        <ul className="password-rules">
                            {passwordRules.map(rule => (
                                <li key={rule.label} className={rule.valid ? "rule-met" : ""}>
                                    {rule.valid ? "✓" : "•"} {rule.label}
                                </li>
                            ))}
                        </ul>
                    )}

                    {/* Confirm the password when creating an account. */}
                    {isSignup && (
                        <>
                            <label htmlFor="confirm-password">Confirm password</label>
                            <input id="confirm-password" type={showPassword ? "text" : "password"} autoComplete="new-password" value={confirmPassword} onChange={event => setConfirmPassword(event.target.value)} readOnly={submitting} required />
                            {confirmPassword && password !== confirmPassword && (
                                <p className="error">Passwords do not match.</p>
                            )}
                        </>
                    )}

                    {/* Toggle visibility for both password fields. */}
                    <label className="show-password">
                        <input type="checkbox" checked={showPassword} onChange={event => setShowPassword(event.target.checked)} />
                        Show password
                    </label>

                    {/* Show the OTP field and the server's remaining attempt count. */}
                    {isSignup && otpState && (
                        <>
                            <label htmlFor="otp">Verification code</label>
                            <input id="otp" type="text" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} value={otp} onChange={event => setOtp(event.target.value)} aria-describedby="otp-status" disabled={otpLocked} required />
                            <p id="otp-status" role="status">
                                {secondsLeft === 0 && "Request a new code to continue."}
                                {secondsLeft > 0 && otpState.attemptsLeft === 0 && "Wait for the timer to end to request a new code."}
                                {secondsLeft > 0 && otpState.attemptsLeft > 0 && "Attempts left: " + otpState.attemptsLeft}
                            </p>
                        </>
                    )}

                    {/* Display the notification inside the form above its submit button. */}
                    {message && (
                        <div className={`auth-toast ${messageType}`} role={messageType === "error" ? "alert" : "status"}>
                            <span>{message}</span>
                            <button type="button" aria-label="Dismiss notification" onClick={() => setMessage("")}>×</button>
                        </div>
                    )}

                    <button className="auth-submit" type="submit" disabled={submitting || (isSignup && otpLocked)}>
                        {isSignup ? (otpState ? "Verify and sign up" : "Send code") : "Log in"}
                    </button>

                    {/* Enable resending only after the current OTP expires. */}
                    {isSignup && otpState && (
                        <button className="auth-submit" type="button" onClick={handleSubmit} disabled={submitting || secondsLeft > 0}>
                            {secondsLeft > 0 ? "Request new code in " + secondsLeft + "s" : "Request new code"}
                        </button>
                    )}
                </form>

                {/* Switch forms without adding a routing library. */}
                <p className="auth-switch">
                    {isSignup ? "Already have an account? " : "Don't have an account? "}
                    <button type="button" onClick={switchForm} disabled={submitting}>
                        {isSignup ? "Log in" : "Sign up"}
                    </button>
                </p>
            </section>
        </main>
    );
}
