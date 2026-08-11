const form = document.querySelector("#loginForm");
const errorBox = document.querySelector("#loginError");

async function checkExistingSession() {
  const response = await fetch("/api/me", { credentials: "same-origin" });
  if (response.ok) window.location.replace("/app");
}

form.addEventListener("submit", async (event) => {
  event.preventDefault(); errorBox.hidden = true;
  const button = event.submitter; button.disabled = true; button.textContent = "正在登录…";
  try {
    const response = await fetch("/api/auth/login", {
      method: "POST", headers: { "Content-Type": "application/json" }, credentials: "same-origin",
      body: JSON.stringify({ username: document.querySelector("#username").value.trim(), password: document.querySelector("#password").value }),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.detail || "登录失败");
    window.location.replace(payload.user.role === "admin" && new URLSearchParams(location.search).get("next") === "admin" ? "/admin" : "/app");
  } catch (error) { errorBox.textContent = error.message; errorBox.hidden = false; }
  finally { button.disabled = false; button.textContent = "登录"; }
});

checkExistingSession();
