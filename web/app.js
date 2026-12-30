/* Handheld Theme Studio — Frontend Controller (Aqua 2000 Workbench) */
(() => {
  const state = {
    status: null,
    projects: [],
    currentId: null,
    current: null,
    consoles: [],
    probeResults: {},
    activeTab: "ingest",
    activeJobId: null,
    jobPollTimer: null,
    view3dsMode: "built", // built (shows actual finished 3DS art in mockup) | live (shows slider video frames)
    live3dsTop: false,
    live3dsBot: false,
  };

  // Zero-flicker throttled live frame scrubber: preloads offscreen so dragging never flashes black,
  // and collapses rapid drag events so only the newest timestamp is fetched next.
  function createLiveScrubber(getImgEl) {
    let timer = null;
    let inFlight = false;
    let pendingUrl = null;

    function pump() {
      if (inFlight || !pendingUrl) return;
      const url = pendingUrl;
      pendingUrl = null;
      inFlight = true;
      const loader = new Image();
      loader.onload = () => {
        const el = getImgEl();
        if (el) el.src = url;
        inFlight = false;
        if (pendingUrl) pump();
      };
      loader.onerror = () => {
        inFlight = false;
        if (pendingUrl) pump();
      };
      loader.src = url;
    }

    return function request(url, immediate = false) {
      pendingUrl = url;
      if (timer) clearTimeout(timer);
      if (immediate) {
        pump();
      } else {
        timer = setTimeout(pump, 75);
      }
    };
  }

  const scrub3dsTop = createLiveScrubber(() => $("img-3ds-top"));
  const scrub3dsBot = createLiveScrubber(() => $("img-3ds-bot"));

  const $ = (id) => document.getElementById(id);

  async function api(path, opts = {}) {
    const res = await fetch(path, {
      headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
      ...opts,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.error || `HTTP ${res.status}`);
    }
    return data;
  }

  function setStatus(msg) {
    $("status-left").textContent = msg;
  }

  function logConsole(line) {
    const el = $("job-console");
    el.textContent += (el.textContent ? "\n" : "") + line;
    el.scrollTop = el.scrollHeight;
  }

  function switchTab(tab) {
    state.activeTab = tab;
    document.querySelectorAll(".aqua-tab").forEach((b) => {
      b.classList.toggle("active", b.dataset.tab === tab);
    });
    document.querySelectorAll(".tab-pane").forEach((p) => {
      p.classList.toggle("active", p.id === `tab-${tab}`);
    });
  }

  // --- Aqua Modal Sheet Helpers (Figures 1-2, 1-4, 1-5) ---
  const ICON_APP = `<svg width="56" height="56" viewBox="0 0 64 64">
    <defs><linearGradient id="ag" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#bce4ff"/><stop offset="50%" stop-color="#3c8ef5"/><stop offset="100%" stop-color="#1959b8"/></linearGradient></defs>
    <rect x="4" y="4" width="56" height="56" rx="14" fill="url(#ag)" stroke="#194d96" stroke-width="2"/>
    <ellipse cx="32" cy="18" rx="22" ry="9" fill="rgba(255,255,255,0.45)"/>
    <rect x="15" y="16" width="34" height="16" rx="3" fill="#0d1729" stroke="#d8f0ff" stroke-width="1.5"/>
    <rect x="19" y="37" width="26" height="13" rx="3" fill="#0d1729" stroke="#9fd5ff" stroke-width="1.5"/>
  </svg>`;

  const ICON_CAUTION = `<svg width="58" height="58" viewBox="0 0 64 64">
    <defs><linearGradient id="cg" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#fff6a8"/><stop offset="55%" stop-color="#f5c418"/><stop offset="100%" stop-color="#cc8d00"/></linearGradient></defs>
    <path d="M32 6 L60 54 Q62 58 57 58 L7 58 Q2 58 4 54 Z" fill="url(#cg)" stroke="#8c5f00" stroke-width="2.5"/>
    <rect x="29" y="22" width="6" height="19" rx="3" fill="#2b1e00"/>
    <circle cx="32" cy="48" r="3.5" fill="#2b1e00"/>
  </svg>`;

  function openSheet({ icon = ICON_APP, title, desc = "", html = "", buttons = [] }) {
    $("sheet-icon").innerHTML = icon;
    $("sheet-title").textContent = title;
    $("sheet-desc").textContent = desc;
    $("sheet-custom").innerHTML = html;
    const footer = $("sheet-footer");
    footer.innerHTML = "";
    buttons.forEach((b) => {
      const btn = document.createElement("button");
      btn.className = `aqua-btn ${b.primary ? "aqua-btn-primary" : ""}`;
      btn.textContent = b.label;
      btn.onclick = () => b.onClick && b.onClick();
      footer.appendChild(btn);
    });
    $("sheet-backdrop").classList.add("open");
  }

  function closeSheet() {
    $("sheet-backdrop").classList.remove("open");
  }

  // --- Drawer & Project Loading ---
  function renderDrawer() {
    const q = ($("drawer-search").value || "").trim().toLowerCase();
    const list = $("drawer-list");
    const filtered = state.projects.filter(
      (p) => !q || p.id.toLowerCase().includes(q) || (p.title || "").toLowerCase().includes(q)
    );
    $("drawer-count").textContent = String(filtered.length);
    list.innerHTML = "";
    if (!filtered.length) {
      list.innerHTML = `<div style="padding:16px; text-align:center; color:#666; font-size:12px;">暂无项目，点「新建」或「导入旧库」</div>`;
      return;
    }
    filtered.forEach((p) => {
      const row = document.createElement("div");
      row.className = "drawer-item" + (p.id === state.currentId ? " active" : "");
      const v3 = p.build?.validation_3ds;
      const vp = p.build?.validation_psv;
      const led3 = v3 ? (v3.passed ? "led-ok" : "led-err") : (p.build?.zip_3ds_path ? "led-warn" : "led-off");
      const ledp = vp ? (vp.passed ? "led-ok" : "led-err") : (p.build?.dir_psv_path ? "led-warn" : "led-off");
      row.innerHTML = `
        <div class="drawer-item-main">
          <div class="drawer-item-title">${escapeHtml(p.title || p.id)}</div>
          <div class="drawer-item-sub">${escapeHtml(p.id)}</div>
        </div>
        <div class="drawer-badges">
          <span class="led ${led3}" title="3DS Status"></span>
          <span class="led ${ledp}" title="PSV Status"></span>
        </div>`;
      row.onclick = () => selectProject(p.id);
      list.appendChild(row);
    });
  }

  function escapeHtml(s) {
    return String(s || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  async function refreshProjects(selectId = null) {
    const data = await api("/api/projects");
    state.projects = data.projects || [];
    renderDrawer();
    const target = selectId || state.currentId || (state.projects[0] && state.projects[0].id);
    if (target && state.projects.some((p) => p.id === target)) {
      await selectProject(target);
    } else if (state.projects.length) {
      await selectProject(state.projects[0].id);
    }
  }

  async function selectProject(pid) {
    try {
      const data = await api(`/api/projects/${encodeURIComponent(pid)}`);
      state.currentId = pid;
      state.current = data.project;
      state.view3dsMode = state.current.build?.preview_3ds_path ? "built" : "live";
      state.live3dsTop = !state.current.build?.preview_3ds_path;
      state.live3dsBot = !state.current.build?.preview_3ds_path;
      $("window-title").textContent = `Handheld Theme Studio — ${state.current.title || state.current.id}`;
      renderDrawer();
      renderCurrentProject();
      setStatus(`已切换主题：${state.current.title || state.current.id}`);
    } catch (e) {
      setStatus(`切换失败（本地服务未响应，请双击 Handheld Theme Studio.app）：${e.message}`);
    }
  }

  function renderCurrentProject() {
    const p = state.current;
    if (!p) return;
    const dur = Math.max(30, Math.round((p.source?.duration_sec || 240) * 10) / 10);

    // Tab 1: Ingest
    $("inp-title").value = p.title || "";
    $("inp-short-title").value = p.short_title || "";
    $("inp-provider").value = p.provider || "";
    $("inp-yt-url").value = p.source?.source_url || p.source?.youtube_url || "";
    $("sel-cookies-browser").value = p.source?.cookies_browser || "";
    $("inp-video-path").value = p.source?.video_path || "";
    $("inp-audio-path").value = p.source?.audio_path || "";

    const mb = [];
    if (p.source?.width && p.source?.height) {
      mb.push(`<span class="pill-tag">${p.source.width}×${p.source.height}</span>`);
      if (p.source.is_portrait) mb.push(`<span class="pill-tag warn">竖屏已识别</span>`);
    }
    if (p.source?.duration_sec) {
      mb.push(`<span class="pill-tag">${p.source.duration_sec.toFixed(1)}s</span>`);
    }
    $("ingest-meta-badges").innerHTML = mb.join(" ");
    renderFilmstrip(p);

    // Tab 2: 3DS Studio
    const c3 = p.theme_3ds || {};
    $("chk-3ds-enabled").checked = c3.enabled !== false;
    $("inp-3ds-zipname").value = c3.zip_name || `${p.id}.zip`;
    $("sel-3ds-mode").value = c3.mode || "slowscroll";
    $("sld-3ds-hinge").value = c3.hinge_gap_px || 56;
    $("lbl-3ds-hinge").textContent = `${c3.hinge_gap_px || 56}px`;
    const hasVideo = !!p.source?.video_path;
    $("sld-3ds-top").disabled = !hasVideo;
    $("sld-3ds-bot").disabled = !hasVideo;
    $("num-3ds-top").disabled = !hasVideo;
    $("num-3ds-bot").disabled = !hasVideo;
    $("sld-3ds-top").title = hasVideo ? "拖动实时预览上屏帧" : "静态图片主题，无视频时间轴";
    $("sld-3ds-bot").title = hasVideo ? "拖动实时预览下屏帧" : "静态图片主题，无视频时间轴";
    $("sld-3ds-top").max = dur;
    $("sld-3ds-bot").max = dur;
    $("num-3ds-top").max = dur;
    $("num-3ds-bot").max = dur;
    const tTopVal = Math.min(dur, Number(c3.top_time_sec || 15));
    const tBotVal = Math.min(dur, Number(c3.bottom_time_sec || 45));
    $("sld-3ds-top").value = tTopVal.toFixed(1);
    $("sld-3ds-bot").value = tBotVal.toFixed(1);
    $("num-3ds-top").value = tTopVal.toFixed(1);
    $("num-3ds-bot").value = tBotVal.toFixed(1);
    $("chk-3ds-top-sub").checked = !!c3.top_crop_subtitle;
    $("chk-3ds-bot-sub").checked = !!c3.bottom_crop_subtitle;
    $("chk-3ds-bgm").checked = c3.bgm_enabled !== false;
    $("chk-3ds-reuse-bgm").checked = c3.reuse_existing_bgm !== false;
    $("sld-3ds-bgm-max").value = c3.bgm_max_sec || 170;
    $("lbl-3ds-bgm-max").textContent = `${c3.bgm_max_sec || 170}s`;
    $("sld-3ds-bgm-gain").value = c3.bgm_gain_db ?? -1.5;
    $("lbl-3ds-bgm-gain").textContent = `${Number(c3.bgm_gain_db ?? -1.5).toFixed(1)}dB`;
    update3dsBudgetBar();
    renderPaletteSwatches(c3.palette || {});
    update3dsPreviewImages();
    renderValidationList("list-3ds-val", "badge-3ds-val", p.build?.validation_3ds);

    // Tab 3: PSV Studio
    const cp = p.theme_psv || {};
    $("chk-psv-enabled").checked = cp.enabled !== false;
    $("chk-psv-reuse-bgm").checked = cp.reuse_existing_bgm !== false;
    $("inp-psv-tid").value = cp.theme_id || `${p.id}_vta`;
    $("sel-psv-res").value = cp.resolution || "480x272";
    $("sel-psv-fps").value = String(cp.fps || 6);
    $("inp-psv-frames").value = cp.clip_frames || 21;
    $("sld-psv-gain").value = cp.bgm_gain_db ?? -6.0;
    $("lbl-psv-gain").textContent = `${Number(cp.bgm_gain_db ?? -6.0).toFixed(1)}dB`;
    updatePsvFluidityBar();
    renderPsvPages(p, dur);
    renderValidationList("list-psv-val", "badge-psv-val", p.build?.validation_psv);
  }

  function renderFilmstrip(p) {
    const showcase = $("showcase-area");
    const grid = $("filmstrip-grid");
    const strip = p.source?.filmstrip || [];
    const has3ds = !!p.build?.preview_3ds_path;
    const hasPsv = !!p.build?.dir_psv_path;
    const hasVid = !!p.source?.video_path;
    const psvPages = (p.theme_psv?.pages || []).length || 7;

    if (has3ds || hasPsv) {
      const thumbsHtml = hasPsv
        ? Array.from({ length: Math.min(psvPages, 7) }, (_, i) => {
            const pnum = i + 1;
            return `<div class="mini-psv-thumb ${pnum === 1 ? "active" : ""}" data-psv-p="${pnum}" title="切换预览 Page ${pnum}">
              <img src="/api/projects/${encodeURIComponent(p.id)}/preview?kind=psv_p${pnum}" alt="P${pnum}" />
            </div>`;
          }).join("")
        : "";

      showcase.innerHTML = `
        <div class="showcase-grid" style="margin-bottom:${strip.length ? "14px" : "0"};">
          <div class="showcase-card">
            <div class="showcase-head">
              <span>Nintendo 3DS 双屏成品预览</span>
              <button class="aqua-btn aqua-btn-small aqua-btn-primary" id="btn-sc-3ds">进入 3DS 工位</button>
            </div>
            <div class="showcase-body">
              ${
                has3ds
                  ? `<div class="mini-3ds-frame" id="frame-sc-3ds" title="点击进入 3DS 双屏工位">
                      <div class="mini-3ds-top"><img src="/api/projects/${encodeURIComponent(p.id)}/preview?kind=3ds_top" alt="3DS Top" /></div>
                      <div class="mini-3ds-hinge"></div>
                      <div class="mini-3ds-bot"><img src="/api/projects/${encodeURIComponent(p.id)}/preview?kind=3ds_bot" alt="3DS Bottom" /></div>
                    </div>`
                  : `<div class="showcase-empty">尚未构建 3DS 主题<br/>进入「3DS 双屏工位」选帧并构建即可生成</div>`
              }
            </div>
          </div>

          <div class="showcase-card">
            <div class="showcase-head">
              <span>PS Vita 动态壁纸成品预览${hasPsv ? `（${psvPages} 页 VTV 循环）` : ""}</span>
              <button class="aqua-btn aqua-btn-small ${hasPsv ? "aqua-btn-primary" : ""}" id="btn-sc-psv">进入 PSV 工位</button>
            </div>
            <div class="showcase-body">
              ${
                hasPsv
                  ? `<div class="mini-psv-frame" id="frame-sc-psv" title="点击进入 PSV 动态壁纸工位">
                      <div class="mini-psv-screen">
                        <img id="img-sc-psv-anim" src="/api/projects/${encodeURIComponent(p.id)}/preview?kind=psv_anim1" alt="PSV Animated Loop" />
                        <span class="film-time-badge" id="lbl-sc-psv-page">Page 1 · VTV 动态循环</span>
                      </div>
                    </div>
                    <div class="mini-psv-strip" id="strip-sc-psv">${thumbsHtml}</div>`
                  : `<div class="showcase-empty">此主题为 <strong>3DS 专属竖屏壁纸</strong>，当前无 PSV 动态版。<br/>如需制作 PSV 版，填入视频源后进入「PSV 动态壁纸」即可生成。</div>`
              }
            </div>
          </div>
        </div>`;

      const go3 = () => switchTab("3ds");
      const gop = () => switchTab("psv");
      if ($("btn-sc-3ds")) $("btn-sc-3ds").onclick = go3;
      if ($("frame-sc-3ds")) $("frame-sc-3ds").onclick = go3;
      if ($("btn-sc-psv")) $("btn-sc-psv").onclick = gop;
      if ($("frame-sc-psv")) $("frame-sc-psv").onclick = gop;
      if ($("strip-sc-psv")) {
        $("strip-sc-psv").querySelectorAll(".mini-psv-thumb").forEach((el) => {
          el.onclick = () => {
            const pn = el.dataset.psvP;
            $("strip-sc-psv").querySelectorAll(".mini-psv-thumb").forEach((x) => x.classList.remove("active"));
            el.classList.add("active");
            $("img-sc-psv-anim").src = `/api/projects/${encodeURIComponent(p.id)}/preview?kind=psv_anim${pn}`;
            $("lbl-sc-psv-page").textContent = `Page ${pn} · VTV 动态循环`;
          };
        });
      }
    } else {
      showcase.innerHTML = "";
    }

    if (!strip.length) {
      $("filmstrip-summary").textContent = hasVid
        ? "已关联片源；上方为成品实时预览，点「解析片源 & 自动选帧」可抽 24 帧微调"
        : has3ds || hasPsv
        ? "已加载现有成品预览（点右侧缩略图可切换 PSV 各页动态预览）"
        : "粘贴 YouTube / B站链接或本地视频路径后开始";
      grid.innerHTML = "";
      return;
    }
    const flashCnt = strip.filter((f) => f.is_flash).length;
    const subCnt = strip.filter((f) => f.subtitle_risk).length;
    $("filmstrip-summary").textContent = `共 ${strip.length} 帧 · 拦截闪帧 ${flashCnt} · 字幕风险 ${subCnt}`;
    grid.innerHTML = "";
    strip.forEach((f) => {
      const card = document.createElement("div");
      card.className = "film-card" + (f.is_flash ? " is-flash" : "");
      const flags = [];
      if (f.is_flash) flags.push(`<span class="pill-tag err">${f.flash_kind === "white" ? "白闪" : "黑屏"}</span>`);
      if (f.subtitle_risk) flags.push(`<span class="pill-tag warn">字幕风险</span>`);
      card.innerHTML = `
        <div class="film-thumb-wrap">
          <img loading="lazy" src="/api/projects/${encodeURIComponent(p.id)}/filmstrip/${encodeURIComponent(f.file)}" alt="t=${f.time}s" />
          <div class="film-flag-badge">${flags.join("")}</div>
          <span class="film-time-badge">${Number(f.time).toFixed(1)}s</span>
        </div>
        <div class="film-actions">
          <button class="aqua-btn aqua-btn-small" data-act="top">3DS上</button>
          <button class="aqua-btn aqua-btn-small" data-act="bot">3DS下</button>
          <select class="aqua-select" style="height:20px; font-size:10.5px; width:64px; padding-right:18px;" data-act="psv">
            <option value="">PSV页…</option>
            ${(p.theme_psv?.pages || []).map((_, i) => `<option value="${i}">P${i + 1}</option>`).join("")}
          </select>
        </div>`;
      card.querySelector('[data-act="top"]').onclick = async () => {
        p.theme_3ds.top_time_sec = Number(f.time);
        if (f.subtitle_risk) p.theme_3ds.top_crop_subtitle = true;
        await persistCurrent();
        renderCurrentProject();
        setStatus(`已将 ${f.time}s 设为 3DS 上屏`);
      };
      card.querySelector('[data-act="bot"]').onclick = async () => {
        p.theme_3ds.bottom_time_sec = Number(f.time);
        if (f.subtitle_risk) p.theme_3ds.bottom_crop_subtitle = true;
        await persistCurrent();
        renderCurrentProject();
        setStatus(`已将 ${f.time}s 设为 3DS 下屏`);
      };
      card.querySelector('[data-act="psv"]').onchange = async (e) => {
        if (e.target.value === "") return;
        const idx = Number(e.target.value);
        if (p.theme_psv.pages[idx]) {
          p.theme_psv.pages[idx].start_sec = Number(f.time);
          await persistCurrent();
          renderCurrentProject();
          setStatus(`已将 ${f.time}s 设为 PSV Page ${idx + 1}`);
        }
        e.target.value = "";
      };
      grid.appendChild(card);
    });
  }

  function renderPaletteSwatches(pal) {
    const keys = [
      ["dark", "深底"],
      ["mid", "中底"],
      ["accent", "高亮"],
      ["accent_light", "浅亮"],
      ["close_main", "关闭键"],
    ];
    const box = $("palette-swatches");
    box.innerHTML = "";
    keys.forEach(([k, label]) => {
      const wrap = document.createElement("div");
      wrap.className = "swatch-item";
      const val = pal[k] || "#26f7d9";
      wrap.innerHTML = `<input type="color" value="${val}" /><span>${label}</span>`;
      const inp = wrap.querySelector("input");
      let palTimer = null;
      inp.oninput = (e) => {
        state.current.theme_3ds.palette[k] = e.target.value;
        if (palTimer) clearTimeout(palTimer);
        palTimer = setTimeout(() => {
          if (state.current?.source?.video_path) {
            state.live3dsBot = true;
            scrub3dsBot(build3dsFrameUrl(state.current.id, $("sld-3ds-bot").value || 45, "bot"), true);
          }
        }, 120);
      };
      inp.onchange = (e) => {
        state.current.theme_3ds.palette[k] = e.target.value;
        update3dsPreviewImages();
      };
      box.appendChild(wrap);
    });
  }

  function update3dsBudgetBar() {
    const maxSec = Number($("sld-3ds-bgm-max").value || 170);
    const estBytes = maxSec * 18400 + 24000; // 16kHz stereo DSP-ADPCM ~18.4 KB/s
    const pct = Math.min(100, Math.round((estBytes / 3371008) * 100));
    $("lbl-3ds-budget").textContent = `~${(estBytes / 1024 / 1024).toFixed(2)} MiB (${pct}%)`;
    const bar = $("bar-3ds-budget");
    bar.style.width = `${pct}%`;
    bar.className = "aqua-progress-fill" + (pct > 97 ? " danger" : pct > 90 ? " warn" : "");
  }

  function apply3dsFilterClasses() {
    const shell = $("n3ds-mockup-live");
    if (!shell) return;
    shell.classList.remove("screen-filter-3ds-tn", "screen-filter-3ds-ips", "show-hud");
    const pf = $("sel-3ds-panel-filter")?.value || "tn";
    if (pf === "tn") shell.classList.add("screen-filter-3ds-tn");
    if (pf === "ips") shell.classList.add("screen-filter-3ds-ips");
    if ($("chk-3ds-hud")?.checked) shell.classList.add("show-hud");
  }

  function applyPsvFilterClasses() {
    const grid = $("psv-pages-grid");
    if (!grid) return;
    grid.classList.remove("screen-filter-psv-oled", "screen-filter-psv-lcd", "show-hud");
    const pf = $("sel-psv-panel-filter")?.value || "oled";
    if (pf === "oled") grid.classList.add("screen-filter-psv-oled");
    if (pf === "lcd") grid.classList.add("screen-filter-psv-lcd");
    if ($("chk-psv-hud")?.checked) grid.classList.add("show-hud");
  }

  function build3dsFrameUrl(pid, tSec, which) {
    const useSim = $("chk-3ds-rgb565")?.checked !== false;
    const cropSub = which === "top" ? $("chk-3ds-top-sub")?.checked : $("chk-3ds-bot-sub")?.checked;
    const pal = state.current?.theme_3ds?.palette || {};
    const params = new URLSearchParams({
      t: Number(tSec || 0).toFixed(1),
      w: which === "top" ? "400" : "320",
      h: "240",
      sim: useSim ? (which === "top" ? "3ds_top" : "3ds_bot") : "raw",
      crop_sub: cropSub ? "1" : "0",
      dark: pal.dark || "#0c0a1c",
      accent: pal.accent || "#26f7d9",
    });
    return `/api/projects/${encodeURIComponent(pid)}/frame?${params.toString()}`;
  }

  function buildPsvFrameUrl(pid, tSec) {
    const useSim = $("chk-psv-vtvsim")?.checked !== false;
    const res = $("sel-psv-res")?.value || "480x272";
    const params = new URLSearchParams({
      t: Number(tSec || 0).toFixed(1),
      w: "360",
      h: "204",
      sim: useSim ? "psv_vtv" : "raw",
      res,
    });
    return `/api/projects/${encodeURIComponent(pid)}/frame?${params.toString()}`;
  }

  function update3dsPreviewImages() {
    const p = state.current;
    if (!p) return;
    apply3dsFilterClasses();
    const hasVideo = !!p.source?.video_path;
    const hasBuilt = !!p.build?.preview_3ds_path;
    const useTopLive = hasVideo && (state.view3dsMode === "live" || state.live3dsTop || !hasBuilt);
    const useBotLive = hasVideo && (state.view3dsMode === "live" || state.live3dsBot || !hasBuilt);

    $("n3ds-mockup-live").style.display = "flex";
    $("n3ds-mockup-built").style.display = "none";

    const hinge = Number($("sld-3ds-hinge").value || 56);
    $("n3ds-hinge-bar").style.height = `${Math.max(22, Math.round(hinge * 0.6))}px`;
    $("n3ds-hinge-bar").textContent = `3DS HINGE GAP (${hinge}px)`;
    const useSim = $("chk-3ds-rgb565")?.checked !== false;
    $("mask-3ds-top-sub").style.display = useTopLive && !useSim && $("chk-3ds-top-sub").checked ? "flex" : "none";
    $("mask-3ds-bot-sub").style.display = useBotLive && !useSim && $("chk-3ds-bot-sub").checked ? "flex" : "none";

    if (useTopLive) {
      scrub3dsTop(build3dsFrameUrl(p.id, $("sld-3ds-top").value || 15, "top"), true);
    } else if (hasBuilt) {
      $("img-3ds-top").src = `/api/projects/${encodeURIComponent(p.id)}/preview?kind=3ds_top`;
    }

    if (useBotLive) {
      scrub3dsBot(build3dsFrameUrl(p.id, $("sld-3ds-bot").value || 45, "bot"), true);
    } else if (hasBuilt) {
      $("img-3ds-bot").src = `/api/projects/${encodeURIComponent(p.id)}/preview?kind=3ds_bot`;
    }
  }

  function updatePsvFluidityBar() {
    const res = $("sel-psv-res").value;
    const fps = Number($("sel-psv-fps").value || 6);
    const pages = (state.current?.theme_psv?.pages || []).length || 7;
    const pxFactor = res === "320x176" ? 0.43 : 1.0;
    const load = pxFactor * (fps / 6.0);
    let rating = "Silky（丝滑）";
    let cls = "";
    let pct = 38;
    if (load > 1.2) {
      rating = "Balanced（高帧高清）";
      cls = "warn";
      pct = 76;
    } else if (load > 0.7) {
      rating = "Silky HD（480×272 @ 6fps 甜点）";
      pct = 58;
    }
    $("lbl-psv-fluidity").textContent = `${rating} · ${pages} 页`;
    const bar = $("bar-psv-fluidity");
    bar.style.width = `${pct}%`;
    bar.className = `aqua-progress-fill ${cls}`;
  }

  function renderPsvPages(p, dur) {
    const grid = $("psv-pages-grid");
    const pages = p.theme_psv?.pages || [];
    $("psv-pages-count").textContent = `共 ${pages.length} 页`;
    grid.innerHTML = "";
    const hasVideo = !!p.source?.video_path;
    const hasBuiltPsv = !!p.build?.dir_psv_path;
    applyPsvFilterClasses();

    const fpsVal = Number(p.theme_psv?.fps || 6);
    const defaultDur = Math.round(((p.theme_psv?.clip_frames || 21) / fpsVal) * 10) / 10;

    pages.forEach((pg, idx) => {
      const startVal = Number(pg.start_sec || 0);
      const pgDur =
        pg.end_sec !== undefined && Number(pg.end_sec) > startVal + 0.4
          ? Math.round((Number(pg.end_sec) - startVal) * 10) / 10
          : pg.duration_sec !== undefined && Number(pg.duration_sec) >= 0.8
          ? Number(pg.duration_sec)
          : defaultDur;
      const endVal = Math.min(dur, Math.round((startVal + pgDur) * 10) / 10);
      const estFrames = Math.max(6, Math.round((endVal - startVal) * fpsVal));

      const card = document.createElement("div");
      card.className = "psv-page-card";
      const wantAnim = $("chk-psv-animate")?.checked !== false;
      const imgSrc = hasBuiltPsv
        ? `/api/projects/${encodeURIComponent(p.id)}/preview?kind=${wantAnim ? "psv_anim" : "psv_p"}${idx + 1}`
        : hasVideo
        ? buildPsvFrameUrl(p.id, startVal)
        : "";
      card.innerHTML = `
        <div class="psv-page-head">
          <span>Page ${idx + 1} <span style="font-weight:400; color:#4f6480; font-family:var(--aqua-mono);" data-meta-lbl>${(endVal - startVal).toFixed(1)}s · ${estFrames}f</span></span>
          <div style="display:flex; gap:3px;">
            <button class="aqua-btn aqua-btn-small" style="min-width:24px; padding:0 5px;" data-mv="-1" ${idx === 0 ? "disabled" : ""}>←</button>
            <button class="aqua-btn aqua-btn-small" style="min-width:24px; padding:0 5px;" data-mv="1" ${idx === pages.length - 1 ? "disabled" : ""}>→</button>
            <button class="aqua-btn aqua-btn-small" style="min-width:24px; padding:0 5px;" data-del="1" ${pages.length <= 1 ? "disabled" : ""}>×</button>
          </div>
        </div>
        <div class="psv-page-preview">
          ${imgSrc ? `<img loading="lazy" src="${imgSrc}" alt="Page ${idx + 1}" />` : `<div style="color:#889; padding:30px; text-align:center; font-size:11px;">无预览</div>`}
          <div class="psv-oled-mesh"></div>
          <div class="hud-psv-livearea">
            <div class="hud-psv-infobar"><span>PS Vita</span><span>23:12  ▮▮▮</span></div>
            <div class="hud-psv-bubbles">
              <div class="hud-psv-row"><span class="hud-psv-bubble"></span><span class="hud-psv-bubble"></span><span class="hud-psv-bubble"></span></div>
              <div class="hud-psv-row"><span class="hud-psv-bubble"></span><span class="hud-psv-bubble"></span><span class="hud-psv-bubble"></span><span class="hud-psv-bubble"></span></div>
              <div class="hud-psv-row"><span class="hud-psv-bubble"></span><span class="hud-psv-bubble"></span><span class="hud-psv-bubble"></span></div>
            </div>
          </div>
        </div>
        <div class="psv-page-controls">
          <div class="psv-inout-row">
            <span class="io-lbl">入点</span>
            <input type="range" class="aqua-slider" data-in-sld min="0" max="${dur}" step="0.1" value="${startVal.toFixed(1)}" ${!hasVideo ? "disabled" : ""} />
            <input type="number" class="psv-num-box" data-in-num min="0" max="${dur}" step="0.1" value="${startVal.toFixed(1)}" ${!hasVideo ? "disabled" : ""} />
          </div>
          <div class="psv-inout-row">
            <span class="io-lbl">出点</span>
            <input type="range" class="aqua-slider" data-out-sld min="0" max="${dur}" step="0.1" value="${endVal.toFixed(1)}" ${!hasVideo ? "disabled" : ""} />
            <input type="number" class="psv-num-box" data-out-num min="0" max="${dur}" step="0.1" value="${endVal.toFixed(1)}" ${!hasVideo ? "disabled" : ""} />
          </div>
          <div class="psv-card-foot">
            <span>范围 <strong data-range-txt>${startVal.toFixed(1)}s → ${endVal.toFixed(1)}s</strong></span>
            <button class="aqua-btn aqua-btn-small" data-preview-clip ${!hasVideo ? "disabled" : ""}>试播此段</button>
          </div>
        </div>`;

      card.querySelector('[data-mv="-1"]').onclick = async () => {
        [pages[idx - 1], pages[idx]] = [pages[idx], pages[idx - 1]];
        pages.forEach((x, i) => (x.page = i + 1));
        await persistCurrent();
        renderPsvPages(p, dur);
      };
      card.querySelector('[data-mv="1"]').onclick = async () => {
        [pages[idx + 1], pages[idx]] = [pages[idx], pages[idx + 1]];
        pages.forEach((x, i) => (x.page = i + 1));
        await persistCurrent();
        renderPsvPages(p, dur);
      };
      card.querySelector('[data-del="1"]').onclick = async () => {
        pages.splice(idx, 1);
        pages.forEach((x, i) => (x.page = i + 1));
        await persistCurrent();
        renderPsvPages(p, dur);
        updatePsvFluidityBar();
      };

      const inSld = card.querySelector("[data-in-sld]");
      const inNum = card.querySelector("[data-in-num]");
      const outSld = card.querySelector("[data-out-sld]");
      const outNum = card.querySelector("[data-out-num]");
      const rangeTxt = card.querySelector("[data-range-txt]");
      const metaLbl = card.querySelector("[data-meta-lbl]");
      const prevBtn = card.querySelector("[data-preview-clip]");
      const img = card.querySelector("img");
      const scrubPage = createLiveScrubber(() => img);

      function syncIO(newIn, newOut, previewTime, immediate, save) {
        const s = Math.max(0, Math.min(dur - 0.8, Math.round(newIn * 10) / 10));
        const e = Math.max(s + 0.8, Math.min(Math.min(dur, s + 8.0), Math.round(newOut * 10) / 10));
        const dSec = Math.round((e - s) * 10) / 10;
        const fCnt = Math.max(6, Math.round(dSec * Number($("sel-psv-fps").value || fpsVal)));
        inSld.value = s.toFixed(1);
        inNum.value = s.toFixed(1);
        outSld.value = e.toFixed(1);
        outNum.value = e.toFixed(1);
        rangeTxt.textContent = `${s.toFixed(1)}s → ${e.toFixed(1)}s`;
        metaLbl.textContent = `${dSec.toFixed(1)}s · ${fCnt}f`;
        pg.start_sec = s;
        pg.end_sec = e;
        pg.duration_sec = dSec;
        if (img && hasVideo) {
          scrubPage(buildPsvFrameUrl(p.id, previewTime), immediate);
        }
        if (save) persistCurrent();
      }

      // Moving In keeps stored clip duration (safe even on click-jump!) and previews In frame live
      const getKeepDur = () => Math.max(0.8, Math.min(8.0, Number(pg.duration_sec || defaultDur)));
      inSld.oninput = () => {
        const ns = Number(inSld.value);
        syncIO(ns, ns + getKeepDur(), ns, false, false);
      };
      inSld.onchange = () => {
        const ns = Number(inSld.value);
        syncIO(ns, ns + getKeepDur(), ns, true, true);
      };
      inNum.onchange = () => {
        const ns = Number(inNum.value);
        syncIO(ns, ns + getKeepDur(), ns, true, true);
      };

      // Moving Out adjusts clip length (0.8s..8.0s) and previews Out frame live!
      outSld.oninput = () => {
        const ns = Number(inNum.value);
        const ne = Number(outSld.value);
        syncIO(ns, ne, ne, false, false);
      };
      outSld.onchange = () => {
        const ns = Number(inNum.value);
        const ne = Number(outSld.value);
        syncIO(ns, ne, ne, true, true);
      };
      outNum.onchange = () => {
        const ns = Number(inNum.value);
        const ne = Number(outNum.value);
        syncIO(ns, ne, ne, true, true);
      };

      // Live animated loop preview of exact [In -> Out] clip before full build!
      prevBtn.onclick = () => {
        if (!img || !hasVideo) return;
        const s = Number(inNum.value);
        const dSec = Math.max(0.8, Math.min(8.0, Number(outNum.value) - s));
        const fpsNow = Number($("sel-psv-fps").value || 6);
        const resNow = $("sel-psv-res").value || "480x272";
        prevBtn.textContent = "生成中…";
        prevBtn.disabled = true;
        const url = `/api/projects/${encodeURIComponent(p.id)}/clip_preview?start=${s.toFixed(1)}&dur=${dSec.toFixed(1)}&fps=${fpsNow}&res=${encodeURIComponent(resNow)}`;
        const loader = new Image();
        loader.onload = () => {
          img.src = url;
          prevBtn.textContent = "试播此段";
          prevBtn.disabled = false;
        };
        loader.onerror = () => {
          prevBtn.textContent = "试播失败";
          prevBtn.disabled = false;
        };
        loader.src = url;
      };
      grid.appendChild(card);
    });
  }

  function renderValidationList(listId, badgeId, val) {
    const el = $(listId);
    const badge = $(badgeId);
    if (!val) {
      badge.innerHTML = `<span class="pill-tag">未安检</span>`;
      el.innerHTML = `<div class="safety-item"><span class="led led-off"></span><span>构建后或点「强制安检」将显示完整硬件安全核验报告。</span></div>`;
      return;
    }
    badge.innerHTML = val.passed
      ? `<span class="pill-tag ok">PASSED 安检通过</span>`
      : `<span class="pill-tag err">BLOCKED 安检拦截</span>`;
    el.innerHTML = (val.checks || [])
      .map(
        (c) => `
      <div class="safety-item ${c.ok ? "" : "fail"}">
        <span class="led ${c.ok ? (c.severity === "warning" ? "led-warn" : "led-ok") : "led-err"}"></span>
        <span><strong>${escapeHtml(c.name)}</strong>: ${escapeHtml(c.detail)}</span>
      </div>`
      )
      .join("");
  }

  function collectFormIntoCurrent() {
    const p = state.current;
    if (!p) return;
    p.title = $("inp-title").value.trim() || p.id;
    p.short_title = $("inp-short-title").value.trim() || p.title.slice(0, 20);
    p.provider = $("inp-provider").value.trim() || "Handheld Studio";
    p.source.youtube_url = $("inp-yt-url").value.trim();
    p.source.source_url = p.source.youtube_url;
    p.source.cookies_browser = $("sel-cookies-browser").value;
    p.source.video_path = $("inp-video-path").value.trim();
    p.source.audio_path = $("inp-audio-path").value.trim();

    p.theme_3ds.enabled = $("chk-3ds-enabled").checked;
    p.theme_3ds.zip_name = $("inp-3ds-zipname").value.trim() || `${p.id}.zip`;
    p.theme_3ds.mode = $("sel-3ds-mode").value;
    p.theme_3ds.hinge_gap_px = Number($("sld-3ds-hinge").value || 56);
    p.theme_3ds.top_time_sec = Number($("sld-3ds-top").value || 15);
    p.theme_3ds.bottom_time_sec = Number($("sld-3ds-bot").value || 45);
    p.theme_3ds.top_crop_subtitle = $("chk-3ds-top-sub").checked;
    p.theme_3ds.bottom_crop_subtitle = $("chk-3ds-bot-sub").checked;
    p.theme_3ds.bgm_enabled = $("chk-3ds-bgm").checked;
    p.theme_3ds.reuse_existing_bgm = $("chk-3ds-reuse-bgm").checked;
    p.theme_3ds.bgm_max_sec = Number($("sld-3ds-bgm-max").value || 170);
    p.theme_3ds.bgm_gain_db = Number($("sld-3ds-bgm-gain").value || -1.5);

    p.theme_psv.enabled = $("chk-psv-enabled").checked;
    p.theme_psv.reuse_existing_bgm = $("chk-psv-reuse-bgm").checked;
    p.theme_psv.theme_id = $("inp-psv-tid").value.trim() || `${p.id}_vta`;
    p.theme_psv.resolution = $("sel-psv-res").value;
    p.theme_psv.fps = Number($("sel-psv-fps").value || 6);
    p.theme_psv.clip_frames = Number($("inp-psv-frames").value || 21);
    p.theme_psv.bgm_gain_db = Number($("sld-psv-gain").value || -6.0);
  }

  async function persistCurrent() {
    if (!state.current) return;
    collectFormIntoCurrent();
    const data = await api(`/api/projects/${encodeURIComponent(state.current.id)}`, {
      method: "PUT",
      body: JSON.stringify(state.current),
    });
    state.current = data.project;
    const idx = state.projects.findIndex((x) => x.id === state.current.id);
    if (idx >= 0) state.projects[idx] = state.current;
    renderDrawer();
  }

  // --- Console Fleet ---
  async function loadConsoles() {
    const data = await api("/api/consoles");
    state.consoles = data.consoles || [];
    renderFleet();
  }

  async function saveConsolesFleet() {
    await api("/api/consoles", { method: "POST", body: JSON.stringify({ consoles: state.consoles }) });
    setStatus("掌机舰队配置已保存");
  }

  function renderFleet() {
    const tbody = $("fleet-tbody");
    tbody.innerHTML = "";
    state.consoles.forEach((c, idx) => {
      const pr = state.probeResults[c.id];
      let statusHtml = `<span class="pill-tag"><span class="led led-off"></span>未探测</span>`;
      let detailHtml = `<span style="color:#666;">点击「扫描在线状态」检查 FTP 与系统目录</span>`;
      if (pr) {
        if (pr.online) {
          statusHtml = `<span class="pill-tag ok"><span class="led led-ok"></span>在线</span>`;
          if (c.platform === "3ds") {
            const d = pr.details || {};
            const extBadge = d.extdata_ready
              ? `<span class="pill-tag ok">extdata ${escapeHtml(d.extdata_id)} 就绪</span>`
              : `<span class="pill-tag err">缺 Theme extdata! 请先在主机进系统换一次主题</span>`;
            detailHtml = `ID0: <code>${escapeHtml((d.id0 || "?").slice(0, 10))}…</code> · /Themes ${d.themes_count || 0} 个 · ${extBadge}`;
          } else {
            const d = pr.details || {};
            detailHtml = `/ux0:/customtheme ${d.customtheme_count || 0} 套 · app.db ${d.appdb_bytes ? (d.appdb_bytes / 1024).toFixed(1) + " KB" : "未见"}`;
          }
        } else {
          statusHtml = `<span class="pill-tag err"><span class="led led-err"></span>离线</span>`;
          detailHtml = `<span style="color:#8c1717;">${escapeHtml(pr.error || "连接超时")}</span>`;
        }
      }
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td><input type="checkbox" data-c-en ${c.enabled ? "checked" : ""} /></td>
        <td><input class="aqua-input" data-c-name style="width:128px; height:20px; font-size:11.5px;" value="${escapeHtml(c.name)}" /></td>
        <td>
          <select class="aqua-select" data-c-plat style="width:64px; height:20px; font-size:11px; padding-right:20px;">
            <option value="3ds" ${c.platform === "3ds" ? "selected" : ""}>3DS</option>
            <option value="psv" ${c.platform === "psv" ? "selected" : ""}>PSV</option>
          </select>
        </td>
        <td style="white-space:nowrap;">
          <input class="aqua-input" data-c-host style="width:118px; height:20px; font-family:var(--aqua-mono); font-size:11.5px;" value="${escapeHtml(c.host)}" /> :
          <input type="number" class="aqua-input" data-c-port style="width:54px; height:20px; font-family:var(--aqua-mono); font-size:11.5px;" value="${c.port}" />
        </td>
        <td>${statusHtml}</td>
        <td>${detailHtml}</td>
        <td><button class="aqua-btn aqua-btn-small" data-c-del style="min-width:26px; padding:0 5px;" title="移除此设备">×</button></td>`;
      tr.querySelector("[data-c-en]").onchange = (e) => { c.enabled = e.target.checked; saveConsolesFleet(); };
      tr.querySelector("[data-c-name]").onchange = (e) => { c.name = e.target.value.trim() || c.id; saveConsolesFleet(); };
      tr.querySelector("[data-c-plat]").onchange = (e) => {
        c.platform = e.target.value;
        if (c.platform === "psv" && Number(c.port) === 5000) c.port = 1337;
        if (c.platform === "3ds" && Number(c.port) === 1337) c.port = 5000;
        saveConsolesFleet();
        renderFleet();
      };
      tr.querySelector("[data-c-host]").onchange = (e) => { c.host = e.target.value.trim(); saveConsolesFleet(); };
      tr.querySelector("[data-c-port]").onchange = (e) => { c.port = Number(e.target.value || (c.platform === "psv" ? 1337 : 5000)); saveConsolesFleet(); };
      tr.querySelector("[data-c-del]").onclick = async () => {
        state.consoles.splice(idx, 1);
        await saveConsolesFleet();
        renderFleet();
      };
      tbody.appendChild(tr);
    });
  }

  async function probeFleet() {
    setStatus("正在并行探测四台掌机 FTP…");
    switchTab("fleet");
    logConsole("[FTP] Probing configured 3DS & PS Vita consoles in parallel...");
    try {
      const data = await api("/api/consoles/probe", { method: "POST", body: JSON.stringify({ timeout: 3.5 }) });
      (data.results || []).forEach((r) => {
        state.probeResults[r.id] = r;
        logConsole(`  [${r.name}] ${r.online ? "ONLINE" : "OFFLINE (" + r.error + ")"}`);
      });
      renderFleet();
      setStatus("掌机探测完成");
    } catch (e) {
      logConsole(`[ERROR] Probe failed: ${e.message}`);
      setStatus(`探测失败: ${e.message}`);
    }
  }

  // --- Job Runner & Polling ---
  function watchJob(jobId, onDone) {
    state.activeJobId = jobId;
    if (state.jobPollTimer) clearInterval(state.jobPollTimer);
    const bar = $("job-progress-bar");
    const pill = $("job-status-pill");
    bar.className = "aqua-progress-fill barber";
    pill.className = "pill-tag warn";
    pill.textContent = "执行中…";

    const poll = async () => {
      try {
        const data = await api(`/api/jobs/${encodeURIComponent(jobId)}`);
        const j = data.job;
        const elapsed = Math.max(0, Math.round((j.finished_at || Date.now() / 1000) - (j.started_at || Date.now() / 1000)));
        bar.style.width = `${Math.max(8, j.progress || 0)}%`;
        $("job-console").textContent = (j.logs || []).join("\n");
        $("job-console").scrollTop = $("job-console").scrollHeight;
        if (j.status === "running") {
          pill.textContent = `执行中 ${elapsed}s…`;
        } else {
          clearInterval(state.jobPollTimer);
          state.jobPollTimer = null;
          bar.classList.remove("barber");
          if (j.status === "done") {
            pill.className = "pill-tag ok";
            pill.textContent = `完成 (${elapsed}s)`;
            setStatus(`任务 ${j.kind} 已完成（耗时 ${elapsed}s）`);
            if (onDone) await onDone(j);
          } else {
            pill.className = "pill-tag err";
            pill.textContent = `失败 (${elapsed}s)`;
            bar.classList.add("danger");
            setStatus(`任务失败: ${j.error}`);
          }
        }
      } catch (e) {
        clearInterval(state.jobPollTimer);
      }
    };
    poll();
    state.jobPollTimer = setInterval(poll, 700);
  }

  // --- Actions ---
  function openNewThemeSheet() {
    openSheet({
      icon: ICON_APP,
      title: "新建双平台主题项目",
      desc: "粘贴 YouTube / B站链接（支持 BV 号、b23.tv、分P、分享文案）或本地 MP4 路径；创建后可直接拉流抽帧并生成 3DS + PSV 双套主题。",
      html: `
        <div class="form-row"><label style="width:90px;">主题标题：</label><input class="aqua-input flex-1" id="sh-title" placeholder="例如：24_ZUTOMAYO_StudyMe（留空自动抓标题）" /></div>
        <div class="form-row"><label style="width:90px;">视频链接：</label><input class="aqua-input flex-1" id="sh-yt" placeholder="https://www.bilibili.com/video/BV... 或 youtu.be/..." /></div>
        <div class="form-row"><label style="width:90px;">或本地 MP4：</label><input class="aqua-input flex-1" id="sh-vid" placeholder="/Users/..." /></div>`,
      buttons: [
        { label: "取消", onClick: closeSheet },
        {
          label: "创建项目",
          primary: true,
          onClick: async () => {
            const title = $("sh-title").value.trim() || `theme_${Date.now()}`;
            const yt = $("sh-yt").value.trim();
            const vid = $("sh-vid").value.trim();
            closeSheet();
            const res = await api("/api/projects", {
              method: "POST",
              body: JSON.stringify({ title, youtube_url: yt, video_path: vid }),
            });
            await refreshProjects(res.project.id);
            switchTab("ingest");
            setStatus(`已创建项目 ${res.project.id}`);
          },
        },
      ],
    });
  }

  function openAboutSheet() {
    const credits = state.status?.credits || [];
    const html = `
      <div style="font-size:11.5px; background:#fff; border:1px solid #b5b5b5; border-radius:4px; padding:8px 10px; max-height:260px; overflow-y:auto;">
        ${credits
          .map(
            (c) => `<div style="margin-bottom:9px; padding-bottom:7px; border-bottom:1px solid #ececec;">
              <div style="display:flex; justify-content:space-between; gap:8px; align-items:baseline;">
                <strong>${escapeHtml(c.name)}</strong>
                <span style="color:#4b678a; font-size:10.5px;">${escapeHtml(c.license || "")}</span>
              </div>
              <div style="color:#444; font-size:11px; margin-top:2px;">
                ${c.author ? `作者：${escapeHtml(c.author)} · ` : ""}${c.role ? escapeHtml(c.role) : ""}
              </div>
              <div style="color:#333; margin-top:2px;">${escapeHtml(c.notice || "")}</div>
              ${c.url ? `<div style="margin-top:2px;"><a href="${escapeHtml(c.url)}" target="_blank" rel="noopener" style="color:#1b62c4; text-decoration:underline; word-break:break-all;">${escapeHtml(c.url)}</a></div>` : ""}
            </div>`
          )
          .join("")}
      </div>`;
    openSheet({
      icon: ICON_APP,
      title: `Handheld Theme Studio v${state.status?.version || "1.0.0"} — 关于与第三方开源声明`,
      desc: "本软件为 100% 本地运行的 3DS + PS Vita 主题与动态壁纸工作站。所有外部编解码器与下载工具均以独立子进程调用，以下为完整第三方项目致谢与许可说明：",
      html,
      buttons: [{ label: "好", primary: true, onClick: closeSheet }],
    });
  }

  async function runIngest() {
    if (!state.current) return;
    await persistCurrent();
    switchTab("fleet");
    const res = await api(`/api/projects/${encodeURIComponent(state.current.id)}/ingest`, {
      method: "POST",
      body: JSON.stringify({
        source_url: state.current.source.source_url,
        cookies_browser: state.current.source.cookies_browser,
        apply_autopick: true,
        strip_count: 24,
      }),
    });
    watchJob(res.job_id, async () => {
      await refreshProjects(state.current.id);
      switchTab("ingest");
    });
  }

  async function runBuild(target = "both") {
    if (!state.current) return;
    await persistCurrent();
    switchTab("fleet");
    const res = await api(`/api/projects/${encodeURIComponent(state.current.id)}/build`, {
      method: "POST",
      body: JSON.stringify({ target }),
    });
    watchJob(res.job_id, async () => {
      await refreshProjects(state.current.id);
    });
  }

  async function runValidate() {
    if (!state.current) return;
    setStatus("正在执行强制硬件安检（立体声解码回环 / VTV1 逐帧 zlib）…");
    try {
      const res = await api(`/api/projects/${encodeURIComponent(state.current.id)}/validate`, {
        method: "POST",
        body: "{}",
      });
      state.current = res.project;
      renderCurrentProject();
      renderDrawer();
      setStatus("硬件安检完成");
    } catch (e) {
      setStatus(`安检失败: ${e.message}`);
    }
  }

  function promptDeployCurrent() {
    if (!state.current) return;
    const selected = state.consoles.filter((c) => c.enabled);
    if (!selected.length) {
      openSheet({
        icon: ICON_CAUTION,
        title: "尚未勾选目标掌机",
        desc: "请先在「多机推送与安检」标签页勾选至少一台 3DS 或 PS Vita。",
        buttons: [{ label: "去勾选", primary: true, onClick: () => { closeSheet(); switchTab("fleet"); } }],
      });
      return;
    }
    const touchesPsv = selected.some((c) => c.platform === "psv") && $("chk-deploy-appdb").checked;
    const names = selected.map((c) => c.name).join("、");
    openSheet({
      icon: ICON_CAUTION,
      title: `确认推送「${state.current.title}」至 ${selected.length} 台掌机？`,
      desc: touchesPsv
        ? `目标设备：${names}。推送前将强制执行双平台安全闸门；PSV 写入 app.db 前会自动备份、使用 8KB 安全块上传并执行 SHA-256 回读校验（异常自动回滚）。`
        : `目标设备：${names}。推送前将强制复验 3DS 立体声 BCSTM 与解码回环，不通过即直接拦截。`,
      buttons: [
        { label: "取消", onClick: closeSheet },
        {
          label: "确认推送",
          primary: true,
          onClick: async () => {
            closeSheet();
            switchTab("fleet");
            const res = await api("/api/deploy", {
              method: "POST",
              body: JSON.stringify({
                project_ids: [state.current.id],
                console_ids: selected.map((c) => c.id),
                register_db: $("chk-deploy-appdb").checked,
                force: $("chk-deploy-force").checked,
              }),
            });
            watchJob(res.job_id);
          },
        },
      ],
    });
  }

  // --- Wire Events ---
  function bindEvents() {
    document.querySelectorAll(".aqua-tab").forEach((btn) => {
      btn.onclick = () => switchTab(btn.dataset.tab);
    });

    const toggleDrawer = () => {
      const dr = $("aqua-drawer");
      dr.classList.toggle("collapsed");
      $("tb-drawer").classList.toggle("active", !dr.classList.contains("collapsed"));
    };
    $("tb-drawer").onclick = toggleDrawer;
    $("btn-toggle-drawer-dot").onclick = toggleDrawer;
    $("btn-toggle-toolbar").onclick = () => {
      const tb = $("aqua-toolbar");
      tb.style.display = tb.style.display === "none" ? "flex" : "none";
    };
    $("btn-refresh-all-dot").onclick = () => refreshProjects();

    $("tb-new").onclick = openNewThemeSheet;
    $("btn-drawer-new").onclick = openNewThemeSheet;
    $("btn-drawer-validate-all").onclick = async () => {
      switchTab("fleet");
      setStatus("正在并行安检全部主题…");
      const res = await api("/api/validate-all", { method: "POST", body: "{}" });
      watchJob(res.job_id, async () => {
        await refreshProjects(state.currentId);
      });
    };
    $("btn-drawer-del").onclick = () => {
      if (!state.current) return;
      const pid = state.current.id;
      const title = state.current.title || pid;
      openSheet({
        icon: ICON_CAUTION,
        title: `确定删除项目「${title}」？`,
        desc: "仅删除工作站内的项目配置与临时构建缓存，不会删掉你外部原始视频文件，也不会动掌机里已装的主题。",
        buttons: [
          { label: "取消", onClick: closeSheet },
          {
            label: "删除项目",
            primary: true,
            onClick: async () => {
              closeSheet();
              await api(`/api/projects/${encodeURIComponent(pid)}`, { method: "DELETE" });
              state.currentId = null;
              state.current = null;
              await refreshProjects();
              setStatus(`已删除项目 ${pid}`);
            },
          },
        ],
      });
    };
    $("btn-menu-new").onclick = openNewThemeSheet;

    const doImport = () => {
      openSheet({
        icon: ICON_APP,
        title: "从本地文件夹导入已有 3DS / PSV 主题",
        desc: "输入存放 3DS (*.zip) 或 PSV (含 theme.xml 的文件夹) 的本地目录路径，留空则扫描环境变量 HTS_IMPORT_DIR。",
        html: `<div class="form-row"><label style="width:86px;">目录路径：</label><input class="aqua-input flex-1" id="sh-imp-dir" placeholder="/path/to/themes 或 D:\\3DS_Themes" /></div>`,
        buttons: [
          { label: "取消", onClick: closeSheet },
          {
            label: "开始扫描导入",
            primary: true,
            onClick: async () => {
              const dir = $("sh-imp-dir").value.trim();
              closeSheet();
              setStatus("正在扫描并索引本地主题库…");
              const res = await api("/api/import-existing", {
                method: "POST",
                body: JSON.stringify({ source_dir: dir, overwrite: false }),
              });
              await refreshProjects();
              setStatus(res.count ? `导入完成：新增 ${res.count} 套，跳过 ${res.skipped.length} 套` : (res.note || "未发现可导入的新主题"));
            },
          },
        ],
      });
    };
    $("tb-import").onclick = doImport;
    $("btn-menu-import").onclick = doImport;

    $("btn-add-console").onclick = async () => {
      state.consoles.push({
        id: `dev_${Date.now().toString(36)}`,
        name: "新 3DS / PSV",
        platform: "3ds",
        host: "192.168.1.100",
        port: 5000,
        id0_hint: "",
        enabled: true,
      });
      await saveConsolesFleet();
      renderFleet();
    };

    // Global keyboard UX: Esc closes open Aqua Sheet
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && $("sheet-backdrop").classList.contains("open")) {
        closeSheet();
      }
    });

    $("tb-save").onclick = async () => { await persistCurrent(); setStatus("项目配置已保存至 project.json"); };
    $("btn-save-meta").onclick = async () => { await persistCurrent(); setStatus("主题信息已保存"); };
    $("tb-validate").onclick = runValidate;
    $("btn-validate-3ds").onclick = runValidate;
    $("tb-build").onclick = () => runBuild("both");
    $("btn-menu-build").onclick = () => runBuild("both");
    $("btn-build-3ds").onclick = () => runBuild("3ds");
    $("btn-build-psv").onclick = () => runBuild("psv");
    $("tb-deploy").onclick = promptDeployCurrent;
    $("btn-deploy-current").onclick = promptDeployCurrent;

    $("btn-probe-fleet").onclick = probeFleet;
    $("btn-menu-probe").onclick = probeFleet;
    $("btn-run-ingest").onclick = runIngest;

    $("tb-about").onclick = openAboutSheet;
    $("btn-apple-about").onclick = openAboutSheet;
    $("btn-menu-about").onclick = openAboutSheet;
    $("btn-menu-help").onclick = openAboutSheet;
    $("btn-status-credits").onclick = openAboutSheet;

    $("drawer-search").oninput = renderDrawer;

    // 3DS Live controls
    $("btn-3ds-view-live").onclick = () => {
      state.view3dsMode = "live";
      state.live3dsTop = true;
      state.live3dsBot = true;
      update3dsPreviewImages();
    };
    $("btn-3ds-view-built").onclick = () => {
      state.view3dsMode = "built";
      state.live3dsTop = false;
      state.live3dsBot = false;
      update3dsPreviewImages();
    };
    $("sld-3ds-hinge").oninput = () => {
      $("lbl-3ds-hinge").textContent = `${$("sld-3ds-hinge").value}px`;
      update3dsPreviewImages();
    };
    $("sld-3ds-hinge").onchange = () => persistCurrent();
    $("sel-3ds-mode").onchange = () => persistCurrent();
    $("chk-3ds-enabled").onchange = () => persistCurrent();
    $("chk-3ds-bgm").onchange = () => persistCurrent();
    $("chk-3ds-reuse-bgm").onchange = () => persistCurrent();

    function apply3dsTime(which, val, immediate, save) {
      const t = Math.max(0, Number(val || 0));
      if (which === "top") {
        $("sld-3ds-top").value = t.toFixed(1);
        $("num-3ds-top").value = t.toFixed(1);
        if (state.current?.source?.video_path) {
          state.live3dsTop = true;
          scrub3dsTop(build3dsFrameUrl(state.current.id, t, "top"), immediate);
        }
      } else {
        $("sld-3ds-bot").value = t.toFixed(1);
        $("num-3ds-bot").value = t.toFixed(1);
        if (state.current?.source?.video_path) {
          state.live3dsBot = true;
          scrub3dsBot(build3dsFrameUrl(state.current.id, t, "bot"), immediate);
        }
      }
      if (save) persistCurrent();
    }
    $("sld-3ds-top").oninput = () => apply3dsTime("top", $("sld-3ds-top").value, false, false);
    $("sld-3ds-top").onchange = () => apply3dsTime("top", $("sld-3ds-top").value, true, true);
    $("num-3ds-top").onchange = () => apply3dsTime("top", $("num-3ds-top").value, true, true);
    $("sld-3ds-bot").oninput = () => apply3dsTime("bot", $("sld-3ds-bot").value, false, false);
    $("sld-3ds-bot").onchange = () => apply3dsTime("bot", $("sld-3ds-bot").value, true, true);
    $("num-3ds-bot").onchange = () => apply3dsTime("bot", $("num-3ds-bot").value, true, true);
    $("chk-3ds-top-sub").onchange = () => {
      if (state.current?.source?.video_path) state.live3dsTop = true;
      update3dsPreviewImages();
      persistCurrent();
    };
    $("chk-3ds-bot-sub").onchange = () => {
      if (state.current?.source?.video_path) state.live3dsBot = true;
      update3dsPreviewImages();
      persistCurrent();
    };
    $("sel-3ds-panel-filter").onchange = apply3dsFilterClasses;
    $("chk-3ds-hud").onchange = apply3dsFilterClasses;
    $("chk-3ds-rgb565").onchange = update3dsPreviewImages;
    $("sld-3ds-bgm-max").oninput = () => {
      $("lbl-3ds-bgm-max").textContent = `${$("sld-3ds-bgm-max").value}s`;
      update3dsBudgetBar();
    };
    $("sld-3ds-bgm-max").onchange = () => persistCurrent();
    $("sld-3ds-bgm-gain").oninput = () => {
      $("lbl-3ds-bgm-gain").textContent = `${Number($("sld-3ds-bgm-gain").value).toFixed(1)}dB`;
    };
    $("sld-3ds-bgm-gain").onchange = () => persistCurrent();

    // PSV controls
    $("sel-psv-res").onchange = () => {
      updatePsvFluidityBar();
      persistCurrent();
      if (state.current) renderPsvPages(state.current, Math.max(30, state.current.source?.duration_sec || 240));
    };
    $("sel-psv-fps").onchange = () => {
      updatePsvFluidityBar();
      persistCurrent();
      if (state.current) renderPsvPages(state.current, Math.max(30, state.current.source?.duration_sec || 240));
    };
    $("inp-psv-frames").onchange = () => persistCurrent();
    $("chk-psv-enabled").onchange = () => persistCurrent();
    $("chk-psv-reuse-bgm").onchange = () => persistCurrent();
    $("sld-psv-gain").onchange = () => persistCurrent();
    $("sel-psv-panel-filter").onchange = applyPsvFilterClasses;
    $("chk-psv-hud").onchange = applyPsvFilterClasses;
    $("chk-psv-vtvsim").onchange = () => {
      if (state.current) renderPsvPages(state.current, Math.max(30, state.current.source?.duration_sec || 240));
    };
    $("chk-psv-animate").onchange = () => {
      if (state.current) renderPsvPages(state.current, Math.max(30, state.current.source?.duration_sec || 240));
    };
    $("sld-psv-gain").oninput = () => {
      $("lbl-psv-gain").textContent = `${Number($("sld-psv-gain").value).toFixed(1)}dB`;
    };
    $("btn-psv-sort-chrono").onclick = async () => {
      if (!state.current) return;
      const pages = state.current.theme_psv.pages || [];
      pages.sort((a, b) => Number(a.start_sec || 0) - Number(b.start_sec || 0));
      pages.forEach((x, i) => (x.page = i + 1));
      await persistCurrent();
      renderCurrentProject();
      setStatus("已按视频时间轴先后重排 PSV 页面");
    };
    $("btn-psv-add-page").onclick = async () => {
      if (!state.current) return;
      const pages = state.current.theme_psv.pages || [];
      const last = pages.length ? Number(pages[pages.length - 1].start_sec || 0) : 10;
      pages.push({ page: pages.length + 1, start_sec: Math.round((last + 15) * 10) / 10, label: `Page ${pages.length + 1}` });
      await persistCurrent();
      renderCurrentProject();
    };
  }

  async function init() {
    bindEvents();
    try {
      state.status = await api("/api/status");
      const t = state.status.tools || {};
      const required = state.status.required_tools || ["kame_tools", "brstm_converter", "at9"];
      const missing = required.filter((k) => !t[k]);
      const plat = (state.status.platform || "local").toUpperCase();
      const mb = state.status.media_backend || "native";
      $("menubar-tools-led").className = "led " + (missing.length ? "led-warn" : "led-ok");
      $("menubar-tools-text").textContent = missing.length
        ? `缺工具: ${missing.join(", ")}`
        : `工具链齐全 (${plat} · ${mb})`;
      $("status-right").textContent = `Mac OS X Aqua (2000) · ${plat} (${mb}) · 100% Localhost (127.0.0.1)`;
      await Promise.all([refreshProjects(), loadConsoles()]);
      setStatus(`已载入 ${state.projects.length} 套主题项目`);
    } catch (e) {
      setStatus(`初始化失败: ${e.message}`);
    }
  }

  init();
})();
