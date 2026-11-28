// 공통 스크립트: CSRF, 재평가 카운트다운, 실시간 검색, 상태 변경
const CSRF = document.querySelector('meta[name="csrf"]')?.content || "";

async function postJSON(url, body) {
  const r = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": CSRF },
    body: JSON.stringify(body),
  });
  let data = {};
  try { data = await r.json(); } catch (e) {}
  if (!r.ok) throw new Error(data.error || `요청 실패 (HTTP ${r.status})`);
  return data;
}

function fmtLeft(sec) {
  const s = Math.abs(sec), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  return (h ? `${h}시간 ` : "") + `${m}분`;
}

function tickCountdowns() {
  const now = Date.now();
  document.querySelectorAll("[data-due]").forEach((el) => {
    const due = Date.parse(el.dataset.due);
    if (isNaN(due)) return;
    const left = Math.round((due - now) / 1000);
    el.classList.remove("overdue", "soon");
    if (left < 0) { el.textContent = `${fmtLeft(left)} 경과`; el.classList.add("overdue"); }
    else { el.textContent = `${fmtLeft(left)} 남음`; if (left <= 3600) el.classList.add("soon"); }
  });
}
tickCountdowns();
setInterval(tickCountdowns, 30000);

// 실시간 검색: <input data-filter="#tableId">
document.querySelectorAll("input[data-filter]").forEach((inp) => {
  inp.addEventListener("input", () => {
    const q = inp.value.trim().toLowerCase();
    document.querySelectorAll(`${inp.dataset.filter} tbody tr`).forEach((tr) => {
      const hay = (tr.dataset.search || tr.textContent).toLowerCase();
      tr.classList.toggle("hidden", q && !hay.includes(q));
    });
  });
});

// 환자 상태 드롭다운 자동 저장
document.querySelectorAll("select[data-status-pid]").forEach((sel) => {
  sel.addEventListener("change", async () => {
    const prev = sel.dataset.prev;
    sel.disabled = true;
    try {
      await postJSON(`/api/patients/${sel.dataset.statusPid}/status`, { status: sel.value });
      sel.dataset.prev = sel.value;
      const tr = sel.closest("tr");
      tr.classList.toggle("dim", sel.value !== "입원");
      tr.querySelectorAll(".assess-btn").forEach((b) => b.classList.toggle("hidden", sel.value !== "입원"));
      const ok = tr.querySelector(".saved");
      if (ok) { ok.textContent = "저장됨"; setTimeout(() => (ok.textContent = ""), 1500); }
    } catch (e) {
      alertBox(e.message);
      sel.value = prev;
    } finally { sel.disabled = false; }
  });
});

function alertBox(msg) {
  const d = document.createElement("div");
  d.className = "flash error";
  d.textContent = msg;
  document.querySelector("main").prepend(d);
  setTimeout(() => d.remove(), 5000);
}
