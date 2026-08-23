(function () {
    "use strict";
    const panel = document.getElementById("chatWidget");
    const toggle = document.getElementById("chatWidgetToggle");
    const form = document.getElementById("chatWidgetForm");
    if (!panel || !toggle || !form) return;
    const close = document.getElementById("chatWidgetClose");
    const messages = document.getElementById("chatWidgetMessages");
    const errorBox = document.getElementById("chatWidgetError");
    const input = document.getElementById("chatWidgetInput");
    const spinner = document.getElementById("chatWidgetSpinner");
    const sendIcon = form.querySelector(".chat-widget-send-icon");
    const sendButton = form.querySelector("button[type='submit']");
    const newButton = document.getElementById("chatWidgetNew");
    const fullLink = document.getElementById("chatWidgetFull");
    let historyLoaded = false;

    function showError(message) { errorBox.textContent = message; errorBox.classList.toggle("d-none", !message); }
    function setLoading(active) { sendButton.disabled = active; input.disabled = active; spinner.classList.toggle("d-none", !active); sendIcon.classList.toggle("d-none", active); }
    function escapeHtml(text) { const node = document.createElement("div"); node.textContent = text; return node.innerHTML; }
    function addBubble(role, html) {
        const empty = messages.querySelector(".chat-widget-empty");
        if (empty) empty.remove();
        const bubble = document.createElement("div");
        bubble.className = "chat-widget-bubble chat-widget-bubble-" + (role === "USER" ? "user" : "assistant");
        bubble.innerHTML = html;
        messages.appendChild(bubble);
        messages.scrollTop = messages.scrollHeight;
    }
    async function request(url, options) {
        const response = await fetch(url, Object.assign({headers: {"X-Requested-With": "XMLHttpRequest"}}, options || {}));
        let data = {};
        try { data = await response.json(); } catch (_) { /* response handled below */ }
        if (!response.ok) throw new Error(data.error || "The assistant is unavailable. Please try again.");
        return data;
    }
    async function loadHistory() {
        try {
            const data = await request(form.dataset.historyUrl);
            if (data.messages.length) { messages.innerHTML = ""; data.messages.forEach(item => addBubble(item.role, item.html)); }
            if (data.conversation_url) fullLink.href = data.conversation_url;
            historyLoaded = true;
        } catch (error) { showError(error.message); }
    }
    async function openPanel() {
        panel.classList.add("is-open"); panel.setAttribute("aria-hidden", "false");
        toggle.setAttribute("aria-expanded", "true"); toggle.classList.add("d-none");
        if (!historyLoaded) await loadHistory();
        input.focus();
    }
    function closePanel() {
        panel.classList.remove("is-open"); panel.setAttribute("aria-hidden", "true");
        toggle.setAttribute("aria-expanded", "false"); toggle.classList.remove("d-none"); toggle.focus();
    }
    toggle.addEventListener("click", openPanel);
    close.addEventListener("click", closePanel);
    document.addEventListener("keydown", event => { if (event.key === "Escape" && panel.classList.contains("is-open")) closePanel(); });
    input.addEventListener("keydown", function (event) {
        if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
            event.preventDefault();
            if (!sendButton.disabled && input.value.trim()) form.requestSubmit();
        }
    });
    newButton.addEventListener("click", async function () {
        showError(""); newButton.disabled = true;
        try {
            const data = await request(form.dataset.newUrl, {method: "POST", body: new FormData(form)});
            messages.innerHTML = '<div class="chat-widget-empty">New chat started. What would you like to know?</div>';
            if (data.conversation_url) fullLink.href = data.conversation_url;
            input.focus();
        } catch (error) { showError(error.message); }
        finally { newButton.disabled = false; }
    });
    form.addEventListener("submit", async function (event) {
        event.preventDefault();
        const question = input.value.trim();
        if (!question) return;
        // Capture the form before setLoading() disables the textarea. Disabled
        // controls are omitted from FormData, which previously sent no message.
        const body = new FormData(form);
        body.set("message", question);
        showError(""); addBubble("USER", escapeHtml(question)); setLoading(true);
        input.value = "";
        try {
            const data = await request(form.dataset.sendUrl, {method: "POST", body: body});
            addBubble("ASSISTANT", data.assistant_html);
            if (data.conversation_url) fullLink.href = data.conversation_url;
        } catch (error) { showError(error.message); }
        finally { setLoading(false); input.focus(); }
    });
}());
