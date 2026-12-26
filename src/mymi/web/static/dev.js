// Reloads the page in `mymi dev` when the blog has changed.

const { version } = document.currentScript.dataset;

// The server sends its version at once, and again after every change. So
// a change is noticed too if it came while this page was loading.
new EventSource("/dev/changes").addEventListener("message", (event) => {
  if (event.data !== version) location.reload();
});
