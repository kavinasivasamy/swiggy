/* CampusCircle interactive UI behaviors */

document.addEventListener("DOMContentLoaded", () => {
    // Mobile navbar toggle
    const toggleBtn = document.getElementById("nav-toggle");
    const navLinks = document.getElementById("nav-links");
    if (toggleBtn && navLinks) {
        toggleBtn.addEventListener("click", () => {
            navLinks.classList.toggle("open");
        });
    }

    // Copy invite code buttons
    document.querySelectorAll("[data-copy-text]").forEach((btn) => {
        btn.addEventListener("click", async () => {
            const text = btn.getAttribute("data-copy-text");
            if (!text) return;
            try {
                await navigator.clipboard.writeText(text);
                const original = btn.textContent;
                btn.textContent = "Copied!";
                setTimeout(() => {
                    btn.textContent = original;
                }, 1800);
            } catch {
                alert("Invite code: " + text);
            }
        });
    });

    // Campus Food AI Chat
    const aiForm = document.getElementById("ai-chat-form");
    const aiInput = document.getElementById("ai-question-input");
    const chatWindow = document.getElementById("ai-chat-window");
    const csrfMeta = document.querySelector('meta[name="csrf-token"]');

    const appendMessage = (text, sender, metaText = "") => {
        if (!chatWindow) return;
        const wrapper = document.createElement("div");
        wrapper.className = `chat-msg ${sender === "user" ? "chat-user" : "chat-ai"}`;
        wrapper.textContent = text;
        if (metaText) {
            const meta = document.createElement("div");
            meta.className = "chat-meta";
            meta.textContent = metaText;
            wrapper.appendChild(meta);
        }
        chatWindow.appendChild(wrapper);
        chatWindow.scrollTop = chatWindow.scrollHeight;
    };

    const askAI = async (question) => {
        const clean = question.trim();
        if (!clean || !chatWindow) return;
        appendMessage(clean, "user");
        if (aiInput) aiInput.value = "";

        const loadingId = "ai-loading-" + Date.now();
        const loadingEl = document.createElement("div");
        loadingEl.id = loadingId;
        loadingEl.className = "chat-msg chat-ai";
        loadingEl.textContent = "Thinking about campus food options...";
        chatWindow.appendChild(loadingEl);
        chatWindow.scrollTop = chatWindow.scrollHeight;

        try {
            const resp = await fetch("/ai/ask", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": csrfMeta ? csrfMeta.getAttribute("content") : "",
                },
                body: JSON.stringify({ question: clean }),
            });
            const data = await resp.json();
            loadingEl.remove();
            if (!resp.ok) {
                appendMessage(data.error || "Unable to get a recommendation right now.", "ai");
                return;
            }
            appendMessage(data.reply, "ai", data.engine || "Campus Food AI");
        } catch {
            loadingEl.remove();
            appendMessage("Network error while contacting Campus Food AI.", "ai");
        }
    };

    if (aiForm && aiInput) {
        aiForm.addEventListener("submit", (e) => {
            e.preventDefault();
            askAI(aiInput.value);
        });
    }

    document.querySelectorAll("[data-ai-prompt]").forEach((chip) => {
        chip.addEventListener("click", () => {
            const q = chip.getAttribute("data-ai-prompt") || "";
            askAI(q);
        });
    });
});
