/* Choosing a topic saves it at once, and the reply being written is never lost.
   Every page also works without this file. */
const sorting = document.querySelector("[data-sorting]");
const reply = document.querySelector("#reply");

if (sorting) {
  sorting.querySelector("[data-save]").hidden = true;
  sorting.addEventListener("change", () => {
    if (!sorting.checkValidity()) return; // the topic of a doubtful message is still to be chosen
    if (reply && reply.value !== reply.defaultValue) {
      const typed = document.createElement("input");
      typed.type = "hidden";
      typed.name = "typed";
      typed.value = reply.value;
      sorting.append(typed);
    }
    sorting.requestSubmit();
  });
}

// In a long list, bring the message being read into view.
const here = document.querySelector(".opened .list [aria-current=true]");
if (here) here.scrollIntoView({ block: "nearest" });
