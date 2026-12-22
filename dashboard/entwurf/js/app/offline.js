if (!window.THREE) {
  const message = document.createElement("p");
  message.className = "offline";
  message.textContent = "3D braucht Internet.";
  document.getElementById("scene").append(message);
  document.documentElement.classList.add("standalone");
}
