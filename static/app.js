"use strict";

const form = document.getElementById("ask-form");
const input = document.getElementById("question");
const button = document.getElementById("ask-button");
const statusLine = document.getElementById("status");
const progress = document.getElementById("progress");
const stages = Array.from(document.querySelectorAll("#stages li"));
const answerSection = document.getElementById("answer");
const meta = document.getElementById("answer-meta");
const notice = document.getElementById("notice");
const claims = document.getElementById("claims");
const responseDisclaimer = document.getElementById("response-disclaimer");

const STAGE_TEXT = {
  retrieving: "Retrieving excerpts…",
  generating: "Generating an answer…",
  validating: "Checking every citation…",
  repairing: "Repairing a citation…",
  rendering: "Rendering the checked answer…",
  cache: "Serving a cached answer…",
};

function setBusy(busy) {
  button.disabled = busy;
  input.disabled = busy;
  button.textContent = busy ? "Working…" : "Ask";
}

function resetView() {
  progress.hidden = false;
  answerSection.hidden = true;
  notice.hidden = true;
  notice.className = "notice";
  notice.textContent = "";
  claims.replaceChildren();
  meta.textContent = "";
  responseDisclaimer.textContent = "";
  for (const item of stages) item.className = "";
}

function markStage(name) {
  const index = stages.findIndex((item) => item.dataset.stage === name);
  if (index === -1) {
    statusLine.textContent = STAGE_TEXT[name] || "Working…";
    return;
  }
  stages.forEach((item, position) => {
    item.classList.toggle("stage-done", position < index);
    item.classList.toggle("stage-active", position === index);
  });
  statusLine.textContent = STAGE_TEXT[name] || "Working…";
}

function finishStages() {
  for (const item of stages) {
    item.classList.remove("stage-active");
    item.classList.add("stage-done");
  }
}

function showNotice(message, kind) {
  notice.hidden = false;
  notice.className = `notice ${kind}`;
  notice.textContent = message;
}

function renderAnswer(payload) {
  finishStages();
  progress.hidden = true;
  answerSection.hidden = false;
  statusLine.textContent = payload.refused
    ? "Refused with a reason."
    : "Answer checked.";

  meta.textContent = [
    payload.model,
    `${payload.citations} citation${payload.citations === 1 ? "" : "s"}`,
    payload.cached ? "cached" : "fresh",
    `${payload.attempts} attempt${payload.attempts === 1 ? "" : "s"}`,
  ].join(" · ");

  if (payload.refused) {
    showNotice(payload.reason, "refusal");
  } else {
    notice.hidden = true;
  }

  for (const claim of payload.claims) {
    const item = document.createElement("li");
    const text = document.createElement("p");
    text.textContent = claim.text;
    item.append(text);

    const list = document.createElement("ul");
    list.className = "citations";

    for (const citation of claim.citations) {
      const citeItem = document.createElement("li");
      const label = document.createElement("span");
      label.className = "cite-label";

      const page = citation.page === 0 ? "unpaginated" : `p.${citation.page}`;
      let suffix = "";
      if (citation.source_status === "withdrawn") {
        suffix = " (source withdrawn)";
      } else if (citation.source_status === "partial_withdrawal_stamp") {
        suffix = " (source partially withdrawn)";
      }
      label.textContent = `[${citation.doc_id} ${page}]${suffix}`;

      const quote = document.createElement("q");
      quote.textContent = citation.quote;

      citeItem.append(label, document.createTextNode(" "), quote);
      list.append(citeItem);
    }

    item.append(list);
    claims.append(item);
  }

  responseDisclaimer.textContent = payload.disclaimer;
}

function showError(payload) {
  finishStages();
  progress.hidden = true;
  answerSection.hidden = false;
  statusLine.textContent = "Request failed.";
  meta.textContent = "";
  claims.replaceChildren();

  const message =
    payload && payload.error && payload.error.message
      ? payload.error.message
      : "The request failed. Try again.";
  showNotice(message, "error");
  responseDisclaimer.textContent =
    payload && payload.disclaimer ? payload.disclaimer : "";
}

async function readEvents(response, onEvent) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const block = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);

      let event = "message";
      let data = "";
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        else if (line.startsWith("data:")) data += line.slice(5).trim();
      }
      if (data) onEvent(event, JSON.parse(data));
      boundary = buffer.indexOf("\n\n");
    }
  }
}

async function ask(question) {
  resetView();
  setBusy(true);
  statusLine.textContent = "Starting…";

  try {
    const response = await fetch("/ask/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });

    if (!response.ok) {
      const payload = await response.json().catch(() => null);
      showError(payload);
      return;
    }

    await readEvents(response, (event, payload) => {
      if (event === "stage") markStage(payload.stage);
      else if (event === "final") renderAnswer(payload);
      else if (event === "error") showError(payload);
    });
  } catch (error) {
    showError({
      error: { message: "The connection failed before an answer arrived." },
    });
  } finally {
    setBusy(false);
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const question = input.value.trim();
  if (!question) {
    statusLine.textContent = "Enter a question first.";
    input.focus();
    return;
  }
  ask(question);
});
