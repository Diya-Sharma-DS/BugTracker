// Kept in a file because the Content-Security-Policy forbids inline scripts.

const csrfToken = () => document.querySelector('meta[name="csrf-token"]')?.content ?? "";

function toast(message, kind = "info") {
  const region = document.getElementById("toasts");
  if (!region) return;
  const item = document.createElement("div");
  item.className = `toast toast-${kind}`;
  item.textContent = message;
  region.append(item);
  setTimeout(() => item.remove(), 4500);
}

// A message that should survive a page reload (shown once, then forgotten).
function toastAfterReload(message) {
  try {
    sessionStorage.setItem("toast", message);
  } catch {
    /* storage can be blocked; the page still reloads */
  }
}

document.addEventListener("DOMContentLoaded", () => {
  try {
    const message = sessionStorage.getItem("toast");
    if (message) {
      sessionStorage.removeItem("toast");
      toast(message);
    }
  } catch {
    /* ignore */
  }
});

// Ask the server to change a bug's status. Resolves to {ok, message}; never throws.
async function moveBug(url, status) {
  let response;
  try {
    response = await fetch(url, {
      method: "POST",
      headers: { "X-CSRFToken": csrfToken(), Accept: "application/json" },
      body: new URLSearchParams({ status }),
      credentials: "same-origin",
    });
  } catch {
    return { ok: false, message: "Could not reach the server. Check your connection and try again." };
  }
  if (!(response.headers.get("content-type") || "").includes("application/json")) {
    return {
      ok: false,
      message:
        response.status === 403
          ? "Your role does not allow changing a bug's status."
          : "Your session may have expired. Reload the page and try again.",
    };
  }
  return response.json();
}

document.addEventListener("submit", (event) => {
  const message = event.target.dataset.confirm;
  if (message && !window.confirm(message)) event.preventDefault();
});

document.addEventListener("click", (event) => {
  const toggle = event.target.closest("[data-toggle-group]");
  if (toggle) {
    const collapsed = toggle.closest(".group").classList.toggle("collapsed");
    toggle.setAttribute("aria-expanded", String(!collapsed));
    return;
  }
  const row = event.target.closest("tr[data-href]");
  if (row && !event.target.closest("a, button, select, option, input, label")) {
    window.location.href = row.dataset.href;
  }
});

document.addEventListener("change", async (event) => {
  const target = event.target;

  // Filter bars apply as soon as a menu changes.
  const form = target.closest("form[data-autosubmit]");
  if (form && target.matches("select")) {
    form.requestSubmit();
    return;
  }

  // The status cell in the table view.
  if (target.matches("select[data-move-url]")) {
    if (target.value === target.dataset.current) return;
    target.disabled = true;
    const result = await moveBug(target.dataset.moveUrl, target.value);
    if (result.ok) {
      toastAfterReload(result.message);
      window.location.reload();
    } else {
      target.value = target.dataset.current;
      target.disabled = false;
      toast(result.message, "error");
    }
  }
});

// ---------- Kanban drag and drop ----------
let dragged = null;

function refreshColumn(column) {
  const count = column.querySelectorAll(".bug-card").length;
  column.querySelector(".column-count").textContent = count;
  column.querySelector(".empty").hidden = count > 0;
}

function clearDragState() {
  document.querySelectorAll(".column").forEach((c) => c.classList.remove("drop-ok", "drop-no"));
  dragged?.classList.remove("dragging");
  dragged = null;
}

document.addEventListener("dragstart", (event) => {
  const card = event.target.closest?.('.bug-card[draggable="true"]');
  const board = card?.closest(".kanban");
  if (!card || !board) return;
  dragged = card;
  card.classList.add("dragging");
  event.dataTransfer.effectAllowed = "move";
  event.dataTransfer.setData("text/plain", card.dataset.moveUrl); // Firefox needs data to start a drag
  const allowed = JSON.parse(board.dataset.transitions)[card.dataset.status] ?? [];
  board.querySelectorAll(".column").forEach((column) => {
    const status = column.dataset.dropStatus;
    if (status !== card.dataset.status) column.classList.add(allowed.includes(status) ? "drop-ok" : "drop-no");
  });
});

document.addEventListener("dragover", (event) => {
  const column = event.target.closest?.(".column");
  if (dragged && column?.classList.contains("drop-ok")) {
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
  }
});

document.addEventListener("drop", async (event) => {
  const column = event.target.closest?.(".column");
  if (!dragged || !column?.classList.contains("drop-ok")) return;
  event.preventDefault();

  const card = dragged;
  const from = card.closest(".column");
  const nextSibling = card.nextElementSibling;
  const previousStatus = card.dataset.status;
  const status = column.dataset.dropStatus;
  clearDragState();

  // Move the card straight away, and put it back if the server says no.
  column.querySelector(".column-body").prepend(card);
  card.dataset.status = status;
  refreshColumn(from);
  refreshColumn(column);

  const result = await moveBug(card.dataset.moveUrl, status);
  if (result.ok) {
    toast(result.message);
  } else {
    from.querySelector(".column-body").insertBefore(card, nextSibling);
    card.dataset.status = previousStatus;
    refreshColumn(from);
    refreshColumn(column);
    toast(result.message, "error");
  }
});

document.addEventListener("dragend", clearDragState);
