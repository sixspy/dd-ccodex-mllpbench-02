(function () {
  window.InboundHallView = {
    props: ["tokenReady"],
    emits: ["ingested"],
    data: function () {
      return {
        payload: "",
        facility: "LAB",
        busy: false,
        lastReport: null,
        lastFraming: null,
        hexPreview: "",
        samples: [],
        sampleName: "ML-DEB-02",
        queue: null,
        error: "",
      };
    },
    mounted: function () {
      this.refreshQueue();
      this.loadSamples();
    },
    methods: {
      refreshQueue: async function () {
        const res = await window.MllpApi.queueStats();
        if (res.status === 200) {
          this.queue = res.data;
        }
      },
      loadSamples: async function () {
        const res = await window.MllpApi.samples();
        if (res.status === 200) {
          this.samples = res.data.samples || [];
          const pick = this.samples.filter(function (row) {
            return row.default;
          })[0];
          if (pick) {
            this.sampleName = pick.name;
          }
        }
      },
      submit: async function () {
        if (!this.payload.trim()) {
          return;
        }
        this.busy = true;
        this.error = "";
        const res = await window.MllpApi.ingestText(this.payload, this.facility);
        this.busy = false;
        if (res.status === 200 && res.data.report) {
          this.lastReport = res.data.report;
          this.lastFraming = res.data.framing || null;
          this.$emit("ingested");
          this.refreshQueue();
        } else {
          this.error = "提交失败";
        }
      },
      injectSample: async function () {
        this.busy = true;
        this.error = "";
        const res = await window.MllpApi.ingestSample(this.sampleName, this.facility);
        this.busy = false;
        if (res.status === 200 && res.data.ok) {
          const reports = res.data.reports || [];
          this.lastReport = reports[0] || null;
          this.lastFraming = res.data.framing || null;
          this.hexPreview = res.data.hex_preview || "";
          this.$emit("ingested");
          this.refreshQueue();
        } else {
          this.error = (res.data && res.data.error) || "样本注入失败";
        }
      },
      loadSample: async function () {
        this.busy = true;
        const res = await window.MllpApi.ingestSampleOru();
        this.busy = false;
        if (res.data && res.data.payload_text) {
          this.payload = res.data.payload_text;
          this.lastReport = res.data.report;
          this.lastFraming = null;
          this.$emit("ingested");
          this.refreshQueue();
        }
      },
    },
    template: `
    <section class="panel inbound-hall">
      <header>
        <h2>入站大厅</h2>
        <p class="muted">粘贴 HL7 文本或注入 MLLP 字节样本；帧尾切分先于 HL7 落册。</p>
      </header>
      <div class="queue-banner" v-if="queue">
        在途深度：{{ queue.depth }}
        <span :class="queue.soft_green ? 'pill ok' : 'pill warn'">软阈 {{ queue.soft_limit }}</span>
      </div>
      <label>发送设施</label>
      <select v-model="facility">
        <option value="LAB">检验 LAB</option>
        <option value="REG">挂号 REG</option>
        <option value="RIS">放射 RIS</option>
      </select>
      <label>粘连字节样本</label>
      <div class="actions">
        <select v-model="sampleName">
          <option v-for="s in samples" :key="s.name" :value="s.name">
            {{ s.name }}{{ s.default ? '（题面样本）' : '' }}
          </option>
        </select>
        <button :disabled="busy" @click="injectSample">注入 MLLP 字节样本</button>
      </div>
      <label>HL7 载荷</label>
      <textarea v-model="payload" rows="10" placeholder="MSH|..."></textarea>
      <div class="actions">
        <button :disabled="busy" @click="submit">提交入站</button>
        <button class="secondary" :disabled="busy" @click="loadSample">注入样本 ORU</button>
      </div>
      <p class="error" v-if="error">{{ error }}</p>
      <div v-if="lastFraming" class="report-box framing-box">
        <h3>帧尾切分面</h3>
        <p>
          <span :class="$root.boundaryTone(lastFraming.frame_boundary)">
            {{ lastFraming.frame_boundary_label }}
          </span>
          <strong class="policy-tag">{{ lastFraming.policy_label }}</strong>
        </p>
        <p>{{ lastFraming.summary_label }}</p>
        <p class="muted">
          双结束块命中 {{ lastFraming.double_eb_hits }} 次 · 残尾 {{ lastFraming.residual_bytes }} 字节
          · 正式册新增 {{ lastFraming.landing_delta }} 行
        </p>
        <p class="muted" v-if="lastFraming.residual_reasons && lastFraming.residual_reasons.length">
          残尾去向：拒收廊（{{ lastFraming.residual_reasons.join('、') }}），不进正式落地册。
        </p>
      </div>
      <div v-if="lastReport" class="report-box">
        <h3>最近报告</h3>
        <p>控制号：{{ lastReport.control_id }}</p>
        <p>状态：{{ lastReport.status }}</p>
        <p>问题：{{ $root.fmtIssues(lastReport.issues) }}</p>
      </div>
      <pre v-if="hexPreview" class="hex-preview">{{ hexPreview }}</pre>
    </section>
    `,
  };
})();
