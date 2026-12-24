document.addEventListener("DOMContentLoaded", () => {
  const timer = document.getElementById("testTimer");
  if (!timer) return;
  let remaining = Number(timer.dataset.minutes || 0) * 60;
  const form = timer.closest("section")?.querySelector("form");
  const render = () => {
    const mins = Math.floor(remaining / 60);
    const secs = remaining % 60;
    timer.textContent = `${String(mins).padStart(2,"0")}:${String(secs).padStart(2,"0")}`;
  };
  render();
  const interval = setInterval(() => {
    remaining -= 1;
    render();
    if (remaining <= 0) {
      clearInterval(interval);
      if (form) form.submit();
    }
  }, 1000);
});
