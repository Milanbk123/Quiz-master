document.addEventListener("DOMContentLoaded", () => {
  const quizForm = document.getElementById("quizForm");
  if (!quizForm) return;

  const timerDisplay = document.getElementById("timerDisplay");
  const timerBar = document.getElementById("timerProgress");
  const answeredCountEl = document.getElementById("answeredCount");
  const durationMinutes = Math.min(
    10,
    Math.max(1, parseInt(quizForm.dataset.duration || "10", 10))
  );
  const totalQuestions = parseInt(quizForm.dataset.total || "0", 10);

  let remainingSeconds = durationMinutes * 60;
  const totalSeconds = remainingSeconds;
  let isSubmitting = false;

  const formatTime = (secs) => {
    const m = Math.floor(secs / 60);
    const s = secs % 60;
    return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  };

  const updateTimer = () => {
    if (timerDisplay) {
      timerDisplay.textContent = formatTime(remainingSeconds);
      if (remainingSeconds <= 60) {
        timerDisplay.classList.add("timer-warn");
      }
    }
    if (timerBar) {
      const pct = Math.max(0, (remainingSeconds / totalSeconds) * 100);
      timerBar.style.width = `${pct}%`;
    }
    if (remainingSeconds <= 0 && !isSubmitting) {
      isSubmitting = true;
      clearInterval(intervalId);
      quizForm.submit();
      return;
    }
    remainingSeconds -= 1;
  };

  updateTimer();
  const intervalId = setInterval(updateTimer, 1000);

  // Track answered questions & highlight selected options
  const radios = quizForm.querySelectorAll('input[type="radio"]');
  const syncSelectionState = () => {
    const answeredQuestions = new Set();
    radios.forEach((radio) => {
      const label = radio.closest(".option-item");
      if (label) {
        label.classList.toggle("selected", radio.checked);
      }
      if (radio.checked) {
        answeredQuestions.add(radio.name);
        const qIndex = radio.dataset.qindex;
        const dot = document.querySelector(`.q-dot[data-qindex="${qIndex}"]`);
        if (dot) dot.classList.add("answered");
      }
    });
    if (answeredCountEl) {
      answeredCountEl.textContent = `${answeredQuestions.size} / ${totalQuestions} answered`;
    }
  };

  radios.forEach((radio) => {
    radio.addEventListener("change", syncSelectionState);
  });
  syncSelectionState();

  // Smooth jump from question navigator pills
  document.querySelectorAll(".q-dot").forEach((dot) => {
    dot.addEventListener("click", () => {
      const target = document.getElementById(`question-${dot.dataset.qindex}`);
      if (target) {
        target.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    });
  });

  // Confirm if unanswered questions remain on manual submit
  quizForm.addEventListener("submit", (e) => {
    if (isSubmitting) return;
    const answered = new Set(
      Array.from(radios)
        .filter((r) => r.checked)
        .map((r) => r.name)
    );
    if (answered.size < totalQuestions && remainingSeconds > 0) {
      const proceed = window.confirm(
        `You have answered ${answered.size} of ${totalQuestions} questions. Submit quiz now?`
      );
      if (!proceed) {
        e.preventDefault();
        return;
      }
    }
    isSubmitting = true;
    clearInterval(intervalId);
  });
});
