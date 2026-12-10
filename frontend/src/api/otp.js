// Send a signup request and leave the HTTP response available to the form.
function postSignup(path, body) {
    return fetch(path, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body)
    });
}

// Request a new verification code for this email.
export function requestSignupOtp(email) {
    return postSignup("/api/users/signup/code", { email });
}

// Send the entered OTP together with the signup credentials.
export function verifySignupOtp(email, password, otp) {
    return postSignup("/api/users/signup", { email, password, code: otp });
}
