const $ = (id) => document.getElementById(id);
const format = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
let account = null;
let posts = [];
let editing = null;
let draftKey = null;
let files = [];
let previews = [];

async function api(url, method = "GET", data) {
  const headers = { "X-Scheduler-Request": "1" };
  let body = data;
  if (data && !(data instanceof FormData)) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(data);
  }
  const reply = await fetch(url, { method, headers, body, cache: "no-store" });
  const result = await reply.json().catch(() => ({}));
  if (!reply.ok) {
    throw new Error(typeof result.detail === "string" ? result.detail : "Check the input and try again.");
  }
  return result;
}

function show(id, text, error = false) {
  $(id).textContent = text;
  $(id).classList.toggle("error", error);
}

function node(tag, text) {
  const element = document.createElement(tag);
  if (text) element.textContent = text;
  return element;
}

function button(label, action) {
  const item = node("button", label);
  item.type = "button";
  item.className = "button button-secondary";
  item.addEventListener("click", action);
  return item;
}

const draftActions = ["rewrite", "tone"];
const weekdays = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

function updateAIOptions() {
  const action = $("ai-action").value;
  $("ai-topic-field").hidden = draftActions.includes(action);
  $("ai-tone-field").hidden = action === "hashtags";
  $("ai-count-field").hidden = action !== "calendar";
  $("ai-topic").placeholder = action === "hashtags" ? "Leave blank to use the current draft" : "Enter a topic or theme";
}

function useAIResult(action, text) {
  const editor = $("content");
  const current = editor.value.trim();
  const append = action === "hashtags";
  const calendar = action === "calendar";
  const next = append ? [current, text].filter(Boolean).join("\n\n") : text;
  if (next.length > editor.maxLength) {
    show("ai-message", "This result would put the post over 3,000 characters.", true);
    return;
  }
  if (calendar) {
    if ((current || files.length || editing || $("date").value) &&
        !confirm("Open a new editor for this calendar draft? Any unsaved edits will be lost.")) return;
    openEditor();
  } else if (!append && current && next !== current && !confirm("Replace the current post content?")) {
    return;
  }
  editor.value = next;
  updateCount();
  editor.focus();
}

async function generateAI(event) {
  event.preventDefault();
  const action = $("ai-action").value;
  const draft = $("content").value.trim();
  const topic = $("ai-topic").value.trim();
  const text = draftActions.includes(action) ? draft : topic || (action === "hashtags" ? draft : "");
  if (!text) {
    show("ai-message", draftActions.includes(action) ? "Enter post content in the editor first." : "Enter a topic or theme.", true);
    return;
  }
  $("ai-submit").disabled = true;
  $("ai-results").replaceChildren();
  show("ai-message", "Generating with Gemini...");
  try {
    const { items } = await api("/ai/generate", "POST", {
      action, text, tone: $("ai-tone").value, count: Number($("ai-count").value),
    });
    items.forEach((item, index) => {
      const result = node("article");
      result.className = "ai-result";
      if (action === "ideas") result.append(node("h3", weekdays[index]));
      if (action === "calendar") result.append(node("h3", "Post " + (index + 1)));
      result.append(node("p", item));
      if (action === "ideas") {
        result.append(button("Use as topic", () => {
          $("ai-action").value = "post";
          updateAIOptions();
          $("ai-topic").value = item;
          $("ai-topic").focus();
        }));
      } else {
        const label = { hashtags: "Add hashtags to post", calendar: "Open as new post" }[action] || "Use in editor";
        result.append(button(label, () => useAIResult(action, item)));
      }
      $("ai-results").append(result);
    });
    show("ai-message", action === "calendar" ? "Open each draft in the editor to review and schedule it." : "");
  } catch (error) {
    show("ai-message", error.message, true);
  } finally {
    $("ai-submit").disabled = false;
  }
}

$("ai-action").addEventListener("change", updateAIOptions);
$("ai-form").addEventListener("submit", generateAI);
updateAIOptions();

const fields = {
  event: [["Event name"], ["Event date and time", "datetime-local"], ["Description"], ["Event link", "url"]],
  celebration: [["Achievement, certification, promotion, or milestone"], ["What would you like to celebrate?"]],
  job: [["Job title"], ["Company"], ["Location"], ["Description"], ["Application link", "url"]],
};

function updateType(details = {}) {
  const type = $("kind").value;
  $("details").hidden = !fields[type];
  $("detail-fields").replaceChildren();
  for (const [name, inputType] of fields[type] || []) {
    const label = node("label", name);
    label.className = "field";
    const input = node("input");
    input.type = inputType || "text";
    input.maxLength = 500;
    input.dataset.name = name;
    input.value = details[name] || "";
    label.append(input);
    $("detail-fields").append(label);
  }
  const post = posts.find((item) => item.id === editing);
  $("upload").hidden = type === "text" || Boolean(post && post.status !== "draft");
  $("files").accept = type === "document" ? ".pdf,.docx,.pptx" : type === "media" ? ".jpg,.jpeg,.png,.mp4" : ".jpg,.jpeg,.png";
  $("file-help").textContent = type === "document" ? "One PDF, DOCX, or PPTX, up to 25 MB."
    : "Up to 10 images, or one MP4 for Media. Maximum 25 MB per file.";
}

function insertDetails() {
  const lines = [];
  for (const input of $("detail-fields").querySelectorAll("input")) {
    if (!input.value.trim()) continue;
    if (!input.checkValidity() || (input.type === "url" && !/^https?:\/\//i.test(input.value))) {
      return show("editor-message", "Enter a valid http:// or https:// link.", true);
    }
    const value = input.type === "datetime-local" ? dateText(input.value) : input.value.trim();
    lines.push(input.dataset.name + ": " + value);
  }
  const text = [$("content").value.trim(), ...lines].filter(Boolean).join("\n");
  if (text.length > 3000) return show("editor-message", "The details would exceed 3,000 characters.", true);
  $("content").value = text;
  updateCount();
}

function updateCount() {
  $("count").textContent = $("content").value.length.toLocaleString() + " / 3,000";
}

function dateText(value) {
  return value ? format.format(new Date(value)) : "-";
}

function localDate(value) {
  if (!value) return "";
  const date = new Date(value);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

function attachment(name, type, url) {
  const box = node("div");
  if (type.startsWith("image/")) {
    const image = node("img");
    image.src = url;
    image.alt = name;
    box.append(image);
  }
  if (type.startsWith("video/")) {
    const video = node("video");
    video.src = url;
    video.controls = true;
    video.preload = "metadata";
    box.append(video);
  }
  const link = node("a", name);
  link.href = url;
  link.target = "_blank";
  link.rel = "noopener";
  box.append(link);
  if (/\.(docx|pptx)$/i.test(name) && url.startsWith("/attachments/")) {
    const preview = node("p");
    const toggle = button("Preview text", async () => {
      if (preview.textContent) {
        preview.textContent = "";
        toggle.textContent = "Preview text";
        return;
      }
      toggle.disabled = true;
      try {
        const result = await api(url + "/preview");
        preview.textContent = result.text || "No extractable text.";
        toggle.textContent = "Hide preview";
      } catch (error) { preview.textContent = error.message; }
      finally { toggle.disabled = false; }
    });
    box.append(toggle, preview);
  }
  return box;
}

function showFiles() {
  previews.forEach((url) => URL.revokeObjectURL(url));
  previews = [];
  $("previews").replaceChildren();
  const post = posts.find((item) => item.id === editing);
  for (const file of post?.attachments || []) {
    const box = attachment(file.name, file.media_type, "/attachments/" + file.id);
    if (post.status === "draft") {
      box.append(button("Remove", async () => {
        if (!confirm("Remove this attachment?")) return;
        try {
          await api("/attachments/" + file.id, "DELETE");
          await loadPosts();
          showFiles();
        } catch (error) { show("editor-message", error.message, true); }
      }));
    }
    $("previews").append(box);
  }
  files.forEach((file, index) => {
    const url = URL.createObjectURL(file);
    previews.push(url);
    const box = attachment(file.name, file.type, url);
    box.append(button("Remove", () => { files.splice(index, 1); showFiles(); }));
    $("previews").append(box);
  });
}

function openEditor(post = null) {
  editing = post?.id || null;
  draftKey = null;
  files = [];
  $("editor").reset();
  $("kind").value = post?.post_type || "text";
  $("content").value = post?.content || "";
  $("date").value = localDate(post?.scheduled_at);
  show("editor-title", post ? "Edit post" : "Create post");
  show("editor-message", "");
  updateType(post?.details);
  updateCount();
  showFiles();
}

async function savePost(event) {
  event.preventDefault();
  if (!account) return show("editor-message", "Connect LinkedIn to save a post.", true);
  const action = event.submitter?.value || "schedule";
  const content = $("content").value.trim();
  const type = $("kind").value;
  const date = new Date($("date").value);
  if (action !== "draft" && !content) return show("editor-message", "Enter some post content.", true);
  if (action === "schedule" && !(date > new Date())) return show("editor-message", "Choose a time in the future.", true);
  if (action === "now" && !confirm("Queue this post for public publishing now?")) return;
  const controls = [...$("editor").querySelectorAll("button, input, select, textarea"), $("clear")];
  controls.forEach((item) => { item.disabled = true; });
  show("editor-message", "Saving...");
  try {
    if (!editing) {
      draftKey ||= crypto.randomUUID();
      editing = (await api("/posts/drafts", "POST", { request_id: draftKey })).id;
    }
    while (files.length) {
      const form = new FormData();
      form.append("file", files[0]);
      await api("/posts/" + editing + "/attachments", "POST", form);
      files.shift();
    }
    const details = Object.fromEntries([...$("detail-fields").querySelectorAll("input")]
      .filter((input) => input.value.trim()).map((input) => [input.dataset.name, input.value.trim()]));
    await api("/posts/" + editing, "PATCH", { content, post_type: type, action, details,
      scheduled_at: action === "schedule" ? date.toISOString() : null });
    if (action !== "draft") openEditor();
    show("editor-message", { draft: "Draft saved.", now: "Queued for the next worker check.", schedule: "Post scheduled." }[action]);
  } catch (error) { show("editor-message", error.message, true); }
  finally {
    controls.forEach((item) => { item.disabled = false; });
    await loadPosts();
    showFiles();
  }
}

function upcoming(post) {
  return post.status === "scheduled" && new Date(post.next_retry_at || post.scheduled_at) > new Date();
}

function showPosts() {
  const count = (status) => posts.filter((post) => post.status === status).length;
  const stats = [["Total posts", posts.length], ["Scheduled", count("scheduled")], ["Published", count("published")],
    ["Failed", count("failed")], ["Drafts", count("draft")], ["Upcoming", posts.filter(upcoming).length]];
  $("stats").replaceChildren();
  if (account) {
    for (const [label, value] of stats) {
      const card = node("div");
      card.append(node("dt", label), node("dd", String(value)));
      $("stats").append(card);
    }
  }
  const filter = $("filter").value;
  const rows = posts.filter((post) => !filter || (filter === "upcoming" ? upcoming(post) : post.status === filter));
  $("rows").replaceChildren();
  $("table-wrap").hidden = !rows.length;
  show("posts-message", rows.length ? "" : account ? "No posts in this view." : "Connect LinkedIn to view your posts.");
  for (const post of rows) {
    const row = $("rows").insertRow();
    const first = row.insertCell();
    first.textContent = post.post_type + "\n" + (post.content || "Empty draft");
    for (const file of post.attachments) first.append(attachment(file.name, file.media_type, "/attachments/" + file.id));
    row.insertCell().textContent = "Created: " + dateText(post.created_at) + "\nScheduled: " + dateText(post.scheduled_at);
    const badge = node("span", post.status);
    badge.className = "status status-" + post.status;
    row.insertCell().append(badge);
    const details = row.insertCell();
    details.textContent = [
      post.retry_count ? "Retries: " + post.retry_count : "",
      post.next_retry_at ? "Next retry: " + dateText(post.next_retry_at) : "",
      post.error_message,
      post.needs_manual_verification ? "Check LinkedIn before resubmitting." : "",
    ].filter(Boolean).join("\n");
    if (/^urn:li:(share|ugcPost|activity):\d+$/.test(post.linkedin_post_id || "")) {
      const link = node("a", "View on LinkedIn");
      link.href = "https://www.linkedin.com/feed/update/" + post.linkedin_post_id + "/";
      link.target = "_blank";
      link.rel = "noopener";
      details.append(link);
    }
    const actions = row.insertCell();
    if (post.status === "draft" || (post.status === "scheduled" && !post.retry_count)) {
      actions.append(button("Edit", () => { openEditor(post); location.hash = "create"; }));
    }
    if (post.status === "draft") actions.append(button("Delete", () => postAction(post.id, "", "DELETE", "Delete this draft?")));
    if (post.status === "scheduled") actions.append(button("Cancel", () => postAction(post.id, "/cancel", "POST", "Cancel this schedule?")));
    if (post.status === "failed" && !post.needs_manual_verification) {
      actions.append(button("Retry", () => postAction(post.id, "/retry", "POST", "Queue another attempt?")));
    }
  }
}

async function postAction(id, action, method, question) {
  if (!confirm(question)) return;
  try {
    await api("/posts/" + id + action, method);
    if (editing === id) openEditor();
    await loadPosts();
  } catch (error) { show("posts-message", error.message, true); }
}

async function loadPosts() {
  if (!account || $("refresh").disabled) return;
  $("refresh").disabled = true;
  show("posts-message", "Loading posts...");
  try {
    posts = await api("/posts");
    showPosts();
  } catch (error) { show("posts-message", error.message, true); }
  finally { $("refresh").disabled = false; }
}

async function start() {
  const status = new URLSearchParams(location.search).get("linkedin");
  if (status) history.replaceState(null, "", location.pathname);
  try {
    [account] = await api("/auth/linkedin/accounts");
    $("logout").hidden = false;
    const expires = new Date(account.token_expires_at);
    show("account-note", "Account " + account.linkedin_member_id + " | Token expires " + dateText(expires));
    show("notice", expires <= new Date() ? "Your LinkedIn token expired. Reconnect before publishing." : "LinkedIn connected.");
  } catch (error) {
    show("notice", error.message, true);
    show("account-note", "Connect LinkedIn to view account settings.");
  }
  if (status === "setup") show("notice", "Set your LinkedIn credentials and callback URL in .env, then reconnect.", true);
  if (status === "failed") show("notice", "LinkedIn did not complete the connection. Try again.", true);
  showPosts();
  await loadPosts();
}

$("editor").addEventListener("submit", savePost);
$("kind").addEventListener("change", () => updateType());
$("content").addEventListener("input", updateCount);
$("insert").addEventListener("click", insertDetails);
$("clear").addEventListener("click", () => openEditor());
$("files").addEventListener("change", (event) => {
  const selected = [...event.target.files];
  if (selected.some((file) => file.size > 25 * 1024 * 1024) || files.length + selected.length > 10) {
    show("editor-message", "Choose up to 10 files, each 25 MB or smaller.", true);
  } else {
    files.push(...selected);
    showFiles();
  }
  event.target.value = "";
});
$("logout").addEventListener("click", async () => {
  try { await api("/auth/linkedin/logout", "POST"); location.reload(); }
  catch (error) { show("notice", error.message, true); }
});
$("refresh").addEventListener("click", loadPosts);
$("filter").addEventListener("change", showPosts);
for (const link of document.querySelectorAll("[data-status]")) {
  link.addEventListener("click", () => { $("filter").value = link.dataset.status; showPosts(); });
}
show("zone", "Local timezone: " + Intl.DateTimeFormat().resolvedOptions().timeZone);
openEditor();
start();
