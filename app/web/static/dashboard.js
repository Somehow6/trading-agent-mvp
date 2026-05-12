const ACTION_LABELS = {
  research: "研究链路",
  proposals: "订单建议",
  paper_execution: "纸面交易下单",
  reconciliation: "盘后对账",
  daily_report: "生成日报",
  news_documents: "抓取正文",
};

const STATUS_LABELS = {
  queued: "排队中",
  running: "运行中",
  finished: "已完成",
  failed: "失败",
  retrying: "等待重试",
  timed_out: "已超时",
  skipped: "已跳过",
};

function labelFor(value, labels) {
  return labels[value] || value || "-";
}

function textCell(text, className) {
  const cell = document.createElement("td");
  if (className) {
    cell.className = className;
  }
  cell.textContent = text || "-";
  return cell;
}

function linkCell({ href, label, prefix, className }) {
  const cell = document.createElement("td");
  if (className) {
    cell.className = className;
  }
  if (!href) {
    cell.textContent = label || "-";
    return cell;
  }
  const link = document.createElement("a");
  link.href = href;
  link.textContent = label || href;
  cell.append(link);
  if (prefix) {
    const span = document.createElement("span");
    span.textContent = ` ${prefix}`;
    cell.append(span);
  }
  return cell;
}

function statusCell(status, label) {
  const cell = document.createElement("td");
  const pill = document.createElement("span");
  pill.className = `pill ${status || ""}`.trim();
  pill.textContent = label || labelFor(status, STATUS_LABELS);
  cell.append(pill);
  return cell;
}

function clampPercent(value) {
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) {
    return 0;
  }
  return Math.max(0, Math.min(100, Math.round(parsed)));
}

function progressCell(job) {
  const progress = job.progress || {};
  const percent = clampPercent(progress.percent);
  const cell = document.createElement("td");
  cell.className = "progress-cell";

  const meter = document.createElement("div");
  meter.className = "progress-meter";
  meter.setAttribute("role", "progressbar");
  meter.setAttribute("aria-valuemin", "0");
  meter.setAttribute("aria-valuemax", "100");
  meter.setAttribute("aria-valuenow", String(percent));
  const fill = document.createElement("span");
  fill.style.width = `${percent}%`;
  meter.append(fill);

  const copy = document.createElement("div");
  copy.className = "progress-copy";
  const label = document.createElement("strong");
  label.textContent = progress.current_step_label || job.status_label || "任务进度";
  const value = document.createElement("span");
  value.textContent = `${percent}%`;
  copy.append(label, value);

  const message = document.createElement("p");
  message.textContent = progress.message || job.status_label || "-";

  cell.append(meter, copy, message);
  return cell;
}

function emptyRow() {
  const row = document.createElement("tr");
  const cell = document.createElement("td");
  cell.className = "empty";
  cell.colSpan = 8;
  cell.textContent = "还没有后台任务记录。";
  row.append(cell);
  return row;
}

function renderJobs(jobs) {
  const body = document.querySelector("#job-runs-body");
  if (!body) {
    return;
  }
  body.replaceChildren();
  if (!jobs.length) {
    body.append(emptyRow());
    return;
  }
  for (const job of jobs.slice(0, 8)) {
    const row = document.createElement("tr");
    row.append(
      linkCell({
        href: job.detail_url,
        label: `#${job.id}`,
        prefix: job.job_type_label || labelFor(job.job_type, ACTION_LABELS),
      }),
    );
    row.append(statusCell(job.status, job.status_label));
    row.append(progressCell(job));
    row.append(textCell(`${job.attempt_count || 0}/${job.max_attempts || 1}`));
    row.append(
      linkCell({
        href: job.cycle_url,
        label: job.cycle_id || "-",
        className: "mono",
      }),
    );
    row.append(textCell(job.heartbeat_at || job.started_at || "-"));
    row.append(textCell(job.ended_at || "-"));
    const actionCell = document.createElement("td");
    if (job.can_rerun) {
      const form = document.createElement("form");
      form.className = "inline-form";
      form.method = "post";
      form.action = job.retry_url;
      const button = document.createElement("button");
      button.className = "compact";
      button.type = "submit";
      button.textContent = "重跑";
      form.append(button);
      actionCell.append(form);
    } else {
      actionCell.textContent = "-";
      actionCell.className = "muted";
    }
    row.append(actionCell);
    body.append(row);
  }
}

function renderProgressSteps(container, steps) {
  if (!container) {
    return;
  }
  container.replaceChildren();
  for (const step of steps || []) {
    const item = document.createElement("li");
    item.className = `progress-step ${step.status || ""}`.trim();
    const dot = document.createElement("span");
    dot.className = "progress-dot";

    const body = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = step.label || step.id || "步骤";
    const message = document.createElement("p");
    message.textContent = step.message || step.updated_at || "";
    body.append(title, message);

    const value = document.createElement("span");
    value.className = "progress-step-percent";
    value.textContent = `${clampPercent(step.percent)}%`;
    item.append(dot, body, value);
    container.append(item);
  }
}

function updateJobDetail(job) {
  const progress = job.progress || {};
  const percent = clampPercent(progress.percent);
  const fill = document.querySelector("#job-progress-fill");
  const percentNode = document.querySelector("#job-progress-percent");
  const labelNode = document.querySelector("#job-progress-label");
  const messageNode = document.querySelector("#job-progress-message");
  const statusNode = document.querySelector("#job-status-pill");
  if (fill) {
    fill.style.width = `${percent}%`;
    fill.parentElement?.setAttribute("aria-valuenow", String(percent));
  }
  if (percentNode) {
    percentNode.textContent = `${percent}%`;
  }
  if (labelNode) {
    labelNode.textContent = progress.current_step_label || job.status_label || "任务进度";
  }
  if (messageNode) {
    messageNode.textContent = progress.message || job.status_label || "-";
  }
  if (statusNode) {
    statusNode.className = `pill ${job.status || ""}`.trim();
    statusNode.textContent = job.status_label || labelFor(job.status, STATUS_LABELS);
  }
  renderProgressSteps(document.querySelector("#job-progress-steps"), progress.steps || []);
}

function updateTimestamp(ok) {
  const node = document.querySelector("#jobs-last-updated");
  if (!node) {
    return;
  }
  const time = new Date().toLocaleTimeString("zh-CN", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
  node.textContent = ok ? `已自动刷新 ${time}` : `刷新失败 ${time}`;
}

function setupTocToggle() {
  const shell = document.querySelector("#dashboard-shell");
  const toggle = document.querySelector("[data-toc-toggle]");
  const label = document.querySelector("[data-toc-toggle-label]");
  if (!shell || !toggle) {
    return;
  }

  function setCollapsed(collapsed) {
    shell.classList.toggle("toc-collapsed", collapsed);
    toggle.setAttribute("aria-expanded", collapsed ? "false" : "true");
    if (label) {
      label.textContent = collapsed ? "展开目录" : "收起目录";
    }
    try {
      window.localStorage.setItem("dashboardTocCollapsed", collapsed ? "1" : "0");
    } catch {
      return;
    }
  }

  let initialCollapsed = false;
  try {
    initialCollapsed = window.localStorage.getItem("dashboardTocCollapsed") === "1";
  } catch {
    initialCollapsed = false;
  }
  setCollapsed(initialCollapsed);
  toggle.addEventListener("click", () => {
    setCollapsed(!shell.classList.contains("toc-collapsed"));
  });
}

function setupReportDialog() {
  const dialog = document.querySelector("[data-report-dialog]");
  const openButtons = document.querySelectorAll("[data-report-open]");
  const closeButtons = document.querySelectorAll("[data-report-close]");
  if (!dialog || typeof dialog.showModal !== "function") {
    return;
  }
  for (const button of openButtons) {
    button.addEventListener("click", () => {
      dialog.showModal();
    });
  }
  for (const button of closeButtons) {
    button.addEventListener("click", () => {
      dialog.close();
    });
  }
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) {
      dialog.close();
    }
  });
}

async function refreshJobs() {
  try {
    const response = await fetch("/api/jobs", {
      headers: { Accept: "application/json" },
      cache: "no-store",
    });
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }
    const payload = await response.json();
    renderJobs(payload.jobs || []);
    updateTimestamp(true);
  } catch {
    updateTimestamp(false);
  }
}

async function refreshJobDetail() {
  const panel = document.querySelector("[data-job-detail-id]");
  if (!panel) {
    return;
  }
  try {
    const response = await fetch(`/api/jobs/${panel.dataset.jobDetailId}`, {
      headers: { Accept: "application/json" },
      cache: "no-store",
    });
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }
    const payload = await response.json();
    if (payload.job) {
      updateJobDetail(payload.job);
    }
  } catch {
    return;
  }
}

if (document.querySelector("#job-runs-body")) {
  window.setTimeout(refreshJobs, 1200);
  window.setInterval(refreshJobs, 2000);
}

if (document.querySelector("[data-job-detail-id]")) {
  window.setTimeout(refreshJobDetail, 1200);
  window.setInterval(refreshJobDetail, 2000);
}

setupTocToggle();
setupReportDialog();
