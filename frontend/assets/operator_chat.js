const API_HTTP = "http://127.0.0.1:8000";

const messages = document.getElementById("chatbot-messages");
const textInput = document.getElementById("chatbot-text");
const sendBtn = document.getElementById("chatbot-send");
const quickButtons = document.querySelectorAll(".quick-actions button");

function addMessage(text, type) {
  const div = document.createElement("div");
  div.className = type === "user" ? "user-msg" : "bot-msg";
  div.textContent = text;
  messages.appendChild(div);
  messages.scrollTop = messages.scrollHeight;
}

async function sendMessage(customMessage) {
  const message = customMessage || textInput.value.trim();
  if (!message) return;

  addMessage(message, "user");
  textInput.value = "";

  try {
    const resp = await fetch(`${API_HTTP}/chat/operator`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify({ message: message })
    });

    const data = await resp.json();
    addMessage(data.reply || "No he podido consultar el estado.", "bot");

  } catch (error) {
    addMessage("Error conectando con Nexora.", "bot");
  }
}

sendBtn.addEventListener("click", function () {
  sendMessage();
});

textInput.addEventListener("keydown", function (event) {
  if (event.key === "Enter") {
    event.preventDefault();
    sendMessage();
  }
});

quickButtons.forEach(function (btn) {
  btn.addEventListener("click", function () {
    sendMessage(btn.dataset.msg);
  });
});