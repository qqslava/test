// Login and registration.

import { api } from "../api.js";
import { login } from "../session.js";
import { flash } from "../ui.js";

function nextHash(params) {
  const next = params.get("next");
  return next && next.startsWith("#/") ? next : "#/";
}

// Redirect after login/registration, but only if the user is still on the form.
// The header shows them as logged in a moment before the requests finish; if they
// already clicked or searched somewhere else, don't yank them back.
function goNext(params, formHash) {
  if (location.hash === formHash) location.hash = nextHash(params);
}

function authLayout(view, { title, lead, testid, submitLabel, fields, footer }) {
  view.innerHTML = `
    <div class="auth">
      <div class="auth-card">
        <h1>${title}</h1>
        <p class="lead">${lead}</p>
        <form class="form" data-testid="${testid}" novalidate>
          ${fields}
          <button class="btn btn-buy btn-lg btn-block" type="submit" data-testid="${testid}-submit">${submitLabel}</button>
        </form>
        <p class="auth-foot">${footer}</p>
      </div>
    </div>`;
  return view.querySelector("form");
}

export async function viewLogin(view, params) {
  const form = authLayout(view, {
    title: "Log in",
    lead: "To place orders and track their status.",
    testid: "login",
    submitLabel: "Log in",
    fields: `
      <label>Email <input type="email" name="email" autocomplete="email" required data-testid="login-email"></label>
      <label>Password <input type="password" name="password" autocomplete="current-password" required data-testid="login-password"></label>`,
    footer: `No account yet? <a href="#/register?next=${encodeURIComponent(nextHash(params))}" data-testid="to-register">Sign up</a>`,
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const formHash = location.hash;
    const data = new FormData(form);
    try {
      await login(data.get("email"), data.get("password"));
      goNext(params, formHash);
    } catch (err) {
      flash(err.message, "error");
    }
  });
}

export async function viewRegister(view, params) {
  const form = authLayout(view, {
    title: "Sign up",
    lead: "One minute and you can start shopping.",
    testid: "register",
    submitLabel: "Create account",
    fields: `
      <label>Name <input name="full_name" autocomplete="name" data-testid="register-name"></label>
      <label>Email <input type="email" name="email" autocomplete="email" required data-testid="register-email"></label>
      <label>Password <span class="hint">at least 8 characters</span>
        <input type="password" name="password" autocomplete="new-password" minlength="8" required data-testid="register-password">
      </label>`,
    footer: `Already have an account? <a href="#/login" data-testid="to-login">Log in</a>`,
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const formHash = location.hash;
    const data = new FormData(form);
    try {
      await api("/auth/register", {
        method: "POST",
        body: {
          email: data.get("email"),
          password: data.get("password"),
          full_name: data.get("full_name") || null,
        },
      });
      await login(data.get("email"), data.get("password"));
      flash("Account created.", "ok");
      goNext(params, formHash);
    } catch (err) {
      flash(err.message, "error");
    }
  });
}
