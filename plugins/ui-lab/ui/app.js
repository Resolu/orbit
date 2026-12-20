/*
 * UI Lab web console (15-11).
 *
 * The page runs inside the sandboxed iframe: it never sees the Host DOM, its
 * storage or its token. Everything goes through `window.orbit`, the runtime
 * served by the Core under the reserved `__orbit__` namespace, and every
 * service is declared in the plugin manifest (`web.bridge`).
 *
 * No third-party dependency, no framework, ES2019.
 */
(function () {
  "use strict";

  var orbit = window.orbit;
  var revision = "";
  var errorBox = document.getElementById("error");

  function showError(error) {
    var code = error && error.code ? error.code : "ERROR";
    var message = error && error.message ? error.message : "Unexpected bridge error.";
    errorBox.hidden = false;
    errorBox.textContent = code + ": " + message;
  }

  function clearError() {
    errorBox.hidden = true;
    errorBox.textContent = "";
  }

  function setText(id, value) {
    var element = document.getElementById(id);
    if (element) element.textContent = String(value);
  }

  function withBusy(buttonId, task) {
    var button = document.getElementById(buttonId);
    button.disabled = true;
    return task().finally(function () {
      button.disabled = false;
    });
  }

  function renderTheme(theme) {
    if (!theme) return;
    setText("theme-mode", theme.mode || "unknown");
    setText("theme-density", theme.density || "unknown");
    setText("theme-motion", theme.reduced_motion ? "reduced" : "standard");
  }

  function loadConfig() {
    return orbit.request("config.get", {}).then(function (result) {
      var config = result.config || {};
      document.getElementById("config-greeting").value = config.greeting || "";
      document.getElementById("config-max-points").value =
        config.max_points === undefined ? "" : config.max_points;
      revision = result.revision || "";
      setText("config-revision", revision || "(none)");
    });
  }

  function subscribeToOwnEvents() {
    return orbit
      .request("events.subscribe", { pattern: "event.ui-lab.*" })
      .then(function () {
        orbit.on("event.ui-lab.counter.changed", function (data) {
          setText("event-result", "counter.changed → " + JSON.stringify(data));
        });
      });
  }

  document.getElementById("increment").addEventListener("click", function () {
    clearError();
    setText("action-result", "Running…");
    withBusy("increment", function () {
      return orbit
        .request("action.invoke", { action: "increment", args: {} })
        .then(function (result) {
          setText("action-result", "status=" + result.status + " payload=" + JSON.stringify(result.payload));
        })
        .catch(function (error) {
          setText("action-result", "failed");
          showError(error);
        });
    });
  });

  document.getElementById("notify").addEventListener("click", function () {
    clearError();
    orbit
      .request("notify.toast", { level: "success", message: "Hello from the UI Lab iframe" })
      .then(function () {
        setText("service-result", "toast accepted by the Host");
      })
      .catch(showError);
  });

  document.getElementById("confirm").addEventListener("click", function () {
    clearError();
    orbit
      .request("dialog.confirm", {
        title: "UI Lab",
        message: "Run the confirmation?",
        confirm_label: "Confirm",
        cancel_label: "Cancel",
      })
      .then(function (result) {
        setText("service-result", "confirmed=" + result.confirmed);
      })
      .catch(showError);
  });

  function saveConfig() {
    clearError();
    setText("config-result", "Saving…");
    var patch = {
      greeting: document.getElementById("config-greeting").value,
      max_points: Number(document.getElementById("config-max-points").value),
    };
    withBusy("save-config", function () {
      return orbit
        .request("config.save", { patch: patch, if_revision: revision })
        .then(function (result) {
          revision = result.revision;
          setText("config-revision", revision);
          setText("config-result", "saved (revision " + revision.slice(0, 12) + "…)");
        })
        .catch(function (error) {
          setText("config-result", "rejected");
          showError(error);
        });
    });
  }

  // The sandbox has no `allow-forms`: a native submission is blocked before
  // the submit event, so the action is a plain button click (the form stays
  // for labelling/semantics and its submit is still neutralised).
  document.getElementById("save-config").addEventListener("click", saveConfig);

  document.getElementById("config-form").addEventListener("submit", function (event) {
    event.preventDefault();
    saveConfig();
  });

  document.getElementById("api-call").addEventListener("click", function () {
    clearError();
    withBusy("api-call", function () {
      return orbit
        .request("api.request", { method: "GET", path: "/lab/v1/status" })
        .then(function (result) {
          setText("api-result", "HTTP " + result.status + "\n" + JSON.stringify(result.body, null, 2));
        })
        .catch(showError);
    });
  });

  document.getElementById("open-declarative").addEventListener("click", function () {
    clearError();
    orbit
      .request("navigate", { view_id: "ui-lab.overview" })
      .catch(showError);
  });

  if (!orbit) {
    showError({ code: "BRIDGE_UNAVAILABLE", message: "The Orbit bridge runtime is missing." });
    return;
  }

  orbit.theme.onChange(renderTheme);
  renderTheme(orbit.theme.get());

  orbit.ready
    .then(function (info) {
      setText("view-id", info.view_id || "unknown");
      renderTheme(info.theme);
      return loadConfig().then(subscribeToOwnEvents);
    })
    .catch(showError);
})();
