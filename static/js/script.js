/* ==========================================================================
   LogicLens AI — Assessment Logic
   Handles: 10-min timer, question navigation, answer autosave (localStorage
   is intentionally NOT used per app design; we keep answers in memory and
   sync to the server only on final submit), and AI evaluation submission.
   ========================================================================== */

document.addEventListener("DOMContentLoaded", () => {
  const slides = document.querySelectorAll(".question-slide");
  if (slides.length === 0) return; // Not on assessment page

  const totalQuestions = slides.length;
  let currentIndex = 0;
  const answers = {}; // { qid: "answer text" }

  const prevBtn = document.getElementById("prevBtn");
  const nextBtn = document.getElementById("nextBtn");
  const submitBtn = document.getElementById("submitBtn");
  const progressFill = document.getElementById("progressFill");
  const progressLabel = document.getElementById("progressLabel");
  const timerBox = document.getElementById("timerBox");
  const loadingOverlay = document.getElementById("loadingOverlay");

  // ---------------- Answer autosave (in-memory) ----------------
  document.querySelectorAll(".answer-box").forEach((box) => {
    box.addEventListener("input", () => {
      answers[box.dataset.qid] = box.value;
    });
  });

  // ---------------- Navigation ----------------
  function showSlide(index) {
    slides.forEach((slide) => slide.classList.remove("active"));
    slides[index].classList.add("active");

    progressFill.style.width = `${((index + 1) / totalQuestions) * 100}%`;
    progressLabel.textContent = `Question ${index + 1} of ${totalQuestions}`;

    prevBtn.disabled = index === 0;

    if (index === totalQuestions - 1) {
      nextBtn.style.display = "none";
      submitBtn.style.display = "inline-block";
    } else {
      nextBtn.style.display = "inline-block";
      submitBtn.style.display = "none";
    }
  }

  prevBtn.addEventListener("click", () => {
    if (currentIndex > 0) {
      currentIndex--;
      showSlide(currentIndex);
    }
  });

  nextBtn.addEventListener("click", () => {
    if (currentIndex < totalQuestions - 1) {
      currentIndex++;
      showSlide(currentIndex);
    }
  });

  // ---------------- Timer (10 minutes) ----------------
  let secondsLeft = 10 * 60;

  function updateTimerDisplay() {
    const minutes = Math.floor(secondsLeft / 60);
    const seconds = secondsLeft % 60;
    timerBox.textContent = `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;

    if (secondsLeft <= 60) {
      timerBox.classList.add("timer-warning");
    }
  }

  const timerInterval = setInterval(() => {
    secondsLeft--;
    updateTimerDisplay();

    if (secondsLeft <= 0) {
      clearInterval(timerInterval);
      submitAssessment(); // auto-submit when time runs out
    }
  }, 1000);

  updateTimerDisplay();

  // ---------------- Submit ----------------
  submitBtn.addEventListener("click", submitAssessment);

  function submitAssessment() {
    clearInterval(timerInterval);
    loadingOverlay.style.display = "flex";

    fetch("/submit_assessment", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ answers }),
    })
      .then((res) => res.json())
      .then((data) => {
        if (data.success) {
          window.location.href = `/result/${data.result_id}`;
        } else {
          alert(data.error || "Something went wrong. Please try again.");
          loadingOverlay.style.display = "none";
        }
      })
      .catch((err) => {
        console.error(err);
        alert("Submission failed. Please check your connection and try again.");
        loadingOverlay.style.display = "none";
      });
  }
});
