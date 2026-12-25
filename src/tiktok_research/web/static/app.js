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

// Bảng đối thủ: thêm dòng, xóa dòng và dán hai cột từ Excel.
const rows = document.getElementById("doi-thu");
if (rows) {
  let next = rows.children.length;
  const add = (name = "", url = "") => {
    const row = rows.lastElementChild.cloneNode(true);
    row.querySelectorAll(".error").forEach((e) => e.remove());
    const [a, b] = row.querySelectorAll("input");
    [[a, "name", "Name", name], [b, "link", "Link", url]].forEach(([input, key, label, value]) => {
      input.id = input.name = `${key}-${next}`;
      input.value = value;
      input.setAttribute("aria-label", `${label} dòng ${next + 1}`);
      ["aria-invalid", "aria-describedby", "autofocus"].forEach((n) => input.removeAttribute(n));
    });
    row.querySelector("[data-remove]").setAttribute("aria-label", `Xóa dòng ${next + 1}`);
    next += 1;
    rows.append(row);
    return a;
  };
  document.getElementById("them-dong").addEventListener("click", () => add().focus());
  rows.addEventListener("click", (event) => {
    const button = event.target.closest("[data-remove]");
    if (!button) return;
    if (rows.children.length === 1) add();
    button.closest("tr").remove();
  });
  rows.addEventListener("paste", (event) => {
    const pasted = event.clipboardData.getData("text");
    if (!/[\t\n]/.test(pasted.trim())) return;
    event.preventDefault();
    const row = event.target.closest("tr");
    const lines = pasted.split(/\r?\n/).filter((l) => l.trim());
    lines.forEach((l) => add(...l.split("\t").slice(0, 2).map((c) => c.trim())));
    if ([...row.querySelectorAll("input")].every((i) => !i.value)) row.remove();
  });
}
