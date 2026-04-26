const API_HTTP = "http://127.0.0.1:8000";

const messages = document.getElementById("chatbot-messages");
const textInput = document.getElementById("chatbot-text");
const sendBtn = document.getElementById("chatbot-send");
const voiceBtn = document.getElementById("chatbot-voice");

function addMessage(text, type) {
  const div = document.createElement("div");
  div.className = type === "user" ? "user-msg" : "bot-msg";
  div.textContent = text;
  messages.appendChild(div);
  messages.scrollTop = messages.scrollHeight;
}

async function sendMessage() {
  const message = textInput.value.trim();
  if (!message) return;

  addMessage(message, "user");
  textInput.value = "";

  try {
    const resp = await fetch(`${API_HTTP}/chat/citizen`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify({ message: message })
    });

    const data = await resp.json();
    addMessage(data.reply || "No he podido procesar el aviso.", "bot");

  } catch (error) {
    addMessage("Error conectando con Nexora.", "bot");
  }
}

sendBtn.addEventListener("click", sendMessage);

textInput.addEventListener("keydown", function (event) {
  if (event.key === "Enter") {
    event.preventDefault();
    sendMessage();
  }
});

const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;

if (SpeechRecognition) {
  const recognition = new SpeechRecognition();
  recognition.lang = "es-ES";
  recognition.continuous = false;
  recognition.interimResults = true;

  recognition.onstart = function () {
    voiceBtn.textContent = "Escuchando...";
  };

  recognition.onresult = function (event) {
    let text = "";

    for (let i = event.resultIndex; i < event.results.length; i++) {
      text += event.results[i][0].transcript;
    }

    textInput.value = text.trim();
  };

  recognition.onend = function () {
    voiceBtn.textContent = "Hablar";

    if (textInput.value.trim()) {
      sendMessage();
    }
  };

  recognition.onerror = function () {
    voiceBtn.textContent = "Hablar";
    addMessage("No se ha podido usar el micrófono.", "bot");
  };

  voiceBtn.addEventListener("click", function () {
    textInput.value = "";
    recognition.start();
  });

} else {
  voiceBtn.disabled = true;
  voiceBtn.textContent = "Voz no disponible";
}