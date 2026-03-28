(function () {
  "use strict";

  function getIstHour() {
    var parts = new Intl.DateTimeFormat("en-GB", {
      timeZone: "Asia/Kolkata",
      hour: "2-digit",
      hour12: false,
    }).formatToParts(new Date());

    for (var i = 0; i < parts.length; i += 1) {
      if (parts[i].type === "hour") {
        return parseInt(parts[i].value, 10);
      }
    }
    return 12;
  }

  function getGreetingByHour(hour) {
    if (hour < 12) return "Good Morning";
    if (hour < 17) return "Good Afternoon";
    return "Good Evening";
  }

  function updateLiveGreeting() {
    var nodes = document.querySelectorAll('[data-live-greeting="true"]');
    if (!nodes.length) return;

    var hour = getIstHour();
    var greeting = getGreetingByHour(hour);

    for (var i = 0; i < nodes.length; i += 1) {
      var node = nodes[i];
      var name = node.getAttribute("data-greeting-name") || "User";
      var roleLabel = node.getAttribute("data-role-label") || "Employee";
      var roleId = node.getAttribute("data-role-id") || "N/A";

      node.textContent = greeting + ", " + name + "! (" + roleLabel + " ID: " + roleId + ")";
    }
  }

  function initLiveGreeting() {
    updateLiveGreeting();

    // Keep greeting in sync for long-running sessions.
    setInterval(updateLiveGreeting, 30000);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initLiveGreeting);
  } else {
    initLiveGreeting();
  }
})();
