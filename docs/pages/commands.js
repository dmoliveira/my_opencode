const groups = [...document.querySelectorAll(".commands section")];
const filters = document.querySelector(".filters");
const search = document.querySelector(".search input");
const results = document.querySelector(".results");
const statusMessage = document.querySelector(".copy-status");
let selected = groups[0];
let clearStatus;

// Browse one source at a time, or search across every source.
function render() {
  const query = search.value.trim().toLowerCase();
  let count = 0;
  filters.hidden = Boolean(query);
  groups.forEach((group, index) => {
    const title = group.querySelector("h3");
    const button = filters.children[index];
    button.setAttribute("aria-pressed", String(group === selected));
    title.hidden = !query;
    group.querySelectorAll("li").forEach(row => {
      const text = `${title.textContent} ${row.querySelector("code").textContent} ${row.querySelector("span").textContent}`;
      row.hidden = !text.toLowerCase().includes(query);
      if (!row.hidden) count++;
    });
    group.hidden = query ? !group.querySelector("li:not([hidden])") : group !== selected;
  });
  results.textContent = !query ? "" : count
    ? `${count} match${count === 1 ? "" : "es"}`
    : "No matches. Try “review”, “task” or “cache”.";
}

async function copy(code) {
  try {
    await navigator.clipboard.writeText(code.textContent);
    statusMessage.textContent = `Copied ${code.textContent}`;
  } catch {
    // Local files and restricted browsers may not have clipboard permission.
    window.getSelection().selectAllChildren(code);
    statusMessage.textContent = "Text selected. Copy with Ctrl+C or ⌘C.";
  }
  clearTimeout(clearStatus);
  clearStatus = setTimeout(() => { statusMessage.textContent = ""; }, 2500);
}

groups.forEach(group => {
  const button = document.createElement("button");
  button.textContent = group.querySelector("h3").textContent;
  button.addEventListener("click", () => {
    selected = group;
    render();
  });
  filters.append(button);
  group.querySelectorAll("code").forEach(code => {
    const copyButton = document.createElement("button");
    copyButton.textContent = "Copy";
    copyButton.setAttribute("aria-label", `Copy ${code.textContent}`);
    copyButton.addEventListener("click", () => copy(code));
    code.parentElement.append(copyButton);
  });
});
search.addEventListener("input", render);
search.parentElement.hidden = false;

// A fragment can point to a group hidden by the current filter or search.
function showLinkedGroup() {
  const group = groups.find(item => item.id && location.hash === `#${item.id}`);
  if (group) {
    selected = group;
    search.value = "";
  }
  render();
  if (group) filters.scrollIntoView();
}
window.addEventListener("hashchange", showLinkedGroup);
showLinkedGroup();
