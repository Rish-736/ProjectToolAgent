"use strict";

const hosted = "hosted" in document.body.dataset;
const noAnswer = hosted
  ? "The website did not answer. Check your internet connection, then try again."
  : "The app did not answer. Check that its window is still open, then try again.";

// Upload without leaving the page, so chosen files are kept when one of them has a problem.
const form = document.getElementById("upload");
if (form) {
  const button = form.querySelector("button");
  const status = form.querySelector(".status");
  const say = (text, bad = false) => {
    status.textContent = text;
    status.classList.toggle("bad", bad);
  };
  const showError = (name, text) => {
    const box = document.getElementById(`${name}-error`);
    box.textContent = text;
    box.hidden = !text;
  };

  form.querySelectorAll("[data-slot]").forEach((slot) => {
    const input = slot.querySelector("input");
    input.addEventListener("change", () => showError(input.name, ""));
    slot.addEventListener("dragover", (event) => {
      event.preventDefault();
      slot.classList.add("drag");
    });
    slot.addEventListener("dragleave", () => slot.classList.remove("drag"));
    slot.addEventListener("drop", (event) => {
      event.preventDefault();
      slot.classList.remove("drag");
      if (event.dataTransfer.files.length) {
        input.files = event.dataTransfer.files;
        input.dispatchEvent(new Event("change"));
      }
    });
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const inputs = [...form.querySelectorAll("input[type=file]")];
    inputs.forEach((input) => showError(input.name, ""));
    if (!inputs.some((input) => input.files.length)) {
      say("Choose at least one document first.", true);
      return;
    }
    const size = inputs.reduce((sum, input) => sum + (input.files[0]?.size || 0), 0);
    if (Number(form.dataset.max) && size > Number(form.dataset.max)) {
      say("These files are too large for this website. Use smaller files, or the version for your own computer.", true);
      return;
    }
    button.disabled = true;
    const started = Date.now();
    const tick = () => say(`Reading your documents… ${Math.round((Date.now() - started) / 1000)} s`);
    tick();
    const timer = setInterval(tick, 1000);
    try {
      const response = await fetch(form.action, { method: "POST", body: new FormData(form) });
      const result = await response.json();
      if (result.redirect) {
        clearInterval(timer);
        say("Done. Opening the results…");
        location.assign(result.next || result.redirect);
        return;
      }
      Object.entries(result.errors || {}).forEach(([name, text]) => showError(name, text));
      clearInterval(timer);
      say(result.message || "Fix the file marked above, then try again.", true);
    } catch {
      clearInterval(timer);
      say(noAnswer, true);
    }
    button.disabled = false;
  });

  // The browser can bring this page back from its cache with the button still disabled.
  addEventListener("pageshow", () => {
    button.disabled = false;
    say("");
  });
}

// Longer jobs: show that something is happening, then open the result.
document.querySelectorAll("form[data-async]").forEach((job) => {
  const button = job.querySelector("button");
  const status = job.querySelector(".status");
  job.addEventListener("submit", async (event) => {
    event.preventDefault();
    const body = new URLSearchParams(new FormData(job));
    const started = Date.now();
    const tick = () => {
      status.textContent = `${job.dataset.async}… ${Math.round((Date.now() - started) / 1000)} s`;
    };
    button.disabled = true;
    status.classList.remove("bad");
    tick();
    const timer = setInterval(tick, 1000);
    let message = noAnswer;
    try {
      const result = await (await fetch(job.action, { method: "POST", body })).json();
      if (result.redirect) {
        clearInterval(timer);
        history.replaceState(null, "", job.dataset.next || result.redirect);
        location.reload();
        return;
      }
      message = result.message || message;
    } catch {
      // The message above already says what to do.
    }
    clearInterval(timer);
    status.textContent = message;
    status.classList.add("bad");
    button.disabled = false;
  });
});

document.querySelector("form[data-auto]")?.requestSubmit();

// Dark mode: follow the computer until the visitor chooses.
const themeButton = document.querySelector("[data-theme-button]");
if (themeButton) {
  const root = document.documentElement;
  const system = matchMedia("(prefers-color-scheme: dark)");
  const isDark = () => (root.dataset.theme ? root.dataset.theme === "dark" : system.matches);
  const label = () => {
    themeButton.textContent = isDark() ? "Light mode" : "Dark mode";
  };
  themeButton.addEventListener("click", () => {
    root.dataset.theme = isDark() ? "light" : "dark";
    try {
      localStorage.setItem("theme", root.dataset.theme);
    } catch {
      // The choice then lasts only until the next page.
    }
    label();
  });
  system.addEventListener("change", label);
  label();
}

// While tests run: show the newest output, and open the results at the end.
const live = document.querySelector("[data-live]");
if (live) {
  const status = live.querySelector(".status");
  const output = live.querySelector("pre");
  const look = async () => {
    try {
      const now = await (await fetch(live.dataset.live)).json();
      if (!now.running) {
        location.replace(location.pathname);
        return;
      }
      const place = now.folder === "." ? "the main folder" : now.folder;
      status.textContent = `Running ${now.tool} in ${place}, command ${now.number} of ${now.total}, ${now.seconds} s`;
      output.textContent = now.log || "Waiting for output…";
      output.scrollTop = output.scrollHeight;
    } catch {
      status.textContent = "The app did not answer. Check that its window is still open.";
    }
    setTimeout(look, 1000);
  };
  look();
}

document.querySelectorAll("[data-copy]").forEach((button) => {
  const source = document.getElementById(button.dataset.copy);
  const status = button.parentElement.querySelector(".status");
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(source.textContent);
      status.textContent = button.dataset.done || "Copied";
    } catch {
      // Some browsers block the modern way of copying. The older way needs the text to be visible.
      const hidden = source.closest("details");
      if (hidden) hidden.open = true;
      getSelection().selectAllChildren(source);
      status.textContent = document.execCommand("copy")
        ? button.dataset.done || "Copied"
        : "Your browser blocked copying. The text is selected: press Ctrl+C.";
    }
  });
});

// The public website shows nobody a list of projects, so the browser remembers its own.
if (hosted) {
  const key = "projects";
  const load = () => {
    try {
      return JSON.parse(localStorage.getItem(key)) || [];
    } catch {
      return [];
    }
  };
  const store = (list) => {
    try {
      localStorage.setItem(key, JSON.stringify(list.slice(0, 50)));
    } catch {
      // The browser does not allow storing. The address of the project still works.
    }
  };
  const { project, name } = document.getElementById("main").dataset;
  if (project) store([{ id: project, name }, ...load().filter((p) => p.id !== project)]);

  document.querySelectorAll("[data-forget]").forEach((job) => {
    job.addEventListener("submit", () => store(load().filter((p) => p.id !== job.dataset.forget)));
  });

  const list = document.querySelector("[data-projects]");
  const known = load().filter((p) => /^[0-9a-f]{16}$/.test(p.id));
  if (list && known.length) {
    known.forEach((p) => {
      const link = document.createElement("a");
      link.href = `/projects/${p.id}/plugins`;
      link.textContent = p.name;
      const item = document.createElement("li");
      item.append(link);
      list.append(item);
    });
    list.closest("section").hidden = false;
  }
}
