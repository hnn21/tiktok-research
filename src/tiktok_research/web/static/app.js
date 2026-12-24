"use strict";

document.addEventListener("click", (event) => {
  const opener = event.target.closest("[data-dialog]");
  if (opener) document.getElementById(opener.dataset.dialog).showModal();
});

// Chặn gửi hai lần khi bấm đúp.
document.addEventListener("submit", (event) => {
  const form = event.target;
  if (form.method === "dialog") return;
  if (form.dataset.sent) return event.preventDefault();
  form.dataset.sent = "1";
  form.querySelectorAll("button").forEach((b) => b.setAttribute("aria-busy", "true"));
});
// Quay lại bằng nút Back thì form dùng lại được.
addEventListener("pageshow", () => {
  document.querySelectorAll("form[data-sent]").forEach((f) => {
    delete f.dataset.sent;
    f.querySelectorAll("button").forEach((b) => b.removeAttribute("aria-busy"));
  });
});

const bar = document.getElementById("job");
const text = document.getElementById("job-text");
const steps = document.querySelector(".steps");

function showStep(step) {
  if (!steps || steps.dataset.step === step) return;
  steps.dataset.step = step;
  let past = step !== "";
  for (const item of steps.children) {
    const now = item.dataset.key === step;
    if (now) past = false;
    item.className = now ? "now" : past ? "past" : "";
    now ? item.setAttribute("aria-current", "step") : item.removeAttribute("aria-current");
  }
}

async function poll() {
  try {
    const response = await fetch("/chay/trang-thai", { cache: "no-store" });
    if (!response.ok) throw new Error(response.status);
    const { job } = await response.json();
    if (!job) {
      if (steps) return location.assign("/chay");
      text.textContent = "Lượt quét đã kết thúc.";
      return;
    }
    const line = `${job.stopping ? "Đang dừng" : "Đang chạy"}: ${job.label}`;
    if (text.textContent !== line) text.textContent = line;
    showStep(job.step);
  } catch {
    text.textContent = "Mất kết nối với app. Hãy kiểm tra cửa sổ lệnh còn mở không.";
  }
  setTimeout(poll, 2000);
}
if (bar && bar.dataset.running) setTimeout(poll, 1000);
