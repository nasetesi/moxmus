/* 2.8.0: Android phone only — player-only chrome. Native Account screen,
   no web Settings / admin tools, hand-off for first-run setup and add-share.
   Does not run on televisions (see tv_simple.js). */
(function () {
  if (window.__msPhoneSimple) return;
  window.__msPhoneSimple = 1;
  try {
    if (window.MSAndroid && MSAndroid.isTv && MSAndroid.isTv()) return;
  } catch (e) { return; }

  var style = document.createElement("style");
  style.setAttribute("data-ms-phone-simple", "1");
  style.textContent = [
    'a[href="#/settings"]#acct-settings,',
    'a[href="#/settings/account"],',
    'a[href="#/add-share"],',
    'a[href^="#/add-share"],',
    'a[href="#/settings/system"],',
    'a[href="#/settings/email"],',
    'a[href="#/settings/libraries"],',
    'a[href="#/settings/scans"],',
    'a[href="#/settings/sharing"],',
    '#side a[data-nav="settings"],',
    '#side .navhead:last-of-type,',
    '#addlib, #addlib0, #libscan, #libselect,',
    '#fixmatch, #showart, #more, .more-wrap,',
    '#setupf { display: none !important; }'
  ].join("");
  (document.head || document.documentElement).appendChild(style);

  function openAccount() {
    try { if (window.MSAndroid && MSAndroid.openPhoneSettings) MSAndroid.openPhoneSettings(); } catch (e) {}
  }
  function openSettingsApp(dest) {
    try { if (window.MSAndroid && MSAndroid.openSettingsApp) MSAndroid.openSettingsApp(dest || "home"); } catch (e) {}
  }
  var setupAsked = 0;
  function needsSetup() {
    if (setupAsked) return;
    setupAsked = 1;
    try { if (window.MSAndroid && MSAndroid.needsSetup) MSAndroid.needsSetup(); } catch (e) {}
  }

  function onClick(e) {
    var t = e.target && e.target.closest && e.target.closest("a,button");
    if (!t) return;
    var href = t.getAttribute("href") || "";
    var tab = t.getAttribute("data-tab") || "";
    var nav = t.getAttribute("data-nav") || "";
    var id = t.id || "";
    if (tab === "settings" || nav === "settings" || id === "acct-settings" || id === "acct-account"
        || href === "#/settings" || href.indexOf("#/settings/") === 0) {
      e.preventDefault(); e.stopPropagation();
      openAccount();
      return;
    }
    if (href.indexOf("#/add-share") === 0) {
      e.preventDefault(); e.stopPropagation();
      openSettingsApp("share");
      return;
    }
    if (id === "activity") {
      e.preventDefault(); e.stopPropagation();
    }
  }

  function onHash() {
    var h = location.hash || "";
    if (h.indexOf("#/settings") === 0) {
      openAccount();
      location.hash = "#/home";
      return;
    }
    if (h.indexOf("#/add-share") === 0) {
      openSettingsApp("share");
      location.hash = "#/home";
      return;
    }
    if (/^#\/(activity|status|invites)(\/|$)/.test(h)) {
      location.hash = "#/home";
    }
  }

  function hideSetup() {
    var setup = document.getElementById("setupf");
    if (setup) needsSetup();
  }

  document.addEventListener("click", onClick, true);
  window.addEventListener("hashchange", onHash);
  hideSetup();
  onHash();

  var mo = new MutationObserver(function () {
    hideSetup();
  });
  mo.observe(document.documentElement, { childList: true, subtree: true });
})();
