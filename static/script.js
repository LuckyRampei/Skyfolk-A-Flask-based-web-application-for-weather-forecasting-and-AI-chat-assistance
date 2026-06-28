/* ============================================================
   Skyfolk front-end behaviour
   1) Push-Pull bands  : expand a band on hover / scroll / tap
   2) Chatbot          : AJAX to /chat, typing indicator, session memory
   3) Live clock       : keeps the status-bar time fresh
   ============================================================ */

(function () {
  "use strict";

  /* ---------------- 1. Push-Pull bands ---------------- */
  const bandWrap = document.querySelector(".bands");
  if (bandWrap) {
    const bands = Array.from(bandWrap.querySelectorAll(".band"));
    let active = bands.findIndex((b) => b.classList.contains("active"));
    if (active < 0) active = 1; // default to "Day"
    let lock = false;

    function setActive(i) {
      i = Math.max(0, Math.min(bands.length - 1, i));
      if (i === active) return;
      active = i;
      bands.forEach((b, idx) => {
        b.classList.toggle("active", idx === i);
        b.classList.toggle("next-active", idx === i + 1);
      });
    }
    // paint initial dot state
    setActive(active);
    bands.forEach((b, idx) =>
      b.classList.toggle("next-active", idx === active + 1)
    );

    // hover to pull a band open (desktop)
    bands.forEach((b, idx) =>
      b.addEventListener("mouseenter", () => setActive(idx))
    );
    // tap to open (mobile / click)
    bands.forEach((b, idx) =>
      b.addEventListener("click", () => setActive(idx))
    );

    // scroll/wheel "pulls" through the day — the signature interaction
    bandWrap.addEventListener(
      "wheel",
      (e) => {
        e.preventDefault();
        if (lock) return;
        lock = true;
        setActive(active + (e.deltaY > 0 ? 1 : -1));
        setTimeout(() => (lock = false), 320);
      },
      { passive: false }
    );

    // touch swipe up/down on the bands
    let touchY = null;
    bandWrap.addEventListener("touchstart", (e) => (touchY = e.touches[0].clientY), { passive: true });
    bandWrap.addEventListener("touchmove", (e) => {
      if (touchY === null || lock) return;
      const dy = touchY - e.touches[0].clientY;
      if (Math.abs(dy) > 30) {
        lock = true;
        setActive(active + (dy > 0 ? 1 : -1));
        touchY = e.touches[0].clientY;
        setTimeout(() => (lock = false), 320);
      }
    }, { passive: true });
  }

  /* ---------------- 2. Chatbot ---------------- */
  const fab = document.getElementById("chatFab");
  const box = document.getElementById("chatBox");
  const log = document.getElementById("chatLog");
  const input = document.getElementById("chatInput");
  const send = document.getElementById("chatSend");
  const closeBtn = document.getElementById("chatClose");

  if (fab && box) fab.addEventListener("click", () => box.classList.toggle("open"));
  if (closeBtn && box) closeBtn.addEventListener("click", () => box.classList.remove("open"));

  function bubble(text, who) {
    const el = document.createElement("div");
    el.className = "msg " + who;
    el.textContent = text;
    log.appendChild(el);
    log.scrollTop = log.scrollHeight;
    return el;
  }

  async function sendMessage() {
    if (!input) return;
    const text = input.value.trim();
    if (!text) return;
    input.value = "";
    bubble(text, "user");

    const typing = bubble("Sky is typing…", "bot typing");
    try {
      const res = await fetch("/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text }),
      });
      const data = await res.json();
      typing.remove();
      bubble(data.reply || data.error || "Hmm, no response.", "bot");
    } catch (err) {
      typing.remove();
      bubble("I couldn't reach the server. Please try again.", "bot");
    }
  }

  if (send) send.addEventListener("click", sendMessage);
  if (input)
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") sendMessage();
    });

  /* ---------------- 3. Live clock ---------------- */
  const clock = document.getElementById("clock");
  if (clock) {
    const tick = () =>
      (clock.textContent = new Date().toLocaleTimeString("en-US", {
        hour: "numeric",
        minute: "2-digit",
      }));
    tick();
    setInterval(tick, 30000);
  }
})();
