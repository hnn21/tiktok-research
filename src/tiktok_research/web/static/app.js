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

// Tiến độ: thanh trên cùng ở mọi trang, hoặc ô điều khiển ở trang Lấy dữ liệu.
const control = document.getElementById("dieu-khien");
const text = document.getElementById("job-text");

// Không tự tải lại khi người dùng đang dán link hoặc đang đọc hộp xác nhận.
const busy = () => location.pathname !== "/chay" || document.querySelector("dialog[open]")
  || document.getElementById("links").value
  || [...document.querySelectorAll("input[type=file]")].some((f) => f.value);

// Mở mục theo địa chỉ trang và nhớ mục đang mở khi trang tự tải lại.
const unfold = () => {
  const fold = document.getElementById(location.hash.slice(1));
  if (fold && fold.matches(".folds > details")) fold.open = true;
};
if (control) {
  unfold();
  addEventListener("hashchange", unfold);
  document.querySelectorAll(".folds > details").forEach((d) => d.addEventListener("toggle", () => {
    if (d.open) history.replaceState(null, "", `#${d.id}`);
    else if (location.hash === `#${d.id}`) history.replaceState(null, "", location.pathname);
  }));
}

async function poll() {
  let wait = 2000;
  try {
    const response = await fetch("/chay/trang-thai", { cache: "no-store" });
    if (!response.ok) throw new Error(response.status);
    const { job } = await response.json();
    if (control && (job ? `${job.id}-${job.step}` : "") !== control.dataset.job && !busy()) {
      history.replaceState(null, "", `/chay${location.hash}`);
      return location.reload();
    }
    const line = job ? job.line
      : control && !control.dataset.job ? "Đang rảnh" : "Đã chạy xong. Tải lại trang để xem kết quả.";
    if (text.textContent !== line) text.textContent = line;
    if (control) control.querySelector(".danger").disabled = !job || job.stopping;
    if (!job) {
      if (!control) return;
      wait = 5000;
    }
  } catch {
    text.textContent = "Mất kết nối với app. Hãy kiểm tra cửa sổ lệnh còn mở không.";
  }
  setTimeout(poll, wait);
}
if (text) setTimeout(poll, 1000);

// Danh sách kênh: công tắc lưu ngay, thêm dòng, xóa dòng và dán hai cột từ Excel.
const rows = document.getElementById("bang-kenh");
if (rows) {
  const blank = rows.lastElementChild.cloneNode(true);
  let next = rows.children.length;
  const add = (name = "", url = "") => {
    const row = blank.cloneNode(true);
    const [a, b, on] = row.querySelectorAll("input");
    [[a, "name", "Tên"], [b, "link", "Link"], [on, "on", "Quét kênh"]].forEach(([input, key, label]) => {
      input.name = `${key}-${next}`;
      if (input.id) input.id = input.name;
      input.setAttribute("aria-label", `${label} dòng ${next + 1}`);
    });
    a.value = name;
    b.value = url;
    row.querySelector("[data-remove]").setAttribute("aria-label", `Xóa dòng ${next + 1}`);
    next += 1;
    rows.append(row);
    return a;
  };
  document.getElementById("them-dong").addEventListener("click", () => add().focus());
  rows.addEventListener("click", (event) => {
    const button = event.target.closest("[data-remove]");
    if (!button) return;
    button.closest("tr").remove();
    if (!rows.children.length) add();
  });
  rows.addEventListener("change", async (event) => {
    const toggle = event.target.closest(".toggle");
    const username = toggle && toggle.closest("tr").dataset.username;
    if (!username) return; // Dòng chưa lưu: trạng thái đi cùng nút Lưu danh sách.
    toggle.disabled = true;
    let saved = false;
    try {
      const body = new URLSearchParams({
        csrf: document.querySelector("input[name=csrf]").value, active: toggle.checked ? "1" : "0",
      });
      saved = (await fetch(`/kenh/${username}/trang-thai`, { method: "POST", body })).ok;
    } catch {}
    if (!saved) toggle.checked = !toggle.checked;
    document.getElementById("loi-cong-tac").hidden = saved;
    toggle.disabled = false;
  });
  rows.addEventListener("paste", (event) => {
    const pasted = event.clipboardData.getData("text");
    if (!/[\t\n]/.test(pasted.trim())) return;
    event.preventDefault();
    const row = event.target.closest("tr");
    const lines = pasted.split(/\r?\n/).filter((l) => l.trim());
    lines.forEach((l) => add(...l.split("\t").slice(0, 2).map((c) => c.trim())));
    if ([...row.querySelectorAll("input:not(.toggle)")].every((i) => !i.value)) row.remove();
  });
}
