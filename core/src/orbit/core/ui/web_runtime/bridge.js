/*
 * Orbit web-view runtime — orbit.ui.bridge/1 (child side).
 *
 * Served by the Core under the reserved __orbit__ namespace, never by the
 * plugin. It is NOT a security boundary: the plugin can rewrite or bypass it;
 * every guarantee lives in the Host (parent) and in the Core. Its job is the
 * handshake, a small request/response helper, theme application and event
 * fan-out, with no third-party dependency (ES2019, classic script).
 */
(function (global) {
  "use strict";

  var PROTOCOL = "orbit.ui.bridge/1";
  var BRIDGE_VERSION = "1";
  var MAX_PENDING = 32;
  var REQUEST_TIMEOUT_MS = 30000;
  var NONCE_PATTERN = /(?:^#|&)orbit=([A-Za-z0-9_-]{8,128})/;

  var port = null;
  var sequence = 0;
  var pending = Object.create(null);
  var themeListeners = [];
  var eventListeners = Object.create(null);
  var currentTheme = null;
  var closed = false;

  var readyResolve;
  var readyReject;
  var ready = new Promise(function (resolve, reject) {
    readyResolve = resolve;
    readyReject = reject;
  });
  // A rejected ready promise must never become an unhandled rejection when
  // the plugin ignores it.
  ready.catch(function () {});

  function nonce() {
    var match = NONCE_PATTERN.exec(global.location.hash || "");
    return match ? match[1] : null;
  }

  function newId() {
    sequence += 1;
    return "r" + sequence + "-" + Math.random().toString(36).slice(2, 10);
  }

  function post(message) {
    if (port === null) {
      return false;
    }
    try {
      port.postMessage(message);
      return true;
    } catch (error) {
      return false;
    }
  }

  function closeWith(code, message) {
    if (closed) {
      return;
    }
    closed = true;
    var error = { code: code, message: message, retryable: false, details: {} };
    Object.keys(pending).forEach(function (id) {
      var entry = pending[id];
      delete pending[id];
      clearTimeout(entry.timer);
      entry.reject(error);
    });
    readyReject(error);
    if (port !== null) {
      try {
        port.close();
      } catch (ignored) {
        /* already closed */
      }
      port = null;
    }
  }

  function request(method, params) {
    if (closed || port === null) {
      return Promise.reject({
        code: "BRIDGE_SESSION_CLOSED",
        message: "The bridge session is closed.",
        retryable: false,
        details: {}
      });
    }
    if (Object.keys(pending).length >= MAX_PENDING) {
      return Promise.reject({
        code: "BRIDGE_RATE_LIMITED",
        message: "Too many pending bridge requests.",
        retryable: true,
        details: {}
      });
    }
    var id = newId();
    return new Promise(function (resolve, reject) {
      var timer = setTimeout(function () {
        delete pending[id];
        reject({
          code: "BRIDGE_TIMEOUT",
          message: "The bridge request timed out.",
          retryable: true,
          details: { method: method }
        });
      }, REQUEST_TIMEOUT_MS);
      pending[id] = { resolve: resolve, reject: reject, timer: timer };
      if (
        !post({
          orbit: PROTOCOL,
          id: id,
          method: method,
          params: params || {}
        })
      ) {
        clearTimeout(timer);
        delete pending[id];
        reject({
          code: "BRIDGE_SESSION_CLOSED",
          message: "The bridge session is closed.",
          retryable: false,
          details: {}
        });
      }
    });
  }

  function applyTheme(theme) {
    if (!theme || typeof theme !== "object") {
      return;
    }
    currentTheme = theme;
    var root = global.document.documentElement;
    if (typeof theme.mode === "string") {
      root.dataset.theme = theme.mode;
    }
    if (typeof theme.density === "string") {
      root.dataset.density = theme.density;
    }
    if (typeof theme.reduced_motion === "boolean") {
      root.dataset.reducedMotion = theme.reduced_motion ? "true" : "false";
    }
    if (typeof theme.contrast === "string") {
      root.dataset.contrast = theme.contrast;
    }
    var tokens = Array.isArray(theme.tokens) ? theme.tokens : [];
    var declarations = tokens
      .filter(function (token) {
        return token && typeof token.css_var === "string" && typeof token.value === "string";
      })
      .map(function (token) {
        return token.css_var + ":" + token.value + ";";
      })
      .join("");
    var style = global.document.getElementById("orbit-theme-values");
    if (style === null) {
      style = global.document.createElement("style");
      style.id = "orbit-theme-values";
      global.document.head.appendChild(style);
    }
    style.textContent = ":root{" + declarations + "}";
    themeListeners.forEach(function (listener) {
      try {
        listener(currentTheme);
      } catch (ignored) {
        /* a plugin listener never breaks the runtime */
      }
    });
  }

  function dispatchEvent(type, data) {
    var listeners = eventListeners[type];
    if (!listeners) {
      return;
    }
    listeners.slice().forEach(function (listener) {
      try {
        listener(data);
      } catch (ignored) {
        /* isolated */
      }
    });
  }

  function onPortMessage(event) {
    var data = event.data;
    if (!data || data.orbit !== PROTOCOL) {
      return;
    }
    if (data.kind === "notice") {
      if (data.method === "theme.changed") {
        applyTheme(data.params && data.params.theme);
      } else if (data.method === "event") {
        var params = data.params || {};
        dispatchEvent(params.type, params.data);
      } else if (data.method === "close") {
        closeWith("BRIDGE_SESSION_CLOSED", "The Host closed the session.");
      }
      return;
    }
    if (typeof data.id !== "string") {
      return;
    }
    var entry = pending[data.id];
    if (!entry) {
      return; // orphan response: ignored
    }
    delete pending[data.id];
    clearTimeout(entry.timer);
    if (data.ok === true) {
      entry.resolve(data.result || {});
    } else {
      entry.reject(
        data.error || {
          code: "BRIDGE_ERROR",
          message: "The bridge request failed.",
          retryable: false,
          details: {}
        }
      );
    }
  }

  function onWindowMessage(event) {
    if (event.source !== global.parent) {
      return;
    }
    var data = event.data;
    if (!data || data.orbit !== PROTOCOL || data.kind !== "accept") {
      return;
    }
    if (port !== null) {
      return; // a second accept is ignored
    }
    var expected = nonce();
    if (expected === null || data.nonce !== expected) {
      return;
    }
    var received = event.ports && event.ports[0];
    if (!received) {
      return;
    }
    port = received;
    port.onmessage = onPortMessage;
    if (typeof port.start === "function") {
      port.start();
    }
    request("ui.ready", { bridge_version: BRIDGE_VERSION }).then(
      function (result) {
        if (result && result.theme) {
          applyTheme(result.theme);
        }
        readyResolve(result || {});
      },
      function (error) {
        readyReject(error);
      }
    );
  }

  global.orbit = {
    version: BRIDGE_VERSION,
    protocol: PROTOCOL,
    ready: ready,
    request: request,
    theme: {
      get: function () {
        return currentTheme;
      },
      onChange: function (listener) {
        if (typeof listener === "function") {
          themeListeners.push(listener);
        }
        return function () {
          var index = themeListeners.indexOf(listener);
          if (index >= 0) {
            themeListeners.splice(index, 1);
          }
        };
      }
    },
    on: function (type, listener) {
      if (typeof type !== "string" || typeof listener !== "function") {
        return function () {};
      }
      (eventListeners[type] = eventListeners[type] || []).push(listener);
      return function () {
        var listeners = eventListeners[type] || [];
        var index = listeners.indexOf(listener);
        if (index >= 0) {
          listeners.splice(index, 1);
        }
      };
    },
    resize: function (height) {
      var bounded = Math.max(120, Math.min(4000, Math.round(Number(height) || 0)));
      post({
        orbit: PROTOCOL,
        kind: "notice",
        method: "ui.resize",
        params: { height: bounded }
      });
    }
  };

  global.addEventListener("message", onWindowMessage);
  global.addEventListener("pagehide", function () {
    closeWith("BRIDGE_SESSION_CLOSED", "The page is unloading.");
  });

  var initialNonce = nonce();
  if (initialNonce !== null && global.parent !== global) {
    global.parent.postMessage({ orbit: PROTOCOL, kind: "hello", nonce: initialNonce }, "*");
  } else {
    readyReject({
      code: "BRIDGE_NO_PARENT",
      message: "The bridge runtime must run inside the Orbit Host iframe.",
      retryable: false,
      details: {}
    });
  }
})(typeof window !== "undefined" ? window : this);
