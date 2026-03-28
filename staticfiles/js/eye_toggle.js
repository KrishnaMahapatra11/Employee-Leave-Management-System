/**
 * Password-visibility toggle — shared across all auth pages.
 *
 * Usage:
 *   <button data-toggle-password aria-controls="<inputId>" aria-label="Show password">
 *     <svg class="eye-icon eye-icon-show" …>…</svg>  <!-- shown while password is hidden -->
 *     <svg class="eye-icon eye-icon-hide" …>…</svg>  <!-- shown while password is visible -->
 *   </button>
 *
 * The button receives the [data-pw-visible] attribute while the password is
 * exposed as plain text.  login.css drives the icon swap via that attribute.
 */
(function () {
  "use strict";

  function initToggle(btn) {
    var inputId = btn.getAttribute("aria-controls");
    var input   = document.getElementById(inputId);
    if (!input) return;

    btn.addEventListener("click", function () {
      var reveal = input.type === "password";
      input.type = reveal ? "text" : "password";

      if (reveal) {
        btn.setAttribute("data-pw-visible", "");
        btn.setAttribute("aria-label", "Hide password");
      } else {
        btn.removeAttribute("data-pw-visible");
        btn.setAttribute("aria-label", "Show password");
      }
    });
  }

  function init() {
    document.querySelectorAll("[data-toggle-password]").forEach(initToggle);
  }

  /* Support both deferred and inline <script> placement. */
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
