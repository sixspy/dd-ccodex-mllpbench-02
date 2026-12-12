(function () {
  window.SegCatalogTreeView = {
    data: function () {
      return { summary: null, cuts: [], profiles: [], glue: null };
    },
    mounted: function () {
      this.load();
    },
    methods: {
      load: async function () {
        const cat = await window.MllpApi.segCatalog();
        if (cat.status === 200) {
          this.summary = cat.data.summary;
          this.cuts = cat.data.cuts || [];
          this.glue = cat.data.glue || null;
        }
        const prof = await window.MllpApi.routerProfiles();
        if (prof.status === 200) {
          this.profiles = prof.data.profiles || [];
        }
      },
      grouped: function () {
        const map = {};
        this.cuts.forEach(function (cut) {
          const key = cut.seg_type || cut.seg_type_dir;
          if (!map[key]) {
            map[key] = [];
          }
          map[key].push(cut);
        });
        return map;
      },
      isDoubleEb: function (cut) {
        return cut.slug === "mllp_double_eb";
      },
      cutBoundaryLabel: function (cut) {
        if (this.isDoubleEb(cut) && this.glue) {
          return this.glue.frame_boundary_label;
        }
        return cut.wired ? "已接线" : "空桩";
      },
    },
    template: `
    <section class="panel seg-catalog">
      <header>
        <h2>段型目录</h2>
        <p v-if="summary" class="muted">
          共 {{ summary.total }} 切口，已接线 {{ summary.wired }}，空桩 {{ summary.stubs }}
        </p>
      </header>
      <div class="split-note" v-if="glue">
        <span :class="$root.boundaryTone(glue.frame_boundary)">
          双结束块：{{ glue.frame_boundary_label }}
        </span>
        <span class="muted">{{ glue.policy_label }}</span>
        <span class="muted">
          合规帧 {{ glue.frames_complete }} · 残尾隔离 {{ glue.residual_count }}
          · 拒收廊留证 {{ glue.residual_isolated_rows }}
        </span>
      </div>
      <div class="seg-grid">
        <div v-for="(items, seg) in grouped()" :key="seg" class="seg-card">
          <h3>{{ seg }}</h3>
          <ul>
            <li v-for="cut in items" :key="cut.slug"
                :class="{ 'double-eb': isDoubleEb(cut) }">
              <span class="slug">{{ cut.slug }}</span>
              <span>{{ cut.title }}</span>
              <span class="pill stub" v-if="!cut.wired">空桩</span>
              <span v-if="isDoubleEb(cut) && glue"
                    :class="$root.boundaryTone(glue.frame_boundary)">
                {{ glue.frame_boundary_label }}
              </span>
              <span v-else-if="cut.wired" class="pill ok">已接线</span>
            </li>
          </ul>
        </div>
      </div>
      <h3>路由档案</h3>
      <ul class="profile-list">
        <li v-for="p in profiles" :key="p.code">{{ p.title }} → {{ p.next_hop }}</li>
      </ul>
    </section>
    `,
  };
})();
