(function () {
  window.LedgerDeckView = {
    props: ["refreshTick"],
    data: function () {
      return { rows: [], filter: "", loading: false, glue: null, rejects: [] };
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
      load: async function () {
        this.loading = true;
        const res = await window.MllpApi.messages();
        const cat = await window.MllpApi.segCatalog();
        const rej = await window.MllpApi.rejects();
        this.loading = false;
        if (res.status === 200) {
          this.rows = res.data.rows || [];
        }
        if (cat.status === 200) {
          this.glue = cat.data.glue || null;
        }
        if (rej.status === 200) {
          this.rejects = rej.data.rows || [];
        }
      },
      filteredRows: function () {
        const q = this.filter.trim().toLowerCase();
        if (!q) {
          return this.rows;
        }
        return this.rows.filter(function (row) {
          return (
            String(row.control_id).toLowerCase().includes(q) ||
            String(row.message_type).toLowerCase().includes(q)
          );
        });
      },
      residualRows: function () {
        return this.rejects.filter(function (row) {
          return row.reason && row.reason.indexOf("residual") >= 0;
        });
      },
    },
    template: `
    <section class="panel ledger-deck">
      <header>
        <h2>落地册甲板</h2>
        <input v-model="filter" placeholder="按控制号或消息类型筛选" />
      </header>
      <div class="split-note" v-if="glue">
        <span :class="$root.boundaryTone(glue.frame_boundary)">
          {{ glue.frame_boundary_label }}
        </span>
        <span class="muted">{{ glue.policy_label }}</span>
        <span class="muted">正式册残尾行：0</span>
        <span class="muted">残尾留证 {{ glue.residual_isolated_rows }} 条（拒收廊）</span>
      </div>
      <table>
        <thead>
          <tr><th>ID</th><th>控制号</th><th>类型</th><th>状态</th><th>路由</th><th>字节</th></tr>
        </thead>
        <tbody>
          <tr v-for="row in filteredRows()" :key="row.id">
            <td>{{ row.id }}</td>
            <td>{{ row.control_id }}</td>
            <td>{{ row.message_type }}</td>
            <td><span class="pill">{{ row.status_label || row.status }}</span></td>
            <td>{{ row.route_profile }}</td>
            <td>{{ row.byte_size }}</td>
          </tr>
        </tbody>
      </table>
      <p v-if="loading" class="muted">加载中…</p>
      <div class="residual-strip" v-if="residualRows().length">
        <h3>残尾不入册（已隔离）</h3>
        <ul>
          <li v-for="row in residualRows()" :key="row.id">
            {{ row.control_id }} · {{ row.reason }} → 拒收廊
          </li>
        </ul>
      </div>
    </section>
    `,
  };
})();
