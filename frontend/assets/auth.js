const AUTH_ROLE_KEY = "nexora_role";

function normalizeRole(value) {
  return String(value || "").trim().toLowerCase();
}

function getCurrentRole() {
  return normalizeRole(localStorage.getItem(AUTH_ROLE_KEY));
}

function isOperator() {
  return getCurrentRole() === "operador";
}
function isViewer() {
  return getCurrentRole() === "visualizador";
}

function setCurrentRole(role) {
  localStorage.setItem(AUTH_ROLE_KEY, normalizeRole(role));
}

function clearCurrentRole() {
  localStorage.removeItem(AUTH_ROLE_KEY);
}

function getLoginPagePath() {
  return "login.html";
}

function isLoginPage() {
  return window.location.pathname.toLowerCase().endsWith("login.html");
}

function requireLogin() {
  const role = getCurrentRole();

  if (role !== "operador" && role !== "visualizador") {
    window.location.href = getLoginPagePath();
    return null;
  }

  return role;
}

function goLogin() {
  clearCurrentRole();
  window.location.href = getLoginPagePath();
}

function paintRoleLabel(role) {
  const label = document.getElementById("role-label");
  if (!label) return;

  const roleTexts = {
    operador: "Modo Operador",
    visualizador: "Modo Visualización"
  };

  label.textContent = ` | ${roleTexts[role] || role}`;
}

function setupLoginForm() {
  const form = document.getElementById("login-form");
  const input = document.getElementById("login-password");
  const error = document.getElementById("login-error");

  if (!form || !input) return;

  form.addEventListener("submit", (event) => {
    event.preventDefault();

    const password = normalizeRole(input.value);

    if (password === "operador" || password === "visualizador") {
      setCurrentRole(password);
      window.location.href = "map.html";
      return;
    }

    if (error) error.classList.remove("hidden");
    input.value = "";
    input.focus();
  });
}

(function initAuth() {
  if (isLoginPage()) {
    setupLoginForm();
    return;
  }

  const role = requireLogin();
  if (!role) return;

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => paintRoleLabel(role));
  } else {
    paintRoleLabel(role);
  }
})();
