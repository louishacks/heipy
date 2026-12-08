/* Peritus widget: shows one Peritus calculator on another website.
 *
 *   <script src="https://YOUR-PERITUS-SERVER/static/widget.js" data-skill="swiss-vat" data-lang="fr" async></script>
 *
 * The calculator runs in an iframe served by the Peritus server (/embed/{skill}), so the
 * host page never sees what a person types, and Peritus never sees the host page. This
 * script only creates the frame and adjusts its height to the content (the frame sends a
 * number, nothing else). Several calculators: add an element per calculator,
 *   <div data-peritus-skill="swiss-payroll" data-lang="de"></div>
 * and load the script once. Plain script, no dependency, no cookie, no tracking.
 */
(function () {
  "use strict";
  var LANGS = ["fr", "de", "it", "en"];
  var NAME = /^[a-z0-9]+(-[a-z0-9]+)*$/;
  var script = document.currentScript;
  if (!script || !script.src) return;
  var origin = new URL(script.src).origin;
  var frames = [];

  function langOf(el) {
    var lang = (el.getAttribute("data-lang") || document.documentElement.lang || "fr").slice(0, 2).toLowerCase();
    return LANGS.indexOf(lang) >= 0 ? lang : "fr";
  }

  function mount(where, skill, lang, title) {
    if (!NAME.test(skill || "")) return;
    var frame = document.createElement("iframe");
    frame.src = origin + "/embed/" + skill + "?lang=" + lang;
    frame.title = title || "Peritus · " + skill;
    frame.loading = "lazy";
    frame.referrerPolicy = "no-referrer";
    frame.setAttribute("sandbox", "allow-scripts allow-same-origin allow-forms allow-popups allow-popups-to-escape-sandbox allow-downloads");
    frame.style.cssText = "display:block;width:100%;min-height:420px;height:760px;border:0;";
    where.appendChild(frame);
    frames.push(frame);
  }

  window.addEventListener("message", function (event) {
    if (event.origin !== origin || !event.data || event.data.type !== "peritus:height") return;
    var height = Number(event.data.height);
    if (!isFinite(height) || height <= 0) return;
    for (var i = 0; i < frames.length; i++) {
      if (frames[i].contentWindow === event.source) frames[i].style.height = Math.min(Math.ceil(height), 20000) + "px";
    }
  });

  var skill = script.getAttribute("data-skill");
  if (skill) {
    var box = document.createElement("div");
    box.className = "peritus-widget";
    script.parentNode.insertBefore(box, script.nextSibling);
    mount(box, skill, langOf(script), script.getAttribute("data-title"));
  }
  var holders = document.querySelectorAll("[data-peritus-skill]");
  for (var i = 0; i < holders.length; i++) {
    if (holders[i].getAttribute("data-peritus-mounted")) continue;
    holders[i].setAttribute("data-peritus-mounted", "1");
    mount(holders[i], holders[i].getAttribute("data-peritus-skill"), langOf(holders[i]), holders[i].getAttribute("data-title"));
  }
})();
