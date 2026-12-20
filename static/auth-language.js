"use strict";
(() => {
  const {english, switchLink} = uiLanguage;
  switchLink(document.querySelector("#auth-language"));
  if (!english) return;
  if (document.querySelector(".registration-confirmation")) {
    document.title = "Application received · Walmart Research";
    document.querySelector("h1").textContent = "Application received";
    document.querySelector(".registration-status").textContent = "Your account is awaiting administrator approval.";
    document.querySelector(".muted").textContent = "Once approved, sign in with your username or verified email.";
    const back = document.querySelector(".auth-submit");
    back.href = "/login?lang=en";
    back.textContent = "Back to sign in";
    return;
  }
  document.title = "Sign in · Walmart Research";
  document.querySelector(".brand span:last-child").firstChild.nodeValue = "Walmart Research";
  document.querySelector(".auth-intro h1").textContent = "What changed since your last search?";
  document.querySelector(".auth-intro p").textContent = "Track keyword rankings, prices and customer feedback on Walmart US.";
  const labels = {
    "auth-title": "Sign in to your workspace",
    "auth-hint": "Use your username or verified email address.",
    "username-label": "Username or email",
    "password-label": "Password",
    "forgot-password": "Forgot password?",
    "remember-text": "Keep me signed in for 30 days",
    "auth-submit": "Sign in",
    "switch-mode": "New here? Request an account →",
  };
  for (const [id, text] of Object.entries(labels)) document.getElementById(id).textContent = text;
  document.querySelector(".auth-foot").textContent = "New accounts require approval. Contact the administrator if you need help.";
  document.querySelector("#username").placeholder = "Username or email";
  document.querySelector("#password").placeholder = "At least 12 characters";
  document.querySelector("#confirm-password").placeholder = "Re-enter your password";
  document.querySelector("#password-toggle").setAttribute("aria-label", "Show password");
  document.querySelector("#register-email-fields").setAttribute("aria-label", "Verify your email");
  document.querySelector("#reset-email-fields").setAttribute("aria-label", "Verify your email to reset your password");
})();
