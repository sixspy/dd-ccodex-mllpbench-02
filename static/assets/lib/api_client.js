(function () {
  async function request(path, options) {
    const opts = options || {};
    const headers = Object.assign({ "Content-Type": "application/json" }, opts.headers || {});
    if (state.token) {
      headers.Authorization = "Bearer " + state.token;
    }
    const res = await fetch(path, Object.assign({}, opts, { headers }));
    if (res.status === 401) {
      state.token = "";
      localStorage.removeItem("mllpbench_token");
    }
    const data = await res.json().catch(function () {
      return {};
    });
    return { status: res.status, data: data };
  }

  const state = { token: localStorage.getItem("mllpbench_token") || "" };

  window.MllpApi = {
    getToken: function () {
      return state.token;
    },
    setToken: function (token) {
      state.token = token || "";
      if (state.token) {
        localStorage.setItem("mllpbench_token", state.token);
      }
    },
    login: function (login, password) {
      return request("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ login: login, password: password }),
      });
    },
    me: function () {
      return request("/api/auth/me");
    },
    segCatalog: function () {
      return request("/api/seg_catalog");
    },
    messages: function (status) {
      const q = status ? "?status=" + encodeURIComponent(status) : "";
      return request("/api/messages" + q);
    },
    rejects: function () {
      return request("/api/rejects");
    },
    queueStats: function () {
      return request("/api/queue/stats");
    },
    samples: function () {
      return request("/api/ingest/samples");
    },
    ingestText: function (text, facility) {
      return request("/api/ingest/text", {
        method: "POST",
        body: JSON.stringify({ text: text, source_facility: facility || "LAB" }),
      });
    },
    ingestBytes: function (b64, facility) {
      return request("/api/ingest/bytes", {
        method: "POST",
        body: JSON.stringify({ b64: b64, source_facility: facility || "LAB" }),
      });
    },
    ingestSample: function (name, facility) {
      return request("/api/ingest/sample_mllp", {
        method: "POST",
        body: JSON.stringify({ name: name || "ML-DEB-02", source_facility: facility || "LAB" }),
      });
    },
    ingestSampleOru: function () {
      return request("/api/ingest/sample_oru", { method: "POST", body: "{}" });
    },
    archive: function () {
      return request("/api/archive");
    },
    routerProfiles: function () {
      return request("/api/router/profiles");
    },
  };
})();
