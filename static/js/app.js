"use strict";

function showAlert(el, message, type = "error") {
  if (!el) return;
  el.textContent = message;
  el.classList.remove("hidden", "alert-error", "alert-info", "alert-warn", "alert-success");
  el.classList.add(`alert-${type}`);
}

function hideEl(el) {
  if (el) el.classList.add("hidden");
}

function showEl(el) {
  if (el) el.classList.remove("hidden");
}

async function apiFetch(url, options = {}) {
  const response = await fetch(url, {
    credentials: "same-origin",
    ...options,
  });
  let data = null;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    data = await response.json();
  }
  if (!response.ok) {
    const detail =
      (data && (data.detail || data.message)) ||
      `Request failed (${response.status}). Please try again.`;
    const err = new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
    err.status = response.status;
    throw err;
  }
  return data;
}

function createSummaryBox(title, items) {
  const box = document.createElement("div");
  box.className = "summary-box";
  const heading = document.createElement("h3");
  heading.textContent = title;
  box.appendChild(heading);

  if (!items || items.length === 0) {
    const empty = document.createElement("p");
    empty.className = "muted";
    empty.textContent = "Not listed in resume";
    box.appendChild(empty);
    return box;
  }

  const list = document.createElement("ul");
  list.className = "bullet-list";
  items.forEach((item) => {
    const li = document.createElement("li");
    li.textContent = item;
    list.appendChild(li);
  });
  box.appendChild(list);
  return box;
}

function initWelcomePage() {
  const form = document.getElementById("candidate-form");
  const errorEl = document.getElementById("setup-error");
  const submitBtn = document.getElementById("setup-submit-btn");
  const roleInput = document.getElementById("target-role");

  document.querySelectorAll(".role-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      roleInput.value = chip.dataset.role || "";
      roleInput.focus();
    });
  });

  if (!form) return;
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    hideEl(errorEl);

    const name = document.getElementById("candidate-name").value.trim();
    const targetRole = roleInput.value.trim();
    const consent = document.getElementById("privacy-consent").checked;

    if (name.length < 2 || name.length > 80) {
      showAlert(errorEl, "Please enter a candidate name between 2 and 80 characters.");
      return;
    }
    if (targetRole.length < 2 || targetRole.length > 120) {
      showAlert(errorEl, "Please enter a target job role between 2 and 120 characters.");
      return;
    }
    if (!consent) {
      showAlert(errorEl, "Please confirm the privacy & AI processing notice before continuing.");
      return;
    }

    submitBtn.disabled = true;
    try {
      const candidate = await apiFetch("/api/v1/candidates", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name,
          target_role: targetRole,
          privacy_consent: consent,
        }),
      });
      window.location.href = `/resume?candidate_id=${encodeURIComponent(candidate.id)}`;
    } catch (err) {
      showAlert(errorEl, err.message);
      submitBtn.disabled = false;
    }
  });
}

function initResumePage(candidateId) {
  const form = document.getElementById("resume-form");
  const fileInput = document.getElementById("resume-file");
  const uploadBtn = document.getElementById("upload-btn");
  const errorEl = document.getElementById("resume-error");
  const loadingEl = document.getElementById("resume-loading");
  const summaryPanel = document.getElementById("resume-summary-panel");
  const summaryContent = document.getElementById("resume-summary-content");
  const proceedLink = document.getElementById("proceed-mode-link");
  const reuploadBtn = document.getElementById("reupload-btn");

  if (!form) return;

  reuploadBtn?.addEventListener("click", () => {
    hideEl(summaryPanel);
    showEl(form);
    fileInput.value = "";
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    hideEl(errorEl);
    const file = fileInput.files && fileInput.files[0];
    if (!file) {
      showAlert(errorEl, "Please choose a PDF resume file.");
      return;
    }

    const formData = new FormData();
    formData.append("candidate_id", candidateId);
    formData.append("file", file);

    uploadBtn.disabled = true;
    showEl(loadingEl);

    try {
      const res = await apiFetch("/api/v1/resumes/upload", {
        method: "POST",
        body: formData,
      });

      const p = res.profile || {};
      const seenSkills = new Set();
      const mergedSkills = [...(p.skills || []), ...(p.technologies || [])].filter((item) => {
        const key = String(item || "").trim().toLowerCase();
        if (!key || seenSkills.has(key)) return false;
        seenSkills.add(key);
        return true;
      });
      summaryContent.innerHTML = "";
      summaryContent.appendChild(createSummaryBox("Skills & Technologies", mergedSkills.slice(0, 12)));
      summaryContent.appendChild(
        createSummaryBox(
          "Projects",
          (p.projects || []).map((proj) => `${proj.name}: ${proj.description}`.trim())
        )
      );
      summaryContent.appendChild(
        createSummaryBox(
          "Education",
          (p.education || []).map((ed) => [ed.degree, ed.institution, ed.year].filter(Boolean).join(" — "))
        )
      );
      summaryContent.appendChild(
        createSummaryBox(
          "Experience / Internships",
          (p.experience || []).map((exp) => [exp.title, exp.organization, exp.duration].filter(Boolean).join(" · "))
        )
      );

      if (p.summary_notes) {
        const notesBox = createSummaryBox("Summary", [p.summary_notes]);
        summaryContent.appendChild(notesBox);
      }

      proceedLink.href = `/mode?candidate_id=${encodeURIComponent(candidateId)}&resume_id=${encodeURIComponent(res.id)}`;
      hideEl(form);
      showEl(summaryPanel);
    } catch (err) {
      showAlert(errorEl, err.message);
    } finally {
      hideEl(loadingEl);
      uploadBtn.disabled = false;
    }
  });
}

function initModePage() {
  const form = document.getElementById("mode-form");
  const errorEl = document.getElementById("mode-error");
  const loadingEl = document.getElementById("mode-loading");
  const startBtn = document.getElementById("start-interview-btn");
  if (!form) return;

  const personaSelect = document.getElementById("interviewer-persona-select");
  if (personaSelect) {
    const saved = localStorage.getItem("ai_interviewer_name");
    if (saved === "Rihana" || saved === "Tharun") {
      personaSelect.value = saved;
    }
  }

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    hideEl(errorEl);

    const candidateId = form.dataset.candidateId;
    const resumeId = form.dataset.resumeId || null;
    const difficulty = document.getElementById("difficulty-select").value;
    const questionLimit = parseInt(document.getElementById("question-limit-select").value, 10);
    const modeInput = form.querySelector('input[name="interview_mode"]:checked');
    const interviewMode = modeInput ? modeInput.value : "text";
    if (personaSelect) {
      localStorage.setItem("ai_interviewer_name", personaSelect.value);
    }

    startBtn.disabled = true;
    showEl(loadingEl);

    try {
      const session = await apiFetch("/api/v1/interviews", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          candidate_id: candidateId,
          resume_id: resumeId,
          interview_mode: interviewMode,
          difficulty,
          question_limit: questionLimit,
        }),
      });
      window.location.href = `/interview/${encodeURIComponent(session.id)}`;
    } catch (err) {
      showAlert(errorEl, err.message);
      hideEl(loadingEl);
      startBtn.disabled = false;
    }
  });
}

function initInterviewPage(initialSession) {
  let session = initialSession;

  const progressBadge = document.getElementById("progress-badge");
  const progressFill = document.getElementById("progress-fill");
  const modeBadge = document.getElementById("mode-badge");
  const transcriptLog = document.getElementById("transcript-log");
  const questionCard = document.getElementById("current-question-card");
  const qCatBadge = document.getElementById("q-category-badge");
  const qFollowupBadge = document.getElementById("q-followup-badge");
  const qText = document.getElementById("q-text");
  const answerForm = document.getElementById("answer-form");
  const answerInput = document.getElementById("answer-input");
  const submitBtn = document.getElementById("submit-answer-btn");
  const skipBtn = document.getElementById("skip-question-btn");
  const loadingEl = document.getElementById("interview-loading");
  const loadingText = document.getElementById("interview-loading-text");
  const errorEl = document.getElementById("interview-error");
  const readyFinishBox = document.getElementById("ready-to-finish-box");
  const retryNextBox = document.getElementById("retry-next-box");
  const retryNextBtn = document.getElementById("retry-next-btn");
  const generateReportBtn = document.getElementById("generate-report-btn");

  const finishEarlyBtn = document.getElementById("finish-early-btn");
  const finishModal = document.getElementById("finish-modal");
  const cancelFinishBtn = document.getElementById("cancel-finish-btn");
  const confirmFinishBtn = document.getElementById("confirm-finish-btn");

  const videoPanel = document.getElementById("video-panel");
  const videoConsentBox = document.getElementById("video-consent-box");
  const launchVideoBtn = document.getElementById("launch-video-btn");
  const videoStatus = document.getElementById("video-status");
  const videoFallbackBanner = document.getElementById("video-fallback-banner");
  const videoFallbackText = document.getElementById("video-fallback-text");
  const confirmFallbackBtn = document.getElementById("confirm-fallback-btn");
  const videoStage = document.getElementById("video-stage");
  const bpFrame = document.getElementById("beyond-presence-frame");
  const switchToTextBtn = document.getElementById("switch-to-text-btn");
  const videoFallbackTextBtn = document.getElementById("video-fallback-text-btn");
  const leaveVideoBtn = document.getElementById("leave-video-btn");

  const chatScroll = document.getElementById("wa-chat-scroll");
  const personaStatusEl = document.getElementById("wa-persona-status");
  const personaSelectEl = document.getElementById("wa-persona-select");
  const currentTimeEl = document.getElementById("q-current-time");

  function getInterviewerName() {
    const stored = localStorage.getItem("ai_interviewer_name");
    return stored === "Tharun" ? "Tharun" : "Rihana";
  }

  function applyInterviewerPersona(name) {
    const aiName = name === "Tharun" ? "Tharun" : "Rihana";
    localStorage.setItem("ai_interviewer_name", aiName);
    if (personaSelectEl) personaSelectEl.value = aiName;
    if (personaStatusEl) personaStatusEl.textContent = `${aiName} (Online)`;
    if (currentTimeEl) currentTimeEl.textContent = `${aiName} · Now`;
  }

  personaSelectEl?.addEventListener("change", () => {
    applyInterviewerPersona(personaSelectEl.value);
    renderSession();
  });

  function formatBubbleTime(isoString) {
    if (!isoString) return "";
    const d = new Date(isoString);
    if (Number.isNaN(d.getTime())) return "";
    return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }

  function renderSession() {
    progressBadge.textContent = `Question ${session.current_main_index} of ${session.question_limit}`;
    const pct = Math.min(100, Math.round((session.current_main_index / session.question_limit) * 100));
    progressFill.style.width = `${pct}%`;
    modeBadge.textContent = session.interview_mode === "video" ? "Video Avatar Mode" : "Text Mode";

    const aiName = getInterviewerName();
    applyInterviewerPersona(aiName);

    transcriptLog.innerHTML = "";
    (session.turns || []).forEach((t) => {
      if (!t.answered_at) return;

      // Incoming AI Question Bubble (Left / White)
      const qRow = document.createElement("div");
      qRow.className = "wa-row wa-row-ai";
      const qBubble = document.createElement("div");
      qBubble.className = "wa-bubble wa-bubble-ai";

      const qMeta = document.createElement("div");
      qMeta.className = "wa-bubble-meta";
      const qTag = document.createElement("span");
      qTag.className = "wa-cat-tag";
      qTag.textContent = t.is_followup
        ? `Q${t.question_number} Follow-up · ${t.question_category.replace(/_/g, " ")}`
        : `Q${t.question_number} · ${t.question_category.replace(/_/g, " ")}`;
      qMeta.appendChild(qTag);

      const qTextEl = document.createElement("p");
      qTextEl.className = "wa-bubble-text";
      qTextEl.textContent = t.question_text;

      const qTime = document.createElement("span");
      qTime.className = "wa-time";
      qTime.textContent = `${aiName} · ${formatBubbleTime(t.created_at)}`;

      qBubble.appendChild(qMeta);
      qBubble.appendChild(qTextEl);
      qBubble.appendChild(qTime);
      qRow.appendChild(qBubble);
      transcriptLog.appendChild(qRow);

      // Outgoing Candidate Answer Bubble (Right / Blue)
      const aRow = document.createElement("div");
      aRow.className = "wa-row wa-row-user";
      const aBubble = document.createElement("div");
      aBubble.className = "wa-bubble wa-bubble-user";

      const aTextEl = document.createElement("p");
      aTextEl.className = "wa-bubble-text";
      aTextEl.textContent = t.answer_text || "";

      const aTime = document.createElement("span");
      aTime.className = "wa-time";
      const timeLabel = formatBubbleTime(t.answered_at);
      aTime.textContent = timeLabel ? `${timeLabel} ✓✓` : "Sent ✓✓";

      aBubble.appendChild(aTextEl);
      aBubble.appendChild(aTime);
      aRow.appendChild(aBubble);
      transcriptLog.appendChild(aRow);
    });

    if (session.current_turn) {
      qCatBadge.textContent = `Q${session.current_turn.question_number} · ${session.current_turn.question_category.replace(/_/g, " ")}`;
      if (session.current_turn.is_followup) {
        showEl(qFollowupBadge);
      } else {
        hideEl(qFollowupBadge);
      }
      qText.textContent = session.current_turn.question_text;
      showEl(questionCard);
      showEl(answerForm);
      hideEl(retryNextBox);
      hideEl(readyFinishBox);
    } else if (session.current_main_index < session.question_limit) {
      hideEl(questionCard);
      hideEl(answerForm);
      showEl(retryNextBox);
      hideEl(readyFinishBox);
    } else {
      hideEl(questionCard);
      hideEl(answerForm);
      hideEl(retryNextBox);
      showEl(readyFinishBox);
    }

    if (chatScroll) {
      chatScroll.scrollTop = chatScroll.scrollHeight;
    }
  }

  async function refreshSessionState() {
    session = await apiFetch(`/api/v1/interviews/${encodeURIComponent(session.id)}`);
    renderSession();
  }

  async function handleAnswer(skip = false) {
    if (!session.current_turn) return;
    hideEl(errorEl);
    const text = answerInput.value.trim();
    if (!skip && !text) {
      showAlert(errorEl, "Please type your answer or click Skip Question.");
      answerInput.focus();
      return;
    }

    submitBtn.disabled = true;
    skipBtn.disabled = true;
    loadingText.textContent = `${getInterviewerName()} is Typing...`;
    showEl(loadingEl);

    try {
      const res = await apiFetch(`/api/v1/interviews/${encodeURIComponent(session.id)}/answer`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          turn_id: session.current_turn.id,
          answer_text: skip ? "" : text,
          skip,
        }),
      });
      answerInput.value = "";
      await refreshSessionState();
      if (res.is_finished) {
        hideEl(answerForm);
        showEl(readyFinishBox);
      } else {
        answerInput.focus();
      }
    } catch (err) {
      showAlert(errorEl, err.message);
      await refreshSessionState().catch(() => {});
    } finally {
      hideEl(loadingEl);
      submitBtn.disabled = false;
      skipBtn.disabled = false;
    }
  }

  async function triggerFinishAndEvaluate() {
    hideEl(errorEl);
    hideEl(finishModal);
    loadingText.textContent = `${getInterviewerName()} is Typing...`;
    showEl(loadingEl);
    if (generateReportBtn) generateReportBtn.disabled = true;
    if (confirmFinishBtn) confirmFinishBtn.disabled = true;

    try {
      await apiFetch(`/api/v1/interviews/${encodeURIComponent(session.id)}/finish`, {
        method: "POST",
      });
      window.location.href = `/results/${encodeURIComponent(session.id)}`;
    } catch (err) {
      showAlert(errorEl, err.message);
      hideEl(loadingEl);
      if (generateReportBtn) generateReportBtn.disabled = false;
      if (confirmFinishBtn) confirmFinishBtn.disabled = false;
    }
  }

  async function switchToTextMode() {
    try {
      session = await apiFetch(`/api/v1/interviews/${encodeURIComponent(session.id)}/switch-mode`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ target_mode: "text" }),
      });
      hideEl(videoPanel);
      hideEl(switchToTextBtn);
      renderSession();
    } catch (err) {
      showAlert(errorEl, err.message);
    }
  }

  launchVideoBtn?.addEventListener("click", async () => {
    hideEl(errorEl);
    hideEl(videoFallbackBanner);
    showAlert(videoStatus, "Initializing Beyond Presence AI avatar session…", "info");
    launchVideoBtn.disabled = true;

    try {
      // Request browser media only after user clicks consent button
      if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
        try {
          const stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
          stream.getTracks().forEach((t) => t.stop());
        } catch (mediaErr) {
          hideEl(videoStatus);
          videoFallbackText.textContent =
            "Microphone access was denied or unavailable. Please enable microphone permissions in your browser settings or switch to Text Interview mode.";
          showEl(videoFallbackBanner);
          launchVideoBtn.disabled = false;
          return;
        }
      }

      const data = await apiFetch("/api/v1/video/sessions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: session.id,
          consent_acknowledged: true,
        }),
      });

      hideEl(videoStatus);
      if (data.available && data.embed_url) {
        bpFrame.src = data.embed_url;
        hideEl(videoConsentBox);
        showEl(videoStage);
      } else {
        videoFallbackText.textContent = data.message || "Video avatar is unavailable. Please switch to Text Mode.";
        showEl(videoFallbackBanner);
        launchVideoBtn.disabled = false;
      }
    } catch (err) {
      hideEl(videoStatus);
      videoFallbackText.textContent = err.message;
      showEl(videoFallbackBanner);
      launchVideoBtn.disabled = false;
    }
  });

  switchToTextBtn?.addEventListener("click", switchToTextMode);
  videoFallbackTextBtn?.addEventListener("click", switchToTextMode);
  confirmFallbackBtn?.addEventListener("click", switchToTextMode);
  leaveVideoBtn?.addEventListener("click", switchToTextMode);

  answerForm?.addEventListener("submit", (e) => {
    e.preventDefault();
    handleAnswer(false);
  });
  answerInput?.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleAnswer(false);
    }
  });
  retryNextBtn?.addEventListener("click", async () => {
    hideEl(errorEl);
    retryNextBtn.disabled = true;
    loadingText.textContent = `${getInterviewerName()} is Typing...`;
    showEl(loadingEl);
    try {
      session = await apiFetch(`/api/v1/interviews/${encodeURIComponent(session.id)}/next`, {
        method: "POST",
      });
      renderSession();
      answerInput.focus();
    } catch (err) {
      showAlert(errorEl, err.message);
    } finally {
      hideEl(loadingEl);
      retryNextBtn.disabled = false;
    }
  });
  skipBtn?.addEventListener("click", () => handleAnswer(true));
  generateReportBtn?.addEventListener("click", triggerFinishAndEvaluate);

  finishEarlyBtn?.addEventListener("click", () => showEl(finishModal));
  cancelFinishBtn?.addEventListener("click", () => hideEl(finishModal));
  confirmFinishBtn?.addEventListener("click", triggerFinishAndEvaluate);

  renderSession();
}

function initResultsPage() {
  const deleteBtn = document.getElementById("delete-session-btn");
  const alertEl = document.getElementById("results-alert");
  if (!deleteBtn) return;

  deleteBtn.addEventListener("click", async () => {
    const confirmed = window.confirm(
      "Permanently delete this interview session, transcript, and report?"
    );
    if (!confirmed) return;

    const sessionId = deleteBtn.dataset.sessionId;
    deleteBtn.disabled = true;
    try {
      await apiFetch(`/api/v1/interviews/${encodeURIComponent(sessionId)}`, {
        method: "DELETE",
      });
      window.location.href = "/";
    } catch (err) {
      showAlert(alertEl, err.message);
      deleteBtn.disabled = false;
    }
  });
}

async function triggerDemoLogin(goToDashboard = false, errorEl = null) {
  try {
    const data = await apiFetch("/api/v1/auth/demo", { method: "POST" });
    window.location.href = goToDashboard ? "/" : (data.redirect_url || "/");
  } catch (err) {
    if (errorEl) {
      showAlert(errorEl, err.message);
    } else {
      window.alert(err.message);
    }
  }
}

function initLoginPage() {
  const form = document.getElementById("login-form");
  const errorEl = document.getElementById("login-error");
  const submitBtn = document.getElementById("login-submit-btn");
  const heroDemoBtn = document.getElementById("hero-demo-btn");
  const cardDemoBtn = document.getElementById("card-demo-btn");
  const dashDemoBtn = document.getElementById("demo-dashboard-btn");

  heroDemoBtn?.addEventListener("click", () => {
    heroDemoBtn.disabled = true;
    triggerDemoLogin(true, errorEl);
  });
  cardDemoBtn?.addEventListener("click", () => {
    cardDemoBtn.disabled = true;
    triggerDemoLogin(false, errorEl);
  });
  dashDemoBtn?.addEventListener("click", () => {
    dashDemoBtn.disabled = true;
    triggerDemoLogin(true, errorEl);
  });

  if (!form) return;
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    hideEl(errorEl);

    const name = document.getElementById("login-name").value.trim();
    const email = document.getElementById("login-email").value.trim();
    const accountType = document.getElementById("login-role").value;

    if (name.length < 2 || name.length > 80) {
      showAlert(errorEl, "Please enter a name between 2 and 80 characters.");
      return;
    }

    submitBtn.disabled = true;
    try {
      const res = await apiFetch("/api/v1/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name,
          email,
          account_type: accountType,
        }),
      });
      window.location.href = res.redirect_url || "/";
    } catch (err) {
      showAlert(errorEl, err.message);
      submitBtn.disabled = false;
    }
  });
}

document.addEventListener("DOMContentLoaded", () => {
  const headerDemoBtn = document.getElementById("header-demo-btn");
  const headerLogoutBtn = document.getElementById("header-logout-btn");

  headerDemoBtn?.addEventListener("click", () => {
    headerDemoBtn.disabled = true;
    triggerDemoLogin(true);
  });

  headerLogoutBtn?.addEventListener("click", async () => {
    headerLogoutBtn.disabled = true;
    try {
      const res = await apiFetch("/api/v1/auth/logout", { method: "POST" });
      window.location.href = res.redirect_url || "/login";
    } catch {
      window.location.href = "/login";
    }
  });
});
