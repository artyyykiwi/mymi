// What only happens in the browser: copying code, playing animations, and
// moving letters. Everything can be read without it.

const TICK = 90; // milliseconds
const ROW_STEP = 5; // the same as in letters.py
const INSIDE = "\u00b7";
const NOISE = "_gg@@MWJKLk$^-/|<>";
const REMEMBERED = "mymi: motion is paused";

const calm = matchMedia("(prefers-reduced-motion: reduce)");

// One clock for everything that moves. What moves forever can be paused.
// An animation that somebody started plays to its end.

const visible = new WeakSet();
const forever = new Map();
const playing = new Map();

const watcher = new IntersectionObserver((entries) => {
  for (const { target, isIntersecting } of entries) {
    if (isIntersecting) visible.add(target);
    else visible.delete(target);
  }
});

function tick() {
  if (document.hidden) return;
  for (const step of playing.values()) step();
  if (calm.matches || Alpine.store("motion").paused) return;
  for (const [element, step] of forever) {
    if (visible.has(element)) step();
  }
}

function start(element, step) {
  forever.set(element, step);
  watcher.observe(element);
  Alpine.store("motion").count += 1;
}

function stop(element) {
  watcher.unobserve(element);
  if (forever.delete(element)) Alpine.store("motion").count -= 1;
}

function recall() {
  // Some browsers forbid storage. Then a pause lasts for one page.
  try {
    return localStorage.getItem(REMEMBERED) === "yes";
  } catch {
    return false;
  }
}

function remember(paused) {
  try {
    localStorage.setItem(REMEMBERED, paused ? "yes" : "no");
  } catch {
    // Nothing is lost but the memory.
  }
}

// Big letters

function fill(shape, words, shift) {
  return shape.map((line, row) =>
    line.replaceAll(INSIDE, (_, column) =>
      words[(column + row * ROW_STEP + shift) % words.length]));
}

function scramble(lines, time) {
  // Every place settles at its own time, in the first second.
  return lines.map((line) => line.replace(/\S/g, (sign) =>
    Math.random() * 11 < time ? sign : NOISE[Math.floor(Math.random() * NOISE.length)]));
}

function slip(lines, time) {
  // For a moment, three rows are out of place, like on a crashed screen.
  const moment = time % 45;
  if (moment > 3) return lines;
  const first = Math.floor(time / 45) * 7 % Math.max(1, lines.length - 3);
  return lines.map((line, row) =>
    row < first || row > first + 2 ? line : moment % 2 ? `   ${line}` : line.slice(3));
}

function flow({ shape, words, glitch }, pre) {
  let time = 0;
  return () => {
    time += 1;
    let lines = fill(shape.split("\n"), words, Math.floor(time / 4));
    if (time < 11 && performance.now() < 3000) lines = scramble(lines, time);
    else if (glitch !== undefined) lines = slip(lines, time);
    pre.textContent = lines.join("\n");
  };
}

function print(element, pre) {
  // Line by line, about eight in a second. The height stays the same.
  const lines = pre.textContent.split("\n");
  let time = 0;
  playing.set(element, () => {
    time += TICK;
    const printed = Math.floor(time / 125);
    pre.textContent = lines.map((line, row) => row < printed ? line : "").join("\n");
    if (printed >= lines.length) playing.delete(element);
  });
}

// "older posts" goes away when it was used. The keyboard goes on with the
// first new post.

document.addEventListener("htmx:load", ({ target }) => {
  if (target.matches(".posts") && document.activeElement === document.body) {
    target.querySelector("h2 a").focus({ preventScroll: true });
  }
});

// If htmx can't get a part of a page, the link works like any other link.

for (const problem of ["htmx:responseError", "htmx:sendError"]) {
  document.addEventListener(problem, ({ detail }) => {
    if (detail.elt.href) location.assign(detail.elt.href);
  });
}

// Who starts to type doesn't want the topic any more that is on its way.
// It would replace the field, and the word with it.

document.addEventListener("input", ({ target }) => {
  if (target.id !== "query") return;
  for (const link of document.querySelectorAll(".topics .htmx-request")) {
    htmx.trigger(link, "htmx:abort");
  }
});

// The home pages of two themes. All drawings are in the page already.

const FAR = 30; // steps until the kiwi is hungry
const PECKS = [4, 5, 4, 5, 4, 0]; // the poses of one meal

function walk(night) {
  const poses = [...night.querySelectorAll(".bird pre")];
  const [still, windy] = night.querySelectorAll(".grass");
  const stars = [...night.querySelectorAll(".stars")];
  const style = getComputedStyle(night);
  let place = Number(style.getPropertyValue("--place"));
  let direction = 1;
  let steps = 0;
  let meal = 0;
  let time = 0;

  function show(pose) {
    const wanted = pose + (direction > 0 ? 0 : poses.length / 2);
    poses.forEach((pre, index) => { pre.hidden = index !== wanted; });
  }

  return () => {
    time += 1;
    windy.hidden = time % 24 < 16;
    still.hidden = !windy.hidden;
    stars.forEach((pre, index) => { pre.hidden = (time + index * 25) % 50 < 4; });

    // Another width after a phone was turned is no problem.
    const end = Number(style.getPropertyValue("--columns")) - 36;
    if (meal) {
      if (time % 5) return;
      meal -= 1;
      if (!meal && (place <= 0 || place >= end)) direction = place <= 0 ? 1 : -1;
      show(PECKS.at(-1 - meal));
    } else if (time % 2) {
      place = Math.max(0, Math.min(end, place + direction));
      steps += 1;
      night.style.setProperty("--place", place);
      show(Math.floor(steps / 2) % 4);
      if (steps % FAR === 0 || place === 0 || place === end) meal = PECKS.length;
    }
  };
}

function roll(pre) {
  // The lines end where they start, so they can go round and round.
  const lines = pre.textContent.split("\n");
  let time = 0;
  return () => {
    time += 1;
    if (time % 2) return;
    const shift = (time / 2) % lines[0].length;
    pre.textContent = lines.map((line) => line.slice(shift) + line.slice(0, shift)).join("\n");
  };
}

document.addEventListener("alpine:init", () => {
  Alpine.store("motion", {
    paused: recall(),
    count: 0,
    calm: calm.matches,
    toggle() {
      this.paused = !this.paused;
      remember(this.paused);
    },
  });
  calm.addEventListener("change", () => {
    Alpine.store("motion").calm = calm.matches;
  });
  // After "back", the page is as it was, but the pause can be newer.
  addEventListener("pageshow", ({ persisted }) => {
    if (persisted) Alpine.store("motion").paused = recall();
  });
  setInterval(tick, TICK);

  Alpine.data("pause", () => ({
    button: {
      ":hidden"() {
        return this.$store.motion.calm || !this.$store.motion.count;
      },
      "x-text"() {
        return this.$store.motion.paused ? "start motion" : "pause motion";
      },
      "@click"() {
        this.$store.motion.toggle();
      },
    },
  }));

  Alpine.data("letters", () => ({
    init() {
      const pre = this.$el.lastElementChild;
      if (this.$el.dataset.motion === "flow") {
        start(this.$el, flow(this.$el.dataset, pre));
      } else if (!calm.matches && pre.getBoundingClientRect().top < innerHeight) {
        print(this.$el, pre);
      }
    },
    destroy() {
      playing.delete(this.$el);
      stop(this.$el);
    },
  }));

  Alpine.data("kiwi", () => ({
    init() {
      start(this.$el, walk(this.$el));
    },
    destroy() {
      stop(this.$el);
    },
  }));

  Alpine.data("waves", () => ({
    init() {
      start(this.$el, roll(this.$el));
    },
    destroy() {
      stop(this.$el);
    },
  }));

  Alpine.data("copy", () => ({
    label: "copy",
    button: {
      ":hidden"() {
        // Browsers only have it on pages with https.
        return !navigator.clipboard;
      },
      "x-text"() {
        return this.label;
      },
      async "@click"() {
        await navigator.clipboard.writeText(this.$refs.code.textContent);
        this.label = "copied";
        setTimeout(() => { this.label = "copy"; }, 2000);
      },
    },
  }));

  Alpine.data("frames", () => ({
    frame: 0,
    init() {
      this.frame = this.all().length - 1;
    },
    destroy() {
      playing.delete(this.$root);
    },
    all() {
      return [...this.$root.querySelectorAll(".frames pre")];
    },
    show(number) {
      this.frame = number;
      const frames = this.all();
      frames.forEach((pre, index) => { pre.hidden = index !== number; });
      const { caption } = frames[number].dataset;
      // Screen readers read it out again if it is set again.
      if (this.$refs.caption.textContent !== caption) this.$refs.caption.textContent = caption;
    },
    play() {
      const last = this.all().length - 1;
      if (calm.matches) return this.show(last);
      const pause = 1000 / Number(this.$root.dataset.fps);
      let time = 0;
      this.show(0);
      playing.set(this.$root, () => {
        time += TICK;
        const next = Math.min(last, Math.floor(time / pause));
        if (next !== this.frame) this.show(next);
        if (next === last) playing.delete(this.$root);
      });
    },
    button: {
      ":hidden"() {
        return false;
      },
      "@click"() {
        if ("step" in this.$root.dataset) this.show((this.frame + 1) % this.all().length);
        else this.play();
      },
    },
  }));
});
