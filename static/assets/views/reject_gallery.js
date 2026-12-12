(function () {
  const REASON_LABELS = {
    double_eb_residual: "双结束块粘连残尾",
    unterminated_frame: "未闭合帧",
    orphan_eb: "孤立结束块残片",
    frame_oversize: "超长帧",
    glue_frame_undecodable: "粘连帧译码失败",
    glue_frame_invalid: "粘连帧校验未通过",
  };

  window.RejectGalleryView = {
    props: ["refreshTick"],
    data: function () {
      return { rows: [], archive: [], glue: null };
    },
    watch: {
      refreshTick: function () {
        this.load();
      },
    },
    mounted: function () {
      this.load();
    },
    methods: {
      reasonLabel: function (reason) {
        return REASON_LABELS[reason] || reason;
      },
      isResidual: function (row) {
        return row.reason && row.reason.indexOf("residual") >= 0;
      },
      evidence: function (row) {
        if (!row.evidence_json) {
          return null;
        }
        try {
          return JSON.parse(row.evidence_json);
        } catch (err) {
          return null;
        }
      },
      load: async function () {
        const rej = await window.MllpApi.rejects();
        const cat = await window.MllpApi.segCatalog();
        if (rej.status === 200) {
          this.rows = rej.data.rows || [];
        }
        if (cat.status === 200) {
          this.glue = cat.data.glue || null;
        }
        const arc = await window.MllpApi.archive();
        if (arc.status === 200) {
          this.archive = arc.data.rows || [];
        }
      },
    },
    template: `
    <section class="panel reject-gallery">
      <header>
        <h2>拒收廊与归档旁路</h2>
        <p class="muted">残尾留证与只读归档分栏展示，避免 archive_mix 混读。</p>
      </header>
      <div class="split-note" v-if="glue">
        <span :class="$root.boundaryTone(glue.frame_boundary)">
          {{ glue.frame_boundary_label }}
        </span>
        <span class="muted">{{ glue.policy_label }}</span>
        <span class="muted">残尾留证 {{ glue.residual_isolated_rows }} 条</span>
      </div>
      <div class="split">
        <div>
          <h3>拒收廊（含残尾留证）</h3>
          <ul class="timeline">
            <li v-for="row in rows" :key="row.id" :class="{ 'residual-row': isResidual(row) }">
              <strong>{{ row.control_id || '（无控制号）' }}</strong>
              <span>{{ reasonLabel(row.reason) }}</span>
              <span class="pill warn" v-if="isResidual(row)">残尾隔离</span>
              <small v-if="evidence(row)">
                偏移 {{ evidence(row).offset }} · {{ evidence(row).byte_length }} 字节
                <template v-if="evidence(row).truncated">（证据已截断，仅计数）</template>
              </small>
              <small>{{ row.created_at }}</small>
            </li>
          </ul>
        </div>
        <div>
          <h3>只读归档</h3>
          <ul class="timeline muted-archive">
            <li v-for="row in archive" :key="row.id">
              {{ row.control_id }} · {{ row.message_type }}
              <small>{{ row.archived_at }}</small>
            </li>
          </ul>
        </div>
      </div>
    </section>
    `,
  };
})();
