const form = document.querySelector("#research-form");
const questionInput = document.querySelector("#question");
const seedInput = document.querySelector("#seed-urls");
const submitButton = document.querySelector("#submit-button");
const researchPanel = document.querySelector("#research-panel");
const progress = document.querySelector("#progress");
const activityList = document.querySelector("#activity-list");
const answerCard = document.querySelector("#answer-card");
const answerElement = document.querySelector("#answer");
const sourcesList = document.querySelector("#sources-list");
const sourceCount = document.querySelector("#source-count");
const errorMessage = document.querySelector("#error-message");

const progressStages = {
  analysing: "Analysing the question",
  searching: "Searching the web",
  reviewing: "Reviewing sources",
  evidence: "Extracting evidence",
  writing: "Writing the answer",
};

function escapeHtml(value) {
  return value.replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[character]);
}

function renderMarkdown(markdown, sources) {
  const sourceById = new Map(sources.map((source) => [source.id, source]));
  const inline = (text) => escapeHtml(text)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/\*(.+?)\*/g, "<em>$1</em>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\[(S\d+)\]/g, (match, id) => {
      const source = sourceById.get(id);
      return source?.url
        ? `<a href="${escapeHtml(source.url)}" target="_blank" rel="noopener noreferrer" aria-label="Open source ${id}">[${id}]</a>`
        : match;
    });

  const lines = markdown.split(/\r?\n/);
  const output = [];
  let listType = "";
  let listItems = [];
  let paragraph = [];

  const flushParagraph = () => {
    if (paragraph.length) output.push(`<p>${inline(paragraph.join(" "))}</p>`);
    paragraph = [];
  };
  const flushList = () => {
    if (listItems.length) output.push(`<${listType}>${listItems.map((item) => `<li>${inline(item)}</li>`).join("")}</${listType}>`);
    listItems = [];
    listType = "";
  };

  for (const line of lines) {
    const heading = line.match(/^(#{1,3})\s+(.+)$/);
    const unordered = line.match(/^\s*[-*]\s+(.+)$/);
    const ordered = line.match(/^\s*\d+[.)]\s+(.+)$/);
    if (heading) {
      flushParagraph();
      flushList();
      const level = Math.min(heading[1].length + 1, 3);
      output.push(`<h${level}>${inline(heading[2])}</h${level}>`);
    } else if (unordered || ordered) {
      flushParagraph();
      const nextType = unordered ? "ul" : "ol";
      if (listType && listType !== nextType) flushList();
      listType = nextType;
      listItems.push((unordered || ordered)[1]);
    } else if (!line.trim()) {
      flushParagraph();
      flushList();
    } else {
      flushList();
      paragraph.push(line.trim());
    }
  }
  flushParagraph();
  flushList();
  return output.join("");
}

function renderSources(sources) {
  sourcesList.replaceChildren();
  for (const source of sources) {
    const item = document.createElement("li");
    const sourceId = document.createElement("span");
    sourceId.className = "source-id";
    sourceId.textContent = `[${source.id}]`;
    const details = document.createElement("div");
    const title = document.createElement("a");
    title.className = "source-title";
    title.textContent = source.title || "Untitled source";
    if (source.url) {
      title.href = source.url;
      title.target = "_blank";
      title.rel = "noopener noreferrer";
    } else {
      title.setAttribute("aria-disabled", "true");
    }
    const meta = document.createElement("span");
    meta.className = "source-meta";
    const date = source.published_date ? ` · published ${source.published_date}` : "";
    const retrieved = source.retrieved_at ? ` · retrieved ${source.retrieved_at}` : "";
    meta.textContent = `${source.domain || "Unknown domain"}${date}${retrieved}`;
    const excerpt = document.createElement("p");
    excerpt.className = "source-excerpt";
    excerpt.textContent = source.evidence_excerpt || "No readable evidence excerpt was available.";
    details.append(title, meta, excerpt);
    item.append(sourceId, details);
    sourcesList.append(item);
  }
}

function addActivity(event) {
  const entry = document.createElement("li");
  entry.className = "activity-entry";
  if (event.query) {
    entry.classList.add("activity-query");
    entry.textContent = `Search query · ${event.query}`;
  } else if (event.source) {
    entry.classList.add("activity-source");
    const source = event.source;
    entry.textContent = `Discovered [${source.id}] ${source.title || "Untitled source"} · ${source.domain || "unknown domain"}`;
  } else if (event.url) {
    entry.textContent = event.message || `Inspecting ${event.url}`;
  } else if (event.message) {
    entry.textContent = event.message;
  } else {
    return;
  }
  activityList.append(entry);
  while (activityList.children.length > 30) activityList.firstElementChild.remove();
}

function setProgress(event) {
  const stage = progressStages[event.stage] || "Researching";
  progress.classList.remove("done");
  progress.textContent = event.stage === "searching" && event.message
    ? `${stage} · ${event.message.replace(/^Discovering URLs for:\s*/, "")}`
    : event.message || stage;
  addActivity(event);
}

function renderResult(result) {
  const sources = Array.isArray(result.sources) ? result.sources : [];
  answerElement.innerHTML = renderMarkdown(result.answer || "", sources);
  renderSources(sources);
  sourceCount.textContent = `${sources.length} ${sources.length === 1 ? "source" : "sources"}`;
  answerCard.classList.remove("hidden");
  progress.classList.add("done");
  progress.textContent = "Research complete";
}

async function startResearch(question) {
  submitButton.disabled = true;
  researchPanel.classList.remove("hidden");
  answerCard.classList.add("hidden");
  errorMessage.classList.add("hidden");
  activityList.replaceChildren();
  progress.classList.remove("done");
  progress.textContent = "Analysing your question…";

  try {
    const response = await fetch("/api/research", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question,
        seed_urls: seedInput.value.split(/[\n,]/).map((url) => url.trim()).filter(Boolean).slice(0, 10),
      }),
    });
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(error.error || `Request failed (${response.status}).`);
    }
    if (!response.body) throw new Error("Your browser could not receive research progress.");

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let receivedResult = false;
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const events = buffer.split("\n\n");
      buffer = events.pop() || "";
      for (const eventText of events) {
        const line = eventText.split("\n").find((part) => part.startsWith("data: "));
        if (!line) continue;
        const event = JSON.parse(line.slice(6));
        if (event.type === "progress") setProgress(event);
        else if (event.type === "result") {
          receivedResult = true;
          renderResult(event);
        } else if (event.type === "error") {
          throw new Error(event.error || "Research failed.");
        } else {
          setProgress(event);
        }
      }
    }
    if (!receivedResult) throw new Error("The research connection ended before an answer was received.");
  } catch (error) {
    errorMessage.textContent = error.message || "Research failed. Please try again.";
    errorMessage.classList.remove("hidden");
    progress.classList.add("done");
    progress.textContent = "Research stopped";
  } finally {
    submitButton.disabled = false;
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const question = questionInput.value.trim();
  if (question) startResearch(question);
});

document.querySelectorAll(".suggestion").forEach((button) => {
  button.addEventListener("click", () => {
    questionInput.value = button.textContent;
    questionInput.focus();
  });
});
