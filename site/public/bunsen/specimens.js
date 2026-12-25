"use strict";

const choices = document.querySelectorAll("#book-weight button");
for (const [i, button] of choices.entries()) {
  button.addEventListener("click", () => {
    for (const choice of choices) choice.setAttribute("aria-pressed", String(choice === button));
    document.querySelector(".typebook").style.setProperty("--weight-row", i);
  });
}
