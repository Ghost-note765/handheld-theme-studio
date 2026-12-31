/* 影格 / Shadow Cube / シャドウキューブ — Frontend Controller (Aqua 2000 Workbench) */
(() => {
  function appDisplayName() {
    return (window.HTS_I18N && window.HTS_I18N.appName) ? window.HTS_I18N.appName() : "影格";
  }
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
    shellId: localStorage.getItem("hts_3ds_shell") || "n3dsll_pearl_white",
    favoriteShells: null,  // null = inherit from consoles.json; array = user-managed ★ favorites persisted in prefs.json
    hwCursor: 1,           // default on Nintendo 3DS Camera so top-screen floating 3D logo is immediately visible
    hwScrollPct: 0,        // 0..100 horizontal pan for SlowScroll top panorama
    hwBannerMode: 0,       // 0=auto(follows cursor occupied/empty), 1=force Game Logo, 2=force Folder Logo, 3=force Hide
    hwZoomLevel: 1,        // 0=large(4x2), 1=classic(5x3), 2=small(6x4)
    hwAutoScrollTimer: null,
    hwAutoScrollDir: 1,
    xyTarget: "top",       // "top" | "bot" active screen for X/Y/Zoom framing editor
    xy3ds: {
      top: { ox: 0, oy: 0, zoom: 1.0 },
      bot: { ox: 0, oy: 0, zoom: 1.0 },
    },
    xyBaked: {
      top: { ox: 0, oy: 0, zoom: 1.0 },
      bot: { ox: 0, oy: 0, zoom: 1.0 },
    },
    hwBotPage: 0,          // active bottom-screen frame index (0..2) for PageScroll / BounceScroll
    hwBotBounceStep: 0,    // 0->1->2->1 cycle index for BounceScroll
    portraitPageIdx: 0,    // active cross-hinge page index (0..2) in Portrait Hinge mode
    history: {},           // { [pid]: { past: string[], future: string[], current: string|null } }
    isRestoringHistory: false,
    collapsedFolders: {},  // { folderName: true } persisted in prefs.json
    folderFilter: "__all__",
  };

  function numOr(v, fallback) {
    if (v === "" || v === null || v === undefined) return fallback;
    const n = Number(v);
    return Number.isFinite(n) ? n : fallback;
  }

  // Authentic official 3DS / 2DS family OPEN-INTERIOR shell colorways + real-world millimeter-derived physical hinge gap (in 3DS pixels, where screen height = 240px)
  // Old 3DS Small: 15.5mm / 0.192mm/px = 81px | New 3DS Small: 16.5mm / 0.211mm/px = 78px
  // Old 3DS LL: 18.5mm / 0.2655mm/px = 70px | New 3DS LL: 17.5mm / 0.2655mm/px = 66px | New 2DS LL: 16.0mm / 0.2655mm/px = 60px
  const SHELL_3DS_VAR_KEYS = [
    "--ds-body-top", "--ds-body-bot", "--ds-lid-top", "--ds-lid-bot", "--ds-lid-text",
    "--ds-border", "--ds-inner-stroke", "--ds-bezel", "--ds-bezel-accent",
    "--ds-bezel-top", "--ds-bezel-top-accent", "--ds-bezel-bot", "--ds-bezel-bot-accent",
    "--ds-hinge-a", "--ds-hinge-mid", "--ds-hinge-b",
    "--ds-pad", "--ds-pad-border", "--ds-cpad", "--ds-cpad-hi", "--ds-cpad-border",
    "--ds-cstick", "--ds-cstick-hi", "--ds-cstick-border",
    "--ds-btn", "--ds-btn-text", "--ds-text",
  ];
  const SHELL_3DS_PRESETS = [
    // New 3DS LL (body-colored ABXY with SFC 4-color printed letters + C-stick + IR tracker)
    { id: "n3dsll_pearl_white", group: "New 3DS / New 3DS LL", name: "New 3DS LL · 珍珠白", family: "new3dsll", hasIpsLottery: true, hingePx: 66, hingeMm: "17.5mm", modelTag: "NEW 3DS LL",
      vars: { "--ds-body-top": "#fbfcfe", "--ds-body-bot": "#eef2f7", "--ds-border": "#aeb7c6", "--ds-bezel": "#eef1f6", "--ds-bezel-accent": "#c8d0de", "--ds-hinge-a": "#eaedf4", "--ds-hinge-b": "#d0d7e4", "--ds-pad": "#e6eaf1", "--ds-pad-border": "#b5bfd0", "--ds-cpad": "#dce1ea", "--ds-cpad-hi": "#f7f9fc", "--ds-cpad-border": "#aeb8ca", "--ds-cstick": "#cfd6e2", "--ds-cstick-hi": "#f2f5fa", "--ds-btn": "#f5f7fb", "--ds-text": "#636e82" } },
    { id: "n3dsll_metallic_black", group: "New 3DS / New 3DS LL", name: "New 3DS LL · 金属黑", family: "new3dsll", hasIpsLottery: true, hingePx: 66, hingeMm: "17.5mm", modelTag: "NEW 3DS LL",
      vars: { "--ds-body-top": "#313642", "--ds-body-bot": "#20242d", "--ds-border": "#586174", "--ds-inner-stroke": "rgba(255,255,255,0.20)", "--ds-bezel": "#111319", "--ds-bezel-accent": "#343b4c", "--ds-bezel-bot": "#1f232c", "--ds-bezel-bot-accent": "#3a4152", "--ds-hinge-a": "#2b303b", "--ds-hinge-b": "#191c24", "--ds-pad": "#3a404f", "--ds-pad-border": "#5c657a", "--ds-cpad": "#454c5d", "--ds-cpad-hi": "#626b7f", "--ds-cstick": "#4c5466", "--ds-cstick-hi": "#6a7388", "--ds-btn": "#2e3442", "--ds-text": "#c4cde0" } },
    { id: "n3dsll_metallic_blue", group: "New 3DS / New 3DS LL", name: "New 3DS LL · 金属蓝", family: "new3dsll", hasIpsLottery: true, hingePx: 66, hingeMm: "17.5mm", modelTag: "NEW 3DS LL",
      vars: { "--ds-body-top": "#254e92", "--ds-body-bot": "#18376e", "--ds-border": "#5c8ed8", "--ds-inner-stroke": "rgba(255,255,255,0.28)", "--ds-bezel": "#101622", "--ds-bezel-accent": "#2a4370", "--ds-bezel-bot": "#1a3970", "--ds-bezel-bot-accent": "#3b65aa", "--ds-hinge-a": "#224888", "--ds-hinge-b": "#143060", "--ds-pad": "#2b569e", "--ds-pad-border": "#5d8cd4", "--ds-cpad": "#3a609c", "--ds-cpad-hi": "#6286be", "--ds-cstick": "#3e629c", "--ds-cstick-hi": "#688bc2", "--ds-btn": "#1f4380", "--ds-text": "#d4e6ff" } },
    { id: "n3dsll_metallic_red", group: "New 3DS / New 3DS LL", name: "New 3DS LL · 金属红", family: "new3dsll", hasIpsLottery: true, hingePx: 66, hingeMm: "17.5mm", modelTag: "NEW 3DS LL",
      vars: { "--ds-body-top": "#a82d3b", "--ds-body-bot": "#7d1c28", "--ds-border": "#de6c78", "--ds-inner-stroke": "rgba(255,255,255,0.26)", "--ds-bezel": "#171115", "--ds-bezel-accent": "#4d232b", "--ds-bezel-bot": "#7e1d29", "--ds-bezel-bot-accent": "#b54452", "--ds-hinge-a": "#982633", "--ds-hinge-b": "#6e1722", "--ds-pad": "#b03644", "--ds-pad-border": "#df7480", "--ds-cpad": "#9c4650", "--ds-cpad-hi": "#c06c76", "--ds-cstick": "#98444e", "--ds-cstick-hi": "#bd6a74", "--ds-btn": "#8c222f", "--ds-text": "#ffe0e4" } },
    { id: "n3dsll_lime_black", group: "New 3DS / New 3DS LL", name: "New 3DS LL · 青柠黑", family: "new3dsll", hasIpsLottery: true, hingePx: 66, hingeMm: "17.5mm", modelTag: "NEW 3DS LL",
      vars: { "--ds-body-top": "#2b2f38", "--ds-body-bot": "#1b1e25", "--ds-border": "#88d640", "--ds-inner-stroke": "rgba(255,255,255,0.16)", "--ds-bezel": "#111318", "--ds-bezel-accent": "#323844", "--ds-bezel-bot": "#1c2028", "--ds-bezel-bot-accent": "#363c4a", "--ds-hinge-a": "#262a32", "--ds-hinge-b": "#161920", "--ds-pad": "#353a46", "--ds-pad-border": "#545b6c", "--ds-cpad": "#424856", "--ds-cpad-hi": "#5f6678", "--ds-cstick": "#4a5160", "--ds-cstick-hi": "#687082", "--ds-btn": "#292e38", "--ds-text": "#bcc6d8" } },
    // New 3DS Small (solid SFC 4-color ABXY buttons + C-stick + IR tracker)
    { id: "n3ds_white", group: "New 3DS / New 3DS LL", name: "New 3DS 小三 · 经典白", family: "new3ds", hasIpsLottery: true, hingePx: 78, hingeMm: "16.5mm", modelTag: "NEW 3DS",
      vars: { "--ds-body-top": "#ffffff", "--ds-body-bot": "#f2f4f8", "--ds-border": "#b6bfce", "--ds-bezel": "#eef1f6", "--ds-bezel-accent": "#cdd4e2", "--ds-hinge-a": "#eceff5", "--ds-hinge-b": "#d4dbe7", "--ds-pad": "#e6eaf2", "--ds-pad-border": "#b8c1d1", "--ds-cpad": "#dde2eb", "--ds-cpad-hi": "#f8fafd", "--ds-cstick": "#cfd6e2", "--ds-cstick-hi": "#f3f6fb", "--ds-btn": "#f5f7fb", "--ds-text": "#5e687c" } },

    // Old 3DS LL (two-tone models have solid matte/pearl WHITE or matte BLACK interiors; outer shell color only peeks at the rim)
    { id: "o3dsll_white", group: "Old 3DS LL", name: "Old 3DS LL · 纯白", family: "oldll", hasIpsLottery: false, hingePx: 70, hingeMm: "18.5mm", modelTag: "OLD 3DS LL",
      vars: { "--ds-body-top": "#fdfeff", "--ds-body-bot": "#eff2f7", "--ds-border": "#aeb7c6", "--ds-bezel": "#edf0f5", "--ds-bezel-accent": "#cbd2df", "--ds-hinge-a": "#eceff5", "--ds-hinge-b": "#d1d8e5", "--ds-pad": "#e4e8f0", "--ds-pad-border": "#b3bccd", "--ds-cpad": "#dce1ea", "--ds-cpad-hi": "#f8fafd", "--ds-btn": "#f3f5f9", "--ds-btn-text": "#6e788a", "--ds-text": "#667082" } },
    { id: "o3dsll_silver_black", group: "Old 3DS LL", name: "Old 3DS LL · 银黑", family: "oldll", hasIpsLottery: false, hingePx: 70, hingeMm: "18.5mm", modelTag: "OLD 3DS LL",
      vars: { "--ds-body-top": "#2b2f38", "--ds-body-bot": "#1b1e25", "--ds-border": "#bcc4d2", "--ds-inner-stroke": "rgba(255,255,255,0.16)", "--ds-bezel": "#181b22", "--ds-bezel-accent": "#343a47", "--ds-hinge-a": "#262a33", "--ds-hinge-b": "#161920", "--ds-pad": "#333844", "--ds-pad-border": "#50586a", "--ds-cpad": "#3f4554", "--ds-cpad-hi": "#5c6476", "--ds-btn": "#2b303a", "--ds-btn-text": "#b8c1d4", "--ds-text": "#aeb8cc" } },
    { id: "o3dsll_pink_white", group: "Old 3DS LL", name: "Old 3DS LL · 粉白", family: "oldll", hasIpsLottery: false, hingePx: 70, hingeMm: "18.5mm", modelTag: "OLD 3DS LL",
      vars: { "--ds-body-top": "#fcfcfd", "--ds-body-bot": "#f0f2f6", "--ds-border": "#e89ec0", "--ds-bezel": "#f1f3f7", "--ds-bezel-accent": "#d3d8e3", "--ds-hinge-a": "#eff1f6", "--ds-hinge-b": "#d8dde7", "--ds-pad": "#e8ebf2", "--ds-pad-border": "#bcc3d2", "--ds-cpad": "#dfe4ec", "--ds-cpad-hi": "#fafbfd", "--ds-btn": "#f6f7fa", "--ds-btn-text": "#6d7585", "--ds-text": "#6c7484" } },
    { id: "o3dsll_mint_white", group: "Old 3DS LL", name: "Old 3DS LL · 薄荷白", family: "oldll", hasIpsLottery: false, hingePx: 70, hingeMm: "18.5mm", modelTag: "OLD 3DS LL",
      vars: { "--ds-body-top": "#fcfdfd", "--ds-body-bot": "#eff3f4", "--ds-border": "#79cdb5", "--ds-bezel": "#f0f4f5", "--ds-bezel-accent": "#cdd8da", "--ds-hinge-a": "#eef3f4", "--ds-hinge-b": "#d5dfe1", "--ds-pad": "#e7edee", "--ds-pad-border": "#b8c6c9", "--ds-cpad": "#dee6e8", "--ds-cpad-hi": "#f9fcfc", "--ds-btn": "#f5f8f8", "--ds-btn-text": "#69767a", "--ds-text": "#677478" } },

    // Old 3DS Small (ALL colorways have a glossy solid-BLACK upper inner faceplate + colored lower deck + gray Circle Pad + joined 3-key bar)
    { id: "o3ds_misty_pink", group: "Old 3DS 小三", name: "Old 3DS 小三 · 迷雾粉", family: "oldsmall", hasIpsLottery: false, hingePx: 81, hingeMm: "15.5mm", modelTag: "OLD 3DS",
      vars: { "--ds-lid-top": "#1c1f26", "--ds-lid-bot": "#101218", "--ds-lid-text": "#8d95a8", "--ds-body-top": "#f4b6ce", "--ds-body-bot": "#e392b2", "--ds-border": "#c97496", "--ds-bezel-top": "#0d0f14", "--ds-bezel-top-accent": "#282c36", "--ds-bezel-bot": "#e89ebb", "--ds-bezel-bot-accent": "#c87596", "--ds-hinge-a": "#eda7c2", "--ds-hinge-b": "#d480a1", "--ds-pad": "#f3c7d8", "--ds-pad-border": "#c77897", "--ds-cpad": "#d9dde4", "--ds-cpad-hi": "#f5f7fa", "--ds-cpad-border": "#a4acb9", "--ds-btn": "#f7d4e2", "--ds-btn-text": "#783a54", "--ds-text": "#70344e" } },
    { id: "o3ds_aqua_blue", group: "Old 3DS 小三", name: "Old 3DS 小三 · 水蓝", family: "oldsmall", hasIpsLottery: false, hingePx: 81, hingeMm: "15.5mm", modelTag: "OLD 3DS",
      vars: { "--ds-lid-top": "#181d24", "--ds-lid-bot": "#0e1218", "--ds-lid-text": "#8a96a6", "--ds-body-top": "#48b6d2", "--ds-body-bot": "#2892b0", "--ds-border": "#247d99", "--ds-bezel-top": "#0c0f14", "--ds-bezel-top-accent": "#252e38", "--ds-bezel-bot": "#319cb9", "--ds-bezel-bot-accent": "#1e758f", "--ds-hinge-a": "#3ca8c5", "--ds-hinge-b": "#20819d", "--ds-pad": "#66c5de", "--ds-pad-border": "#217a94", "--ds-cpad": "#d9dee5", "--ds-cpad-hi": "#f4f7fa", "--ds-cpad-border": "#9fa8b5", "--ds-btn": "#5ac0db", "--ds-btn-text": "#0c4252", "--ds-text": "#e6fbff" } },
    { id: "o3ds_cosmo_black", group: "Old 3DS 小三", name: "Old 3DS 小三 · 宇宙黑", family: "oldsmall", hasIpsLottery: false, hingePx: 81, hingeMm: "15.5mm", modelTag: "OLD 3DS",
      vars: { "--ds-lid-top": "#181b22", "--ds-lid-bot": "#0d0f14", "--ds-lid-text": "#8690a3", "--ds-body-top": "#2a2f3a", "--ds-body-bot": "#191d24", "--ds-border": "#4d5669", "--ds-inner-stroke": "rgba(255,255,255,0.18)", "--ds-bezel-top": "#0b0d12", "--ds-bezel-top-accent": "#272c38", "--ds-bezel-bot": "#1f232d", "--ds-bezel-bot-accent": "#3e4658", "--ds-hinge-a": "#232833", "--ds-hinge-b": "#14171e", "--ds-pad": "#383f4e", "--ds-pad-border": "#586278", "--ds-cpad": "#5b6270", "--ds-cpad-hi": "#7c8494", "--ds-cpad-border": "#3c424f", "--ds-btn": "#323846", "--ds-btn-text": "#c4cee2", "--ds-text": "#bac4d8" } },
    { id: "o3ds_ice_white", group: "Old 3DS 小三", name: "Old 3DS 小三 · 冰雪白", family: "oldsmall", hasIpsLottery: false, hingePx: 81, hingeMm: "15.5mm", modelTag: "OLD 3DS",
      vars: { "--ds-lid-top": "#1a1d24", "--ds-lid-bot": "#0f1117", "--ds-lid-text": "#8b94a6", "--ds-body-top": "#f7fafe", "--ds-body-bot": "#e4ecf5", "--ds-border": "#a4b6cc", "--ds-bezel-top": "#0c0e13", "--ds-bezel-top-accent": "#282e3a", "--ds-bezel-bot": "#e6edf6", "--ds-bezel-bot-accent": "#b8c7da", "--ds-hinge-a": "#e6eef7", "--ds-hinge-b": "#cad7e6", "--ds-pad": "#e4ecf4", "--ds-pad-border": "#a2b4ca", "--ds-cpad": "#d8dfe8", "--ds-cpad-hi": "#f6f9fd", "--ds-cpad-border": "#a5b2c2", "--ds-btn": "#eef4fa", "--ds-btn-text": "#4c5f78", "--ds-text": "#4c5f78" } },
    { id: "o3ds_cobalt_blue", group: "Old 3DS 小三", name: "Old 3DS 小三 · 钴蓝", family: "oldsmall", hasIpsLottery: false, hingePx: 81, hingeMm: "15.5mm", modelTag: "OLD 3DS",
      vars: { "--ds-lid-top": "#151a24", "--ds-lid-bot": "#0c0f17", "--ds-lid-text": "#8692a8", "--ds-body-top": "#2858bd", "--ds-body-bot": "#1a3d8c", "--ds-border": "#1d4294", "--ds-bezel-top": "#0a0e16", "--ds-bezel-top-accent": "#24304a", "--ds-bezel-bot": "#1e479e", "--ds-bezel-bot-accent": "#3e6bd0", "--ds-hinge-a": "#2350b0", "--ds-hinge-b": "#16357a", "--ds-pad": "#3868cc", "--ds-pad-border": "#6d98ed", "--ds-cpad": "#d8dde6", "--ds-cpad-hi": "#f4f7fb", "--ds-cpad-border": "#9aa4b5", "--ds-btn": "#2e5ec0", "--ds-btn-text": "#e4eeff", "--ds-text": "#e2ecff" } },

    // New 2DS LL (edge-to-edge black glass top lid + colored trim + hinge camera + bottom-left HOME + neutral Circle Pad + colored accent buttons)
    { id: "n2dsll_white_orange", group: "New 2DS LL", name: "New 2DS LL · 白橘", family: "2ds", hasIpsLottery: false, hingePx: 60, hingeMm: "16.0mm", modelTag: "NEW 2DS LL",
      vars: { "--ds-lid-top": "#1c2028", "--ds-lid-bot": "#101319", "--ds-body-top": "#fbfcfe", "--ds-body-bot": "#eef1f6", "--ds-border": "#f0842c", "--ds-bezel-top": "#0c0e13", "--ds-bezel-top-accent": "#232833", "--ds-bezel-bot": "#eceff5", "--ds-bezel-bot-accent": "#ccd3df", "--ds-hinge-a": "#f59d52", "--ds-hinge-mid": "#f8b474", "--ds-hinge-b": "#df721c", "--ds-pad": "#f49642", "--ds-pad-border": "#cf6716", "--ds-cpad": "#dce0e8", "--ds-cpad-hi": "#f8fafc", "--ds-cpad-border": "#aeb6c4", "--ds-cstick": "#f28e38", "--ds-cstick-hi": "#ffbe7d", "--ds-cstick-border": "#c96212", "--ds-btn": "#f49642", "--ds-btn-text": "#ffffff", "--ds-text": "#9e4808" } },
    { id: "n2dsll_black_turquoise", group: "New 2DS LL", name: "New 2DS LL · 黑松石蓝", family: "2ds", hasIpsLottery: false, hingePx: 60, hingeMm: "16.0mm", modelTag: "NEW 2DS LL",
      vars: { "--ds-lid-top": "#1a1e26", "--ds-lid-bot": "#0f1218", "--ds-body-top": "#282d38", "--ds-body-bot": "#1a1d25", "--ds-border": "#22cfc2", "--ds-inner-stroke": "rgba(255,255,255,0.16)", "--ds-bezel-top": "#0b0d12", "--ds-bezel-top-accent": "#222732", "--ds-bezel-bot": "#191d26", "--ds-bezel-bot-accent": "#323a4a", "--ds-hinge-a": "#24bfb4", "--ds-hinge-mid": "#4be0d6", "--ds-hinge-b": "#18948b", "--ds-pad": "#24ccc0", "--ds-pad-border": "#159289", "--ds-cpad": "#424856", "--ds-cpad-hi": "#5d6577", "--ds-cpad-border": "#2d323e", "--ds-cstick": "#24ccc0", "--ds-cstick-hi": "#7ef2ea", "--ds-cstick-border": "#159289", "--ds-btn": "#24ccc0", "--ds-btn-text": "#093633", "--ds-text": "#8ef0e8" } },
    { id: "n2dsll_white_lavender", group: "New 2DS LL", name: "New 2DS LL · 白薰衣草紫", family: "2ds", hasIpsLottery: false, hingePx: 60, hingeMm: "16.0mm", modelTag: "NEW 2DS LL",
      vars: { "--ds-lid-top": "#1c1a26", "--ds-lid-bot": "#100f18", "--ds-body-top": "#fcfaff", "--ds-body-bot": "#f0ecf8", "--ds-border": "#a48ce0", "--ds-bezel-top": "#0d0c14", "--ds-bezel-top-accent": "#262336", "--ds-bezel-bot": "#eeeaf6", "--ds-bezel-bot-accent": "#cec4e4", "--ds-hinge-a": "#c2b0ee", "--ds-hinge-mid": "#d7caf7", "--ds-hinge-b": "#9980d9", "--ds-pad": "#c4b2ee", "--ds-pad-border": "#8b70cc", "--ds-cpad": "#e1dfec", "--ds-cpad-hi": "#faf9fe", "--ds-cpad-border": "#b5b0c7", "--ds-cstick": "#bca6eb", "--ds-cstick-hi": "#e2d6fc", "--ds-cstick-border": "#886cc9", "--ds-btn": "#c4b2ee", "--ds-btn-text": "#ffffff", "--ds-text": "#584290" } },
  ];

  function fleetShellIds() {
    const ids = [];
    (state.consoles || []).forEach((c) => {
      if (c.platform === "3ds" && c.shell_color && !ids.includes(c.shell_color)) ids.push(c.shell_color);
    });
    return ids;
  }

  function ownedShellSet() {
    if (Array.isArray(state.favoriteShells)) {
      return new Set(state.favoriteShells.filter((id) => SHELL_3DS_PRESETS.some((p) => p.id === id)));
    }
    return new Set(fleetShellIds());
  }

  function syncShellStarButton() {
    const btn = $("btn-3ds-shell-star");
    if (!btn) return;
    const isFav = ownedShellSet().has(state.shellId);
    btn.textContent = isFav ? "★" : "☆";
    btn.classList.toggle("starred", isFav);
    btn.title = isFav
      ? "已收藏（标 ★ · 点击取消收藏；按壳子 SELECT 可在收藏间循环）"
      : "未收藏（点击收藏此壳色并标 ★；按壳子 SELECT 可在收藏间循环）";
  }

  function saveFavoriteShells(ids, statusMsg = "") {
    const valid = Array.from(new Set(ids)).filter((id) => SHELL_3DS_PRESETS.some((p) => p.id === id));
    state.favoriteShells = valid;
    savePrefsToDisk({ favorite_shells: valid });
    render3dsShellDropdown();
    syncShellStarButton();
    if (statusMsg) setStatus(statusMsg);
  }

  function toggleCurrentShellFavorite() {
    const preset = SHELL_3DS_PRESETS.find((p) => p.id === state.shellId) || SHELL_3DS_PRESETS[0];
    const set = ownedShellSet();
    if (set.has(preset.id)) {
      set.delete(preset.id);
      saveFavoriteShells(Array.from(set), `已取消收藏壳色：${preset.name}（剩余 ${set.size} 个 ★）`);
    } else {
      set.add(preset.id);
      saveFavoriteShells(Array.from(set), `已收藏壳色 ★：${preset.name}（共 ${set.size} 个，按壳子 SELECT 可循环切换）`);
    }
  }

  function openShellFavoritesSheet() {
    const favs = ownedShellSet();
    const groups = [];
    const byGroup = {};
    SHELL_3DS_PRESETS.forEach((p) => {
      if (!byGroup[p.group]) {
        byGroup[p.group] = [];
        groups.push(p.group);
      }
      byGroup[p.group].push(p);
    });
    const listHtml = groups.map((g) => {
      const items = byGroup[g].map((p) => {
        const innerBg = p.vars["--ds-body-top"] || "#eef1f7";
        const rimCol = p.vars["--ds-border"] || "#9aa4b6";
        const checked = favs.has(p.id) ? "checked" : "";
        return `<label class="shell-fav-item">
          <input type="checkbox" data-fav-shell="${p.id}" ${checked} />
          <span class="shell-fav-swatch" style="background:${innerBg}; border-color:${rimCol};"></span>
          <span style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${escapeHtml(p.name.replace(/^[^·]+·\s*/, ""))}</span>
        </label>`;
      }).join("");
      return `<div><div class="shell-fav-group-title">${escapeHtml(g)}</div><div class="shell-fav-grid">${items}</div></div>`;
    }).join("");

    openSheet({
      icon: ICON_APP,
      title: "收藏实机壳色（★）",
      desc: "勾选后下拉框标 ★，按模型 SELECT 键即可快速轮切。",
      html: `
        <div class="shell-fav-list" id="sh-fav-shell-list">${listHtml}</div>
        <div class="shell-fav-tools">
          <span id="sh-fav-count">已选 ${favs.size} 款</span>
          <div style="display:flex; gap:6px;">
            <button type="button" class="aqua-btn aqua-btn-small" id="btn-sh-fav-sync-fleet">同步手头掌机</button>
            <button type="button" class="aqua-btn aqua-btn-small" id="btn-sh-fav-clear">清空</button>
          </div>
        </div>`,
      buttons: [
        { label: "取消", onClick: closeSheet },
        {
          label: "保存收藏",
          primary: true,
          onClick: () => {
            const chosen = Array.from(document.querySelectorAll("#sh-fav-shell-list input[data-fav-shell]:checked"))
              .map((el) => el.dataset.favShell);
            closeSheet();
            saveFavoriteShells(chosen, `已更新 ★ 实机收藏（共 ${chosen.length} 款）`);
          },
        },
      ],
    });
    const updateCount = () => {
      const n = document.querySelectorAll("#sh-fav-shell-list input[data-fav-shell]:checked").length;
      if ($("sh-fav-count")) $("sh-fav-count").textContent = `已选 ${n} 款`;
    };
    document.querySelectorAll("#sh-fav-shell-list input[data-fav-shell]").forEach((cb) => {
      cb.onchange = updateCount;
    });
    if ($("btn-sh-fav-sync-fleet")) {
      $("btn-sh-fav-sync-fleet").onclick = () => {
        const fleetSet = new Set(fleetShellIds());
        document.querySelectorAll("#sh-fav-shell-list input[data-fav-shell]").forEach((cb) => {
          cb.checked = fleetSet.has(cb.dataset.favShell);
        });
        updateCount();
      };
    }
    if ($("btn-sh-fav-clear")) {
      $("btn-sh-fav-clear").onclick = () => {
        document.querySelectorAll("#sh-fav-shell-list input[data-fav-shell]").forEach((cb) => {
          cb.checked = false;
        });
        updateCount();
      };
    }
  }

  function render3dsShellDropdown() {
    const sel = $("sel-3ds-shell");
    if (!sel) return;
    const owned = ownedShellSet();
    const groups = [];
    const byGroup = {};
    SHELL_3DS_PRESETS.forEach((p) => {
      if (!byGroup[p.group]) {
        byGroup[p.group] = [];
        groups.push(p.group);
      }
      byGroup[p.group].push(p);
    });
    sel.innerHTML = groups
      .map((g) => {
        const opts = byGroup[g]
          .map((p) => {
            const star = owned.has(p.id) ? "★ " : "";
            return `<option value="${p.id}" ${p.id === state.shellId ? "selected" : ""}>${star}${escapeHtml(p.name)}</option>`;
          })
          .join("");
        return `<optgroup label="${escapeHtml(g)}">${opts}</optgroup>`;
      })
      .join("");
    syncShellStarButton();
  }

  // 18 unique Mac OS X Aqua UI hue themes — every single 3DS shell gets its own distinct colorway!
  const UI_HUE_THEMES = {
    n3dsll_pearl_white: {
      "--ui-desk-1": "#588ec8", "--ui-desk-2": "#3d72ad", "--ui-desk-3": "#2a578f", "--ui-desk-glow": "rgba(214,238,255,0.62)",
      "--ui-gel-hi": "#dcf0ff", "--ui-gel-mid": "#6db4ff", "--ui-gel-deep": "#2c82eb", "--ui-gel-glow": "#9ce0ff",
      "--ui-gel-border": "#2260b0", "--ui-gel-text": "#062042", "--ui-bar-border": "#1e559c",
      "--ui-row-stripe": "#f4f8fe", "--ui-row-hover": "#e3f0fd",
    },
    n3dsll_metallic_black: {
      "--ui-desk-1": "#485161", "--ui-desk-2": "#323946", "--ui-desk-3": "#1f242e", "--ui-desk-glow": "rgba(182,196,216,0.42)",
      "--ui-gel-hi": "#dde3ec", "--ui-gel-mid": "#7f8da3", "--ui-gel-deep": "#536075", "--ui-gel-glow": "#a9b6c9",
      "--ui-gel-border": "#3c4759", "--ui-gel-text": "#11161f", "--ui-bar-border": "#313b4a",
      "--ui-row-stripe": "#f3f5f8", "--ui-row-hover": "#e2e7ee",
    },
    n3dsll_metallic_blue: {
      "--ui-desk-1": "#23539e", "--ui-desk-2": "#173c7a", "--ui-desk-3": "#0f2857", "--ui-desk-glow": "rgba(122,182,255,0.52)",
      "--ui-gel-hi": "#c2dfff", "--ui-gel-mid": "#468ef2", "--ui-gel-deep": "#1b60cc", "--ui-gel-glow": "#75baff",
      "--ui-gel-border": "#14479e", "--ui-gel-text": "#041838", "--ui-bar-border": "#103b85",
      "--ui-row-stripe": "#f1f6fd", "--ui-row-hover": "#dceafb",
    },
    n3dsll_metallic_red: {
      "--ui-desk-1": "#b33c4b", "--ui-desk-2": "#8f2736", "--ui-desk-3": "#6b1925", "--ui-desk-glow": "rgba(255,176,186,0.48)",
      "--ui-gel-hi": "#ffd9de", "--ui-gel-mid": "#ec6878", "--ui-gel-deep": "#c43345", "--ui-gel-glow": "#ffa0ab",
      "--ui-gel-border": "#911f2e", "--ui-gel-text": "#38070e", "--ui-bar-border": "#7a1825",
      "--ui-row-stripe": "#fdf3f4", "--ui-row-hover": "#fae1e4",
    },
    n3dsll_lime_black: {
      "--ui-desk-1": "#60a332", "--ui-desk-2": "#458220", "--ui-desk-3": "#2f5e14", "--ui-desk-glow": "rgba(202,250,142,0.52)",
      "--ui-gel-hi": "#e6fcd0", "--ui-gel-mid": "#8cd94a", "--ui-gel-deep": "#59ab20", "--ui-gel-glow": "#b8f084",
      "--ui-gel-border": "#3c7d12", "--ui-gel-text": "#132e05", "--ui-bar-border": "#31690d",
      "--ui-row-stripe": "#f5fbf0", "--ui-row-hover": "#e5f6d8",
    },
    n3ds_white: {
      "--ui-desk-1": "#5e7ec2", "--ui-desk-2": "#4966a8", "--ui-desk-3": "#354d8a", "--ui-desk-glow": "rgba(255,226,186,0.45)",
      "--ui-gel-hi": "#e6eeff", "--ui-gel-mid": "#7ea2f0", "--ui-gel-deep": "#4770d4", "--ui-gel-glow": "#a9c5ff",
      "--ui-gel-border": "#3456ab", "--ui-gel-text": "#0d1c45", "--ui-bar-border": "#2a4791",
      "--ui-row-stripe": "#f5f7fd", "--ui-row-hover": "#e6ecfa",
    },
    o3dsll_white: {
      "--ui-desk-1": "#6c89a6", "--ui-desk-2": "#526e8c", "--ui-desk-3": "#3c5470", "--ui-desk-glow": "rgba(226,238,250,0.55)",
      "--ui-gel-hi": "#e8f1fa", "--ui-gel-mid": "#8bb0d6", "--ui-gel-deep": "#5581b0", "--ui-gel-glow": "#b6d2ee",
      "--ui-gel-border": "#3e648d", "--ui-gel-text": "#0f2338", "--ui-bar-border": "#335478",
      "--ui-row-stripe": "#f5f8fb", "--ui-row-hover": "#e5eef6",
    },
    o3dsll_silver_black: {
      "--ui-desk-1": "#747e8e", "--ui-desk-2": "#596270", "--ui-desk-3": "#414854", "--ui-desk-glow": "rgba(228,234,242,0.52)",
      "--ui-gel-hi": "#edf0f5", "--ui-gel-mid": "#a1acbd", "--ui-gel-deep": "#737f94", "--ui-gel-glow": "#c5cdd9",
      "--ui-gel-border": "#566073", "--ui-gel-text": "#181d26", "--ui-bar-border": "#485061",
      "--ui-row-stripe": "#f6f7f9", "--ui-row-hover": "#e8ebf0",
    },
    o3dsll_pink_white: {
      "--ui-desk-1": "#de86ad", "--ui-desk-2": "#c46691", "--ui-desk-3": "#a64c76", "--ui-desk-glow": "rgba(255,222,238,0.62)",
      "--ui-gel-hi": "#ffe8f3", "--ui-gel-mid": "#fa9cc8", "--ui-gel-deep": "#de6aa1", "--ui-gel-glow": "#ffc4e0",
      "--ui-gel-border": "#b5497c", "--ui-gel-text": "#47102a", "--ui-bar-border": "#9c3b69",
      "--ui-row-stripe": "#fef6fa", "--ui-row-hover": "#fce8f2",
    },
    o3dsll_mint_white: {
      "--ui-desk-1": "#48b096", "--ui-desk-2": "#31947c", "--ui-desk-3": "#207561", "--ui-desk-glow": "rgba(196,252,236,0.58)",
      "--ui-gel-hi": "#dbfff5", "--ui-gel-mid": "#62dbbe", "--ui-gel-deep": "#28ad8e", "--ui-gel-glow": "#9ef2de",
      "--ui-gel-border": "#1b856d", "--ui-gel-text": "#073329", "--ui-bar-border": "#166e5a",
      "--ui-row-stripe": "#f2fcf9", "--ui-row-hover": "#dff7f0",
    },
    o3ds_misty_pink: {
      "--ui-desk-1": "#c9628b", "--ui-desk-2": "#a8446c", "--ui-desk-3": "#822d50", "--ui-desk-glow": "rgba(255,196,222,0.58)",
      "--ui-gel-hi": "#ffdced", "--ui-gel-mid": "#f282b4", "--ui-gel-deep": "#cc4b85", "--ui-gel-glow": "#ffadd2",
      "--ui-gel-border": "#9c3162", "--ui-gel-text": "#3d0920", "--ui-bar-border": "#852652",
      "--ui-row-stripe": "#fdf3f7", "--ui-row-hover": "#fae0eb",
    },
    o3ds_aqua_blue: {
      "--ui-desk-1": "#2c9cb8", "--ui-desk-2": "#1c7d96", "--ui-desk-3": "#125e73", "--ui-desk-glow": "rgba(154,238,255,0.58)",
      "--ui-gel-hi": "#d4f7ff", "--ui-gel-mid": "#4fcbe8", "--ui-gel-deep": "#1b98b8", "--ui-gel-glow": "#91e5f8",
      "--ui-gel-border": "#13738c", "--ui-gel-text": "#042833", "--ui-bar-border": "#0f5e73",
      "--ui-row-stripe": "#f1fafc", "--ui-row-hover": "#dcf2f7",
    },
    o3ds_cosmo_black: {
      "--ui-desk-1": "#31384a", "--ui-desk-2": "#202636", "--ui-desk-3": "#121621", "--ui-desk-glow": "rgba(134,158,204,0.38)",
      "--ui-gel-hi": "#d4dce8", "--ui-gel-mid": "#6c7b96", "--ui-gel-deep": "#435069", "--ui-gel-glow": "#9aa8c2",
      "--ui-gel-border": "#2f3a4f", "--ui-gel-text": "#0d121c", "--ui-bar-border": "#242d3e",
      "--ui-row-stripe": "#f2f4f7", "--ui-row-hover": "#e0e4ec",
    },
    o3ds_ice_white: {
      "--ui-desk-1": "#7ea8cc", "--ui-desk-2": "#5f8cb5", "--ui-desk-3": "#457199", "--ui-desk-glow": "rgba(222,244,255,0.65)",
      "--ui-gel-hi": "#e8f6ff", "--ui-gel-mid": "#8cc8f2", "--ui-gel-deep": "#4e9ad4", "--ui-gel-glow": "#b8e1ff",
      "--ui-gel-border": "#3878ab", "--ui-gel-text": "#09253d", "--ui-bar-border": "#2d6491",
      "--ui-row-stripe": "#f4f9fd", "--ui-row-hover": "#e3f1fa",
    },
    o3ds_cobalt_blue: {
      "--ui-desk-1": "#304cb5", "--ui-desk-2": "#213894", "--ui-desk-3": "#152770", "--ui-desk-glow": "rgba(142,170,255,0.52)",
      "--ui-gel-hi": "#d4e0ff", "--ui-gel-mid": "#5e80f2", "--ui-gel-deep": "#2f53cc", "--ui-gel-glow": "#94b0ff",
      "--ui-gel-border": "#213da1", "--ui-gel-text": "#071442", "--ui-bar-border": "#193085",
      "--ui-row-stripe": "#f3f5fd", "--ui-row-hover": "#e1e7fb",
    },
    n2dsll_white_orange: {
      "--ui-desk-1": "#d67d38", "--ui-desk-2": "#b86120", "--ui-desk-3": "#944912", "--ui-desk-glow": "rgba(255,218,172,0.55)",
      "--ui-gel-hi": "#ffecd6", "--ui-gel-mid": "#fa9f50", "--ui-gel-deep": "#de761d", "--ui-gel-glow": "#ffc58a",
      "--ui-gel-border": "#ab550d", "--ui-gel-text": "#3d1c03", "--ui-bar-border": "#914609",
      "--ui-row-stripe": "#fef8f2", "--ui-row-hover": "#fbece0",
    },
    n2dsll_black_turquoise: {
      "--ui-desk-1": "#1f7a80", "--ui-desk-2": "#155d63", "--ui-desk-3": "#0d444a", "--ui-desk-glow": "rgba(112,242,234,0.48)",
      "--ui-gel-hi": "#cdfcf8", "--ui-gel-mid": "#3ad4cb", "--ui-gel-deep": "#149c94", "--ui-gel-glow": "#7ceee7",
      "--ui-gel-border": "#0e756f", "--ui-gel-text": "#042b29", "--ui-bar-border": "#0b615c",
      "--ui-row-stripe": "#f1fbfb", "--ui-row-hover": "#dcf5f4",
    },
    n2dsll_white_lavender: {
      "--ui-desk-1": "#846ec4", "--ui-desk-2": "#6852ab", "--ui-desk-3": "#4f3b8f", "--ui-desk-glow": "rgba(220,206,255,0.56)",
      "--ui-gel-hi": "#efe8ff", "--ui-gel-mid": "#ad96f2", "--ui-gel-deep": "#7c62d6", "--ui-gel-glow": "#cfc0fc",
      "--ui-gel-border": "#5c44b0", "--ui-gel-text": "#1f1247", "--ui-bar-border": "#4c3696",
      "--ui-row-stripe": "#f7f5fe", "--ui-row-hover": "#ebe5fc",
    },
  };

  function savePrefsToDisk(patch) {
    api("/api/prefs", { method: "PUT", body: JSON.stringify(patch) }).catch(() => {});
  }

  function apply3dsShellTheme(shellId, persist = false) {
    const preset = SHELL_3DS_PRESETS.find((x) => x.id === shellId) || SHELL_3DS_PRESETS[0];
    state.shellId = preset.id;
    try { localStorage.setItem("hts_3ds_shell", preset.id); } catch (_) {}
    if (persist) savePrefsToDisk({ shell_id: preset.id });

    // Sync whole Aqua UI hue uniquely to each of the 18 3DS shell colorways!
    const hueTokens = UI_HUE_THEMES[preset.id] || UI_HUE_THEMES.n3dsll_pearl_white;
    Object.entries(hueTokens).forEach(([k, v]) => document.documentElement.style.setProperty(k, v));
    // WKWebView caches ::-webkit-scrollbar-thumb custom properties; inject concrete rule to force instant repaint!
    let sbStyle = document.getElementById("hts-scrollbar-hue");
    if (!sbStyle) {
      sbStyle = document.createElement("style");
      sbStyle.id = "hts-scrollbar-hue";
      document.head.appendChild(sbStyle);
    }
    const gHi = hueTokens["--ui-gel-hi"] || "#cce8ff";
    const gMid = hueTokens["--ui-gel-mid"] || "#5da8ff";
    const gDeep = hueTokens["--ui-gel-deep"] || "#2379e6";
    const gGlow = hueTokens["--ui-gel-glow"] || "#86d3ff";
    sbStyle.textContent = `
      ::-webkit-scrollbar-thumb { background-image: linear-gradient(90deg, ${gHi} 0%, ${gMid} 42%, ${gDeep} 58%, ${gGlow} 100%) !important; }
      ::-webkit-scrollbar-thumb:horizontal { background-image: linear-gradient(180deg, ${gHi} 0%, ${gMid} 42%, ${gDeep} 58%, ${gGlow} 100%) !important; }
    `;

    const targets = [$("n3ds-mockup-live"), $("frame-sc-3ds")].filter(Boolean);
    targets.forEach((el) => {
      el.classList.remove("is-new3ds", "is-new3ds-ll", "is-new3ds-small", "is-old-ll", "is-old-small", "is-2ds");
      if (preset.family === "new3dsll") el.classList.add("is-new3ds", "is-new3ds-ll");
      if (preset.family === "new3ds") el.classList.add("is-new3ds", "is-new3ds-small");
      if (preset.family === "oldll") el.classList.add("is-old-ll");
      if (preset.family === "oldsmall") el.classList.add("is-old-small");
      if (preset.family === "2ds") el.classList.add("is-2ds");
      SHELL_3DS_VAR_KEYS.forEach((k) => el.style.removeProperty(k));
      Object.entries(preset.vars).forEach(([k, v]) => el.style.setProperty(k, v));
    });

    // Old 3DS / Old 3DS LL / New 2DS LL shipped with TN panels only; auto-fallback from IPS on shell switch
    const pfSel = $("sel-3ds-panel-filter");
    if (persist && pfSel && !preset.hasIpsLottery && pfSel.value === "ips") {
      pfSel.value = "tn";
      apply3dsFilterClasses();
      savePrefsToDisk({ panel_filter_3ds: "tn" });
    }

    // Update physical hinge height to match this exact console's real millimeter screen-to-hinge ratio!
    const hPx = preset.hingePx || 66;
    if (persist) {
      if ($("sld-3ds-hinge")) $("sld-3ds-hinge").value = String(hPx);
      if ($("lbl-3ds-hinge")) $("lbl-3ds-hinge").textContent = `${hPx}px (${preset.hingeMm || ""})`;
    }
    applyPhysicalHingeHeight(Number($("sld-3ds-hinge")?.value || hPx), preset);
    syncShellStarButton();
  }

  function applyPhysicalHingeHeight(hingePx, presetObj) {
    const preset = presetObj || SHELL_3DS_PRESETS.find((x) => x.id === state.shellId) || SHELL_3DS_PRESETS[0];
    const h = Math.max(36, Math.min(104, Number(hingePx || preset.hingePx || 66)));
    // Rendered screen height = 172.8px for 240 3DS px (0.72 CSS px / 3DS px); fixed bezel+border overhead = 26px
    const barH = Math.max(12, Math.round(h * 0.72 - 26));
    if ($("n3ds-hinge-bar")) $("n3ds-hinge-bar").style.height = `${barH}px`;
    if ($("sc-3ds-hinge-bar")) $("sc-3ds-hinge-bar").style.height = `${Math.max(10, Math.round(barH * 0.85))}px`;
    if ($("lbl-3ds-hinge")) $("lbl-3ds-hinge").textContent = `${h}px (${preset.hingeMm || ""})`;
  }

  // --- Per-Project Undo / Redo History Engine (Cmd+Z / Cmd+Shift+Z / Ctrl+Y / Cmd+S) ---
  function snapshotProject(p) {
    if (!p) return null;
    return JSON.stringify({
      title: p.title || "",
      short_title: p.short_title || "",
      provider: p.provider || "",
      folder: p.folder || "",
      source: {
        youtube_url: p.source?.youtube_url || "",
        source_url: p.source?.source_url || "",
        cookies_browser: p.source?.cookies_browser || "",
        video_path: p.source?.video_path || "",
        audio_path: p.source?.audio_path || "",
      },
      theme_3ds: p.theme_3ds || {},
      theme_psv: p.theme_psv || {},
    });
  }

  function getProjectHistory(pid) {
    if (!pid) return null;
    if (!state.history[pid]) {
      state.history[pid] = { past: [], future: [], current: null };
    }
    return state.history[pid];
  }

  function updateUndoRedoButtons() {
    const h = getProjectHistory(state.currentId);
    const uBtn = $("tb-undo");
    const rBtn = $("tb-redo");
    const canUndo = !!(h && h.past.length > 0);
    const canRedo = !!(h && h.future.length > 0);
    if (uBtn) {
      uBtn.disabled = !canUndo;
      uBtn.title = canUndo ? `撤销上一步修改 (⌘Z · 可撤销 ${h.past.length} 步)` : "撤销上一步修改 (⌘Z / Ctrl+Z)";
    }
    if (rBtn) {
      rBtn.disabled = !canRedo;
      rBtn.title = canRedo ? `重做 (⇧⌘Z · 可重做 ${h.future.length} 步)` : "重做 (⇧⌘Z / Ctrl+Y)";
    }
  }

  function seedProjectHistory(p) {
    if (!p) return;
    const h = getProjectHistory(p.id);
    if (!h.current) h.current = snapshotProject(p);
    updateUndoRedoButtons();
  }

  function recordProjectHistory(p) {
    if (state.isRestoringHistory || !p) return;
    const h = getProjectHistory(p.id);
    const snap = snapshotProject(p);
    if (!h.current) {
      h.current = snap;
    } else if (snap !== h.current) {
      h.past.push(h.current);
      if (h.past.length > 50) h.past.shift();
      h.future = [];
      h.current = snap;
    }
    updateUndoRedoButtons();
  }

  async function applyHistorySnapshot(snapStr, statusPrefix) {
    if (!state.current || !snapStr) return;
    const snap = JSON.parse(snapStr);
    const p = state.current;
    p.title = snap.title;
    p.short_title = snap.short_title;
    p.provider = snap.provider;
    p.folder = snap.folder;
    if (snap.source) Object.assign(p.source, snap.source);
    p.theme_3ds = JSON.parse(JSON.stringify(snap.theme_3ds || {}));
    p.theme_psv = JSON.parse(JSON.stringify(snap.theme_psv || {}));

    state.isRestoringHistory = true;
    try {
      const data = await api(`/api/projects/${encodeURIComponent(p.id)}`, {
        method: "PUT",
        body: JSON.stringify(p),
      });
      state.current = data.project;
      const idx = state.projects.findIndex((x) => x.id === state.current.id);
      if (idx >= 0) state.projects[idx] = state.current;
      state.live3dsTop = true;
      state.live3dsBot = true;
      renderDrawer();
      renderCurrentProject();
      const h = getProjectHistory(state.current.id);
      setStatus(`${statusPrefix}（可撤销 ${h.past.length} 步 / 可重做 ${h.future.length} 步）`);
    } catch (err) {
      setStatus(`撤销/重做同步失败：${err.message}`);
    } finally {
      state.isRestoringHistory = false;
      updateUndoRedoButtons();
    }
  }

  async function undoProject() {
    if (!state.current || state.isRestoringHistory) return;
    const h = getProjectHistory(state.current.id);
    if (!h || !h.past.length) {
      setStatus("已到最早一步，无可撤销");
      return;
    }
    const prev = h.past.pop();
    if (h.current) h.future.push(h.current);
    h.current = prev;
    await applyHistorySnapshot(prev, "已撤销");
  }

  async function redoProject() {
    if (!state.current || state.isRestoringHistory) return;
    const h = getProjectHistory(state.current.id);
    if (!h || !h.future.length) {
      setStatus("已到最新一步，无可重做");
      return;
    }
    const next = h.future.pop();
    if (h.current) h.past.push(h.current);
    h.current = next;
    await applyHistorySnapshot(next, "已重做");
  }

  window.__htsShortcut = function htsShortcut(action) {
    const ae = document.activeElement;
    const isTextEditable = ae && (
      ae.tagName === "TEXTAREA" ||
      (ae.tagName === "INPUT" && ["text", "url", "search", "email", "password"].includes((ae.type || "text").toLowerCase()))
    );
    if (action === "undo") {
      if (isTextEditable) {
        const before = ae.value;
        try { document.execCommand("undo"); } catch (_) {}
        if (ae.value !== before) return;
      }
      undoProject();
    } else if (action === "redo") {
      if (isTextEditable) {
        const before = ae.value;
        try { document.execCommand("redo"); } catch (_) {}
        if (ae.value !== before) return;
      }
      redoProject();
    } else if (action === "save") {
      if (ae && ["INPUT", "SELECT", "TEXTAREA"].includes(ae.tagName)) ae.blur();
      persistCurrent().then(() => setStatus("项目配置已保存 (⌘S)"));
    }
  };

  // Frame-accurate, non-queuing hardware video seek (clamped to true video duration!)
  function seekVideoExact(vid, tSec) {
    if (!vid || vid.readyState < 1) return;
    const realDur = Number(state.current?.source?.duration_sec || 0);
    const vidDur = Number.isFinite(vid.duration) ? vid.duration : 99999;
    const maxT = Math.max(0, (realDur > 1 ? Math.min(realDur, vidDur) : vidDur) - 0.05);
    const t = Math.max(0, Math.min(maxT, Number(tSec || 0)));
    if (!vid._exactSeekWired) {
      vid._exactSeekWired = true;
      vid.addEventListener("seeked", () => {
        if (vid._pendingSeek !== null && vid._pendingSeek !== undefined) {
          const next = vid._pendingSeek;
          vid._pendingSeek = null;
          if (Math.abs(vid.currentTime - next) > 0.03) {
            try { vid.currentTime = next; } catch (_) {}
          }
        }
      });
    }
    if (vid.seeking) {
      vid._pendingSeek = t;
    } else {
      vid._pendingSeek = null;
      try { vid.currentTime = t; } catch (_) {}
    }
  }

  // After-Effects-style Scrubby Number Drag: drag horizontally on any numeric readout/input for precision control!
  // Click (<3px) still lets <input type="number"> focus & type normally. Shift = 5x speed, Alt = 0.2x micro precision.
  function attachScrubbyControl(el, sliderEl, opts = {}) {
    if (!el || !sliderEl || el._scrubbyBound) return;
    el._scrubbyBound = true;
    const isInput = el.tagName === "INPUT";
    if (!isInput) el.classList.add("scrubby-val");
    if (!el.title) el.title = "左右拖动精确微调（Shift 加速 / Alt 超微调" + (isInput ? " / 单击手输" : "") + "）";

    const pxPerStep = opts.pxPerStep || 4;
    let pointerId = null;
    let startX = 0;
    let startVal = 0;
    let dragged = false;

    el.addEventListener("pointerdown", (e) => {
      if (e.button !== 0 || sliderEl.disabled) return;
      if (isInput && document.activeElement === el) return; // already typing in input
      pointerId = e.pointerId;
      startX = e.clientX;
      startVal = Number(sliderEl.value || 0);
      dragged = false;
      el.setPointerCapture(pointerId);
    });

    el.addEventListener("pointermove", (e) => {
      if (pointerId === null || e.pointerId !== pointerId) return;
      const dx = e.clientX - startX;
      if (!dragged && Math.abs(dx) < 3) return;
      if (!dragged) {
        dragged = true;
        el.classList.add("scrubbing");
        if (isInput) el.blur();
      }
      e.preventDefault();
      const step = Number(sliderEl.step || 1);
      const min = sliderEl.min !== "" ? Number(sliderEl.min) : -Infinity;
      const max = sliderEl.max !== "" ? Number(sliderEl.max) : Infinity;
      const mult = e.shiftKey ? 5 : (e.altKey ? 0.2 : 1);
      const raw = startVal + (dx / pxPerStep) * step * mult;
      const snapped = Math.round(raw / step) * step;
      const clamped = Math.max(min, Math.min(max, snapped));
      const decimals = step < 1 ? Math.max(1, (String(step).split(".")[1] || "").length) : 0;
      const formatted = clamped.toFixed(decimals);
      if (sliderEl.value !== formatted) {
        sliderEl.value = formatted;
        sliderEl.dispatchEvent(new Event("input", { bubbles: true }));
      }
    });

    const endScrub = (e) => {
      if (pointerId === null || e.pointerId !== pointerId) return;
      const wasDragged = dragged;
      pointerId = null;
      dragged = false;
      el.classList.remove("scrubbing");
      try { el.releasePointerCapture(e.pointerId); } catch (_) {}
      if (wasDragged) {
        sliderEl.dispatchEvent(new Event("change", { bubbles: true }));
      } else if (isInput) {
        el.focus();
        el.select();
      }
    };
    el.addEventListener("pointerup", endScrub);
    el.addEventListener("pointercancel", endScrub);
  }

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
    const el = $("status-left");
    if (!el) return;
    el.textContent = msg;
    el.classList.remove("status-flash");
    void el.offsetWidth;
    el.classList.add("status-flash");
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
  const ICON_APP = `<img src="/favicon.png" width="58" height="58" style="border-radius:12px;" alt="App Icon" />`;

  const ICON_CAUTION = `<svg width="58" height="58" viewBox="0 0 64 64">
    <defs><linearGradient id="cg" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#fff6a8"/><stop offset="55%" stop-color="#f5c418"/><stop offset="100%" stop-color="#cc8d00"/></linearGradient></defs>
    <path d="M32 6 L60 54 Q62 58 57 58 L7 58 Q2 58 4 54 Z" fill="url(#cg)" stroke="#8c5f00" stroke-width="2.5"/>
    <rect x="29" y="22" width="6" height="19" rx="3" fill="#2b1e00"/>
    <circle cx="32" cy="48" r="3.5" fill="#2b1e00"/>
  </svg>`;

  let activeSheetPrimaryAction = null;

  function openSheet({ icon = ICON_APP, title, desc = "", html = "", buttons = [] }) {
    $("sheet-icon").innerHTML = icon;
    $("sheet-title").textContent = title;
    $("sheet-desc").textContent = desc;
    $("sheet-custom").innerHTML = html;
    const footer = $("sheet-footer");
    footer.innerHTML = "";
    activeSheetPrimaryAction = null;
    buttons.forEach((b) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `aqua-btn ${b.primary ? "aqua-btn-primary" : ""}`;
      btn.textContent = b.label;
      btn.onclick = () => b.onClick && b.onClick();
      if (b.primary && b.onClick) activeSheetPrimaryAction = () => b.onClick();
      footer.appendChild(btn);
    });
    $("sheet-backdrop").classList.add("open");
    // Auto-focus first visible text input inside sheet for smooth keyboard workflow
    requestAnimationFrame(() => {
      const firstInput = $("sheet-custom")?.querySelector('input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]), textarea');
      if (firstInput) {
        firstInput.focus();
        if (typeof firstInput.select === "function" && firstInput.value) firstInput.select();
      }
    });
  }

  function closeSheet() {
    activeSheetPrimaryAction = null;
    $("sheet-backdrop").classList.remove("open");
  }

  // --- Drawer & Project Loading (with Collapsible Folders) ---
  function allFolderNames() {
    const set = new Set();
    state.projects.forEach((p) => {
      const f = (p.folder || "").trim();
      if (f) set.add(f);
    });
    return Array.from(set).sort((a, b) => a.localeCompare(b, "zh-CN"));
  }

  function refreshFolderSelectors() {
    const folders = allFolderNames();
    const sel = $("drawer-folder-filter");
    if (sel) {
      const cur = state.folderFilter || "__all__";
      const opts = [
        `<option value="__all__">全部文件夹 (${state.projects.length})</option>`,
        ...folders.map((f) => {
          const cnt = state.projects.filter((p) => (p.folder || "").trim() === f).length;
          return `<option value="${escapeHtml(f)}">${escapeHtml(f)} (${cnt})</option>`;
        }),
      ];
      const uncatCnt = state.projects.filter((p) => !(p.folder || "").trim()).length;
      if (uncatCnt > 0) opts.push(`<option value="__uncat__">未分类 (${uncatCnt})</option>`);
      sel.innerHTML = opts.join("");
      sel.value = Array.from(sel.options).some((o) => o.value === cur) ? cur : "__all__";
      state.folderFilter = sel.value;
    }
    const dl = $("folder-datalist");
    if (dl) {
      dl.innerHTML = folders.map((f) => `<option value="${escapeHtml(f)}"></option>`).join("");
    }
  }

  function renderDrawer() {
    refreshFolderSelectors();
    const q = ($("drawer-search").value || "").trim().toLowerCase();
    const fFilter = state.folderFilter || "__all__";
    const list = $("drawer-list");
    const filtered = state.projects.filter((p) => {
      const pf = (p.folder || "").trim();
      if (fFilter === "__uncat__" && pf) return false;
      if (fFilter !== "__all__" && fFilter !== "__uncat__" && pf !== fFilter) return false;
      if (!q) return true;
      return p.id.toLowerCase().includes(q)
        || (p.title || "").toLowerCase().includes(q)
        || pf.toLowerCase().includes(q);
    });
    $("drawer-count").textContent = String(filtered.length);
    list.innerHTML = "";
    if (!filtered.length) {
      list.innerHTML = `<div style="padding:16px; text-align:center; color:#666; font-size:12px;">暂无匹配项目，点「+ 新建」或切回全部文件夹</div>`;
      return;
    }

    // Group filtered projects by folder (unassigned at end as "未分类")
    const groups = new Map();
    filtered.forEach((p) => {
      const key = (p.folder || "").trim() || "未分类";
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(p);
    });
    const orderedKeys = Array.from(groups.keys()).sort((a, b) => {
      if (a === "未分类") return 1;
      if (b === "未分类") return -1;
      return a.localeCompare(b, "zh-CN");
    });

    const folderIconSvg = `<svg width="13" height="13" viewBox="0 0 24 24" fill="var(--ui-gel-mid)" stroke="var(--ui-gel-border)" stroke-width="1.8" style="flex-shrink:0;"><path d="M3 6.5A1.5 1.5 0 0 1 4.5 5h4.8l1.8 2h8.4A1.5 1.5 0 0 1 21 8.5v9A1.5 1.5 0 0 1 19.5 19h-15A1.5 1.5 0 0 1 3 17.5v-11Z"/></svg>`;

    orderedKeys.forEach((fname) => {
      const items = groups.get(fname);
      const isUncat = fname === "未分类";
      const isCollapsed = !q && fFilter === "__all__" && !!state.collapsedFolders[fname];
      const head = document.createElement("div");
      head.className = "drawer-folder-head";
      head.title = isUncat ? "拖主题到此处可移出文件夹" : "点击折叠/展开 · 拖主题到此处即可移入此文件夹";
      head.innerHTML = `
        <div class="drawer-folder-left">
          <span style="font-size:10px; width:10px;">${isCollapsed ? "▸" : "▾"}</span>
          ${folderIconSvg}
          <span class="drawer-folder-name">${escapeHtml(fname)}</span>
        </div>
        <div class="drawer-folder-right">
          <div class="drawer-folder-acts">
            <button type="button" class="folder-act-btn" data-f-push title="将该文件夹内所有主题推送至选中掌机">推组</button>
            ${!isUncat ? `<button type="button" class="folder-act-btn" data-f-ren title="重命名此文件夹">改名</button><button type="button" class="folder-act-btn" data-f-del title="解散文件夹（主题移回未分类）">解散</button>` : ""}
          </div>
          <span class="drawer-folder-cnt">${items.length}</span>
        </div>`;
      const body = document.createElement("div");
      body.className = "drawer-folder-items" + (isCollapsed ? " collapsed" : "");

      // Drag-and-drop dropzone on folder header & body!
      const handleDragOver = (e) => {
        e.preventDefault();
        e.dataTransfer.dropEffect = "move";
        head.classList.add("drag-over");
      };
      const handleDragLeave = () => head.classList.remove("drag-over");
      const handleDrop = async (e) => {
        e.preventDefault();
        head.classList.remove("drag-over");
        const draggedPid = e.dataTransfer.getData("text/plain");
        if (!draggedPid) return;
        const targetFolder = isUncat ? "" : fname;
        await moveProjectToFolder(draggedPid, targetFolder);
      };
      head.addEventListener("dragover", handleDragOver);
      head.addEventListener("dragleave", handleDragLeave);
      head.addEventListener("drop", handleDrop);
      body.addEventListener("dragover", handleDragOver);
      body.addEventListener("dragleave", handleDragLeave);
      body.addEventListener("drop", handleDrop);

      head.onclick = (e) => {
        if (e.target.closest(".folder-act-btn")) return;
        const next = !state.collapsedFolders[fname];
        state.collapsedFolders[fname] = next;
        savePrefsToDisk({ collapsed_folders: state.collapsedFolders });
        renderDrawer();
      };
      const btnPush = head.querySelector("[data-f-push]");
      if (btnPush) {
        btnPush.onclick = (e) => {
          e.stopPropagation();
          promptDeployBatch(items.map((x) => x.id), `文件夹「${fname}」(${items.length} 套)`);
        };
      }
      const btnRen = head.querySelector("[data-f-ren]");
      if (btnRen) {
        btnRen.onclick = (e) => {
          e.stopPropagation();
          openRenameFolderSheet(fname);
        };
      }
      const btnDel = head.querySelector("[data-f-del]");
      if (btnDel) {
        btnDel.onclick = (e) => {
          e.stopPropagation();
          openSheet({
            icon: ICON_CAUTION,
            title: `解散文件夹「${fname}」？`,
            desc: `${items.length} 套主题将移回「未分类」，不删除文件。`,
            buttons: [
              { label: "取消", onClick: closeSheet },
              {
                label: "确定解散",
                primary: true,
                onClick: async () => {
                  closeSheet();
                  await api("/api/folders/rename", { method: "POST", body: JSON.stringify({ old_name: fname, new_name: "" }) });
                  await refreshProjects(state.currentId);
                  setStatus(`已解散文件夹「${fname}」，${items.length} 套主题移回未分类`);
                },
              },
            ],
          });
        };
      }

      items.forEach((p) => {
        const row = document.createElement("div");
        row.className = "drawer-item" + (p.id === state.currentId ? " active" : "");
        row.dataset.pid = p.id;
        row.draggable = true;
        row.title = "点击打开 · 拖拽到上方任意文件夹名上即可归类";
        row.addEventListener("dragstart", (e) => {
          e.dataTransfer.setData("text/plain", p.id);
          e.dataTransfer.effectAllowed = "move";
          row.classList.add("dragging");
        });
        row.addEventListener("dragend", () => row.classList.remove("dragging"));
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
        body.appendChild(row);
      });
      list.appendChild(head);
      list.appendChild(body);
    });
  }

  async function moveProjectToFolder(pid, targetFolder) {
    const target = state.projects.find((x) => x.id === pid);
    if (!target || (target.folder || "").trim() === targetFolder) return;
    const data = await api(`/api/projects/${encodeURIComponent(pid)}`);
    const proj = data.project;
    proj.folder = targetFolder;
    const saved = await api(`/api/projects/${encodeURIComponent(pid)}`, {
      method: "PUT",
      body: JSON.stringify(proj),
    });
    const idx = state.projects.findIndex((x) => x.id === pid);
    if (idx >= 0) state.projects[idx] = saved.project;
    if (state.current && state.current.id === pid) {
      state.current = saved.project;
      if ($("inp-folder")) $("inp-folder").value = targetFolder;
    }
    if (targetFolder) state.collapsedFolders[targetFolder] = false;
    renderDrawer();
    setStatus(`已将「${proj.title || pid}」移入 ${targetFolder || "未分类"}`);
  }

  function openRenameFolderSheet(oldName) {
    openSheet({
      icon: ICON_APP,
      title: `重命名「${oldName}」`,
      desc: "留空则解散至「未分类」。",
      html: `<div class="form-row"><label style="width:86px;">新文件夹名：</label><input class="aqua-input flex-1" id="sh-ren-folder" value="${escapeHtml(oldName)}" /></div>`,
      buttons: [
        { label: "取消", onClick: closeSheet },
        {
          label: "确定改名",
          primary: true,
          onClick: async () => {
            const newName = ($("sh-ren-folder")?.value || "").trim();
            closeSheet();
            await api("/api/folders/rename", { method: "POST", body: JSON.stringify({ old_name: oldName, new_name: newName }) });
            await refreshProjects(state.currentId);
            setStatus(newName ? `已将「${oldName}」改名为「${newName}」` : `已解散文件夹「${oldName}」`);
          },
        },
      ],
    });
  }

  function openNewFolderSheet() {
    openSheet({
      icon: ICON_APP,
      title: "新建文件夹",
      desc: state.current ? `创建后将「${state.current.title || state.current.id}」移入。` : "输入文件夹名称。",
      html: `<div class="form-row"><label style="width:86px;">文件夹名：</label><input class="aqua-input flex-1" id="sh-new-folder" placeholder="例如：东方 / 术力口 / 收藏精选" /></div>`,
      buttons: [
        { label: "取消", onClick: closeSheet },
        {
          label: "创建并移入",
          primary: true,
          onClick: async () => {
            const fname = ($("sh-new-folder")?.value || "").trim();
            if (!fname) return;
            closeSheet();
            if (state.current) {
              await moveProjectToFolder(state.current.id, fname);
            }
          },
        },
      ],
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
      // Flush any unsaved text edit in the currently focused input before switching projects
      if (state.current && state.current.id !== pid && document.activeElement && ["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName)) {
        document.activeElement.blur();
        await persistCurrent();
      }
      const data = await api(`/api/projects/${encodeURIComponent(pid)}`);
      state.currentId = pid;
      state.current = data.project;
      const c3 = state.current.theme_3ds || {};
      const hasBuilt = !!state.current.build?.preview_3ds_path;
      const hasSavedEdits = !!c3.preview_dirty
        || Math.abs(numOr(c3.top_offset_x, 0)) > 0.1
        || Math.abs(numOr(c3.top_offset_y, 0)) > 0.1
        || Math.abs(numOr(c3.top_zoom, 1.0) - 1.0) > 0.005
        || Math.abs(numOr(c3.bottom_offset_x, 0)) > 0.1
        || Math.abs(numOr(c3.bottom_offset_y, 0)) > 0.1
        || Math.abs(numOr(c3.bottom_zoom, 1.0) - 1.0) > 0.005;
      state.view3dsMode = (hasBuilt && !hasSavedEdits) ? "built" : "live";
      state.live3dsTop = !hasBuilt || hasSavedEdits;
      state.live3dsBot = !hasBuilt || hasSavedEdits;
      state.hwBotPage = 0;
      state.hwBotBounceStep = 0;
      state.portraitPageIdx = 0;
      seedProjectHistory(state.current);
      const vidTop = $("vid-3ds-top");
      const vidBot = $("vid-3ds-bot");
      const vUrl = state.current.source?.video_path ? `/api/projects/${encodeURIComponent(pid)}/video` : "";
      [vidTop, vidBot].forEach((v) => {
        if (!v) return;
        v.classList.remove("active");
        if (vUrl) {
          if (v.dataset.src !== vUrl) {
            v.dataset.src = vUrl;
            v.src = vUrl;
            v.load();
          }
        } else {
          v.removeAttribute("src");
          v.dataset.src = "";
        }
      });
      const titleStr = `${appDisplayName()} — ${state.current.title || state.current.id}`;
      if ($("window-title")) $("window-title").textContent = titleStr;
      document.title = titleStr;
      renderDrawer();
      renderCurrentProject();
      setStatus(`已切换主题：${state.current.title || state.current.id}`);
    } catch (e) {
      setStatus(`切换失败（本地服务未响应，请重新打开 ${appDisplayName()}）：${e.message}`);
    }
  }

  function renderCurrentProject() {
    const p = state.current;
    if (!p) return;
    const rawDur = Number(p.source?.duration_sec || 0);
    const dur = rawDur > 1 ? Math.max(5, Math.round(rawDur * 10) / 10) : 240;

    // Tab 1: Ingest
    $("inp-title").value = p.title || "";
    $("inp-short-title").value = p.short_title || "";
    $("inp-provider").value = p.provider || "";
    if ($("inp-folder")) $("inp-folder").value = p.folder || "";
    $("inp-yt-url").value = p.source?.source_url || p.source?.youtube_url || "";
    $("sel-cookies-browser").value = p.source?.cookies_browser || "";
    $("inp-video-path").value = p.source?.video_path || "";
    $("inp-audio-path").value = p.source?.audio_path || "";
    const hasAudioSrc = !!(p.source?.audio_path || p.source?.video_path);
    if ($("row-bgm-player") && $("aud-bgm-preview")) {
      $("row-bgm-player").style.display = hasAudioSrc ? "flex" : "none";
      const aUrl = hasAudioSrc ? `/api/projects/${encodeURIComponent(p.id)}/audio` : "";
      if ($("aud-bgm-preview").dataset.src !== aUrl) {
        $("aud-bgm-preview").dataset.src = aUrl;
        $("aud-bgm-preview").src = aUrl;
      }
    }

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
    const tTopVal = Math.min(dur, Math.max(0, numOr(c3.top_time_sec, 15)));
    const tBotVal = Math.min(dur, Math.max(0, numOr(c3.bottom_time_sec, 45)));
    $("sld-3ds-top").value = tTopVal.toFixed(1);
    $("sld-3ds-bot").value = tBotVal.toFixed(1);
    $("num-3ds-top").value = tTopVal.toFixed(1);
    $("num-3ds-bot").value = tBotVal.toFixed(1);

    // Bottom multi-frame controls (up to 3 frames: single | pagescroll | bouncescroll | slowscroll)
    const botMode = c3.bottom_mode || "single";
    if ($("sel-3ds-bot-mode")) {
      $("sel-3ds-bot-mode").value = botMode;
      $("sel-3ds-bot-mode").disabled = !hasVideo;
    }
    const rawBotTimes = Array.isArray(c3.bottom_page_times) && c3.bottom_page_times.length >= 3
      ? c3.bottom_page_times
      : [tBotVal, Math.min(dur, tBotVal + 22), Math.min(dur, tBotVal + 44)];
    for (let i = 0; i < 3; i++) {
      const sld = $(`sld-3ds-bot-${i}`);
      const num = $(`num-3ds-bot-${i}`);
      const bv = Math.min(dur, Math.max(0, numOr(rawBotTimes[i], tBotVal)));
      if (sld) { sld.disabled = !hasVideo; sld.max = dur; sld.value = bv.toFixed(1); }
      if (num) { num.disabled = !hasVideo; num.max = dur; num.value = bv.toFixed(1); }
    }

    // SlowScroll 3-panel panoramic controls
    const panStyle = c3.top_pan_style || "triptych";
    if ($("sel-3ds-pan-style")) {
      $("sel-3ds-pan-style").value = panStyle;
      $("sel-3ds-pan-style").disabled = !hasVideo;
    }
    const rawPanTimes = Array.isArray(c3.top_pan_times) && c3.top_pan_times.length >= 3
      ? c3.top_pan_times
      : [tTopVal, Math.min(dur, tTopVal + 22), Math.min(dur, tTopVal + 44)];
    for (let i = 0; i < 3; i++) {
      const sld = $(`sld-3ds-pan-${i}`);
      const num = $(`num-3ds-pan-${i}`);
      const tv = Math.min(dur, Math.max(0, numOr(rawPanTimes[i], tTopVal)));
      if (sld) { sld.disabled = !hasVideo; sld.max = dur; sld.value = tv.toFixed(1); }
      if (num) { num.disabled = !hasVideo; num.max = dur; num.value = tv.toFixed(1); }
    }
    state.xy3ds = {
      top: {
        ox: numOr(c3.top_offset_x, 0),
        oy: numOr(c3.top_offset_y, 0),
        zoom: numOr(c3.top_zoom, 1.0),
      },
      bot: {
        ox: numOr(c3.bottom_offset_x, 0),
        oy: numOr(c3.bottom_offset_y, 0),
        zoom: numOr(c3.bottom_zoom, 1.0),
      },
    };
    // Sync Portrait Hinge multi-page state (1..3 pages)
    const pPages = ensurePortraitPages(p);
    if (state.portraitPageIdx >= pPages.length) state.portraitPageIdx = Math.max(0, pPages.length - 1);
    if ($("sel-3ds-portrait-scroll")) $("sel-3ds-portrait-scroll").value = c3.portrait_scroll_mode || "slowscroll";
    if ((c3.mode || "slowscroll") === "portrait_hinge") {
      const activePg = pPages[state.portraitPageIdx] || pPages[0];
      const ptVal = Math.min(dur, Math.max(0, numOr(activePg.time_sec, tTopVal)));
      $("sld-3ds-top").value = ptVal.toFixed(1);
      $("num-3ds-top").value = ptVal.toFixed(1);
      state.xy3ds.top = {
        ox: numOr(activePg.offset_x, 0),
        oy: numOr(activePg.offset_y, 0),
        zoom: numOr(activePg.zoom, 1.0),
      };
    }
    syncXyControlsUI();
    sync3dsModeControls();
    renderPortraitPagesStrip();
    $("chk-3ds-top-sub").checked = !!c3.top_crop_subtitle;
    $("chk-3ds-bot-sub").checked = !!c3.bottom_crop_subtitle;
    $("chk-3ds-bgm").checked = c3.bgm_enabled !== false;
    $("chk-3ds-reuse-bgm").checked = c3.reuse_existing_bgm !== false;
    const bgmStart = Math.max(0, numOr(c3.bgm_start_sec, 0));
    if ($("sld-3ds-bgm-start")) {
      const maxStart = rawDur > 10 ? Math.max(0, Math.round(rawDur - 5)) : Math.max(60, Math.round(dur));
      $("sld-3ds-bgm-start").max = maxStart;
      $("sld-3ds-bgm-start").value = Math.min(maxStart, bgmStart).toFixed(1);
    }
    if ($("lbl-3ds-bgm-start")) $("lbl-3ds-bgm-start").textContent = `${bgmStart.toFixed(1)}s`;
    $("sld-3ds-bgm-max").value = c3.bgm_max_sec || 170;
    $("lbl-3ds-bgm-max").textContent = `${c3.bgm_max_sec || 170}s`;
    $("sld-3ds-bgm-gain").value = c3.bgm_gain_db ?? -1.5;
    $("lbl-3ds-bgm-gain").textContent = `${Number(c3.bgm_gain_db ?? -1.5).toFixed(1)}dB`;
    if ($("btn-3ds-clear-ov")) {
      const hasOv = !!(c3.top_image_override || c3.bottom_image_override) && !!p.source?.video_path;
      $("btn-3ds-clear-ov").style.display = hasOv ? "inline-flex" : "none";
    }
    if ($("btn-3ds-upload-bot")) {
      $("btn-3ds-upload-bot").style.display = (c3.mode || "slowscroll") === "portrait_hinge" ? "none" : "inline-flex";
    }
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
    if ($("sel-psv-scroll-fx")) $("sel-psv-scroll-fx").value = cp.scroll_effect || "stock";
    if ($("sel-psv-scroll-ease")) $("sel-psv-scroll-ease").value = cp.scroll_ease || "out";
    const sInt = numOr(cp.scroll_intensity, 1.0);
    if ($("sld-psv-scroll-intensity")) $("sld-psv-scroll-intensity").value = sInt.toFixed(1);
    if ($("lbl-psv-scroll-intensity")) $("lbl-psv-scroll-intensity").textContent = `${sInt.toFixed(1)}×`;
    if ($("sel-psv-motion")) $("sel-psv-motion").value = cp.motion_depth || "off";
    if ($("sel-psv-icon-layout")) $("sel-psv-icon-layout").value = cp.icon_layout || "grid";
    if ($("sel-psv-app-fx")) $("sel-psv-app-fx").value = cp.app_page_effect || "stock";
    if ($("psv-fx-stage-tag")) $("psv-fx-stage-tag").textContent = cp.scroll_effect || "stock";
    renderPsvBubblesUI(p);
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
      const pagesArr = p.theme_psv?.pages || [];
      const totalPsvP = Math.max(1, pagesArr.length || 7);
      const thumbsHtml = hasPsv
        ? Array.from({ length: totalPsvP }, (_, i) => {
            const pnum = i + 1;
            const pg = pagesArr[i];
            const thumbSrc = (hasVid && pg?.clip_dirty)
              ? buildPsvFrameUrl(p.id, numOr(pg.start_sec, 15))
              : `/api/projects/${encodeURIComponent(p.id)}/preview?kind=psv_p${pnum}`;
            return `<div class="mini-psv-thumb ${pnum === 1 ? "active" : ""}" data-psv-p="${pnum}" title="切换预览 Page ${pnum}">
              <img src="${thumbSrc}" alt="P${pnum}" />
            </div>`;
          }).join("")
        : "";
      const psvMainSrc = (idx0) => {
        const pg = pagesArr[idx0];
        if (hasVid && pg?.clip_dirty) {
          const s = numOr(pg.start_sec, 15);
          const d = Math.max(0.8, Math.min(8.0, numOr(pg.duration_sec, 3.5)));
          const f = numOr(p.theme_psv?.fps, 6);
          const r = p.theme_psv?.resolution || "480x272";
          return `/api/projects/${encodeURIComponent(p.id)}/clip_preview?start=${s.toFixed(1)}&dur=${d.toFixed(1)}&fps=${f}&res=${encodeURIComponent(r)}`;
        }
        return `/api/projects/${encodeURIComponent(p.id)}/preview?kind=psv_anim${idx0 + 1}`;
      };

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
                  ? `<div class="n3ds-shell showcase-3ds-shell" id="frame-sc-3ds" title="点击进入 3DS 双屏工位">
                      <div class="n3ds-lid">
                        <div class="n3ds-lid-topmeta">
                          <span class="n3ds-cam-dot"></span>
                          <span class="n3ds-3d-led"></span>
                        </div>
                        <div class="n3ds-lid-row">
                          <div class="n3ds-speaker-dots"><i></i><i></i><i></i><i></i><i></i><i></i></div>
                          <div class="n3ds-bezel-top">
                            <div class="n3ds-screen-top">
                              <img src="/api/projects/${encodeURIComponent(p.id)}/preview?kind=3ds_top" alt="3DS Top" />
                            </div>
                          </div>
                          <div class="n3ds-speaker-dots"><i></i><i></i><i></i><i></i><i></i><i></i></div>
                        </div>
                      </div>
                      <div class="n3ds-hinge" id="sc-3ds-hinge-bar" style="height:20px;">
                        <span style="width:6px;"></span>
                        <span class="n3ds-hinge-cam" aria-hidden="true"></span>
                        <span class="n3ds-hinge-led"></span>
                      </div>
                      <div class="n3ds-deck">
                        <div class="n3ds-deck-main">
                          <div class="n3ds-ctrl-col n3ds-ctrl-left">
                            <div class="n3ds-cpad-well"><div class="n3ds-cpad"></div></div>
                            <div class="n3ds-dpad"></div>
                            <button type="button" tabindex="-1" class="n3ds-left-home">HOME</button>
                          </div>
                          <div class="n3ds-bezel-bot">
                            <div class="n3ds-screen-bot">
                              <img src="/api/projects/${encodeURIComponent(p.id)}/preview?kind=3ds_bot" alt="3DS Bottom" />
                            </div>
                          </div>
                          <div class="n3ds-ctrl-col n3ds-ctrl-right">
                            <button type="button" tabindex="-1" class="n3ds-cstick"></button>
                            <div class="n3ds-abxy">
                              <button type="button" tabindex="-1" class="btn-x">X</button>
                              <button type="button" tabindex="-1" class="btn-y">Y</button>
                              <button type="button" tabindex="-1" class="btn-a">A</button>
                              <button type="button" tabindex="-1" class="btn-b">B</button>
                            </div>
                            <div class="n3ds-side-ss">
                              <button type="button" tabindex="-1" class="n3ds-side-dot-row"><span class="n3ds-side-dot"></span><span>START</span></button>
                              <button type="button" tabindex="-1" class="n3ds-side-dot-row"><span class="n3ds-side-dot"></span><span>SELECT</span></button>
                            </div>
                          </div>
                        </div>
                        <div class="n3ds-deck-foot">
                          <button type="button" tabindex="-1" class="n3ds-pill-key n3ds-foot-ss">SELECT</button>
                          <button type="button" tabindex="-1" class="n3ds-pill-key">HOME</button>
                          <button type="button" tabindex="-1" class="n3ds-pill-key n3ds-foot-ss">START</button>
                        </div>
                      </div>
                    </div>`
                  : `<div class="showcase-empty">尚未构建 3DS 主题<br/>进入「3DS 双屏工位」选帧并构建即可生成</div>`
              }
            </div>
          </div>

          <div class="showcase-card">
            <div class="showcase-head">
              <span>PS Vita 动态壁纸成品预览${hasPsv ? `（${totalPsvP} 页 VTV 循环）` : ""}</span>
              <button class="aqua-btn aqua-btn-small ${hasPsv ? "aqua-btn-primary" : ""}" id="btn-sc-psv">进入 PSV 工位</button>
            </div>
            <div class="showcase-body">
              ${
                hasPsv
                  ? `<div class="mini-psv-frame" id="frame-sc-psv" title="点击进入 PSV 动态壁纸工位">
                      <div class="mini-psv-screen">
                        <img id="img-sc-psv-anim" src="${psvMainSrc(0)}" alt="PSV Animated Loop" />
                        <span class="film-time-badge" id="lbl-sc-psv-page">Page 1 · VTV 动态循环</span>
                      </div>
                    </div>
                    <div class="mini-psv-strip" id="strip-sc-psv" style="grid-template-columns: repeat(${Math.min(10, totalPsvP)}, 1fr);">${thumbsHtml}</div>`
                  : `<div class="showcase-empty">此主题为 <strong>3DS 专属竖屏壁纸</strong>，当前无 PSV 动态版。<br/>如需制作 PSV 版，填入视频源后进入「PSV 动态壁纸」即可生成。</div>`
              }
            </div>
          </div>
        </div>`;

      const go3 = () => switchTab("3ds");
      const gop = () => switchTab("psv");
      if ($("btn-sc-3ds")) $("btn-sc-3ds").onclick = go3;
      if ($("frame-sc-3ds")) {
        $("frame-sc-3ds").onclick = go3;
        apply3dsShellTheme(state.shellId);
      }
      if ($("btn-sc-psv")) $("btn-sc-psv").onclick = gop;
      if ($("frame-sc-psv")) $("frame-sc-psv").onclick = gop;
      if ($("strip-sc-psv")) {
        $("strip-sc-psv").querySelectorAll(".mini-psv-thumb").forEach((el) => {
          el.onclick = () => {
            const pn = Number(el.dataset.psvP || 1);
            $("strip-sc-psv").querySelectorAll(".mini-psv-thumb").forEach((x) => x.classList.remove("active"));
            el.classList.add("active");
            $("img-sc-psv-anim").src = psvMainSrc(pn - 1);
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
      ["close_main", "关钮"],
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
        persistCurrent(true);
      };
      box.appendChild(wrap);
    });
  }

  function update3dsBudgetBar() {
    const maxSec = Number($("sld-3ds-bgm-max").value || 170);
    const startSec = Number($("sld-3ds-bgm-start")?.value || 0);
    const realDur = Number(state.current?.source?.duration_sec || 0);
    const effSec = realDur > 1 ? Math.min(maxSec, Math.max(5, realDur - startSec)) : maxSec;
    const estBytes = effSec * 18400 + 24000; // 16kHz stereo DSP-ADPCM ~18.4 KB/s
    const pct = Math.min(100, Math.round((estBytes / 3371008) * 100));
    $("lbl-3ds-budget").textContent = `${effSec.toFixed(0)}s · ~${(estBytes / 1024 / 1024).toFixed(2)} MiB (${pct}%)`;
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

  function syncXyControlsUI() {
    const mode = $("sel-3ds-mode")?.value || "slowscroll";
    const isPortrait = mode === "portrait_hinge";
    if (isPortrait) state.xyTarget = "top";
    const t = state.xyTarget === "bot" ? "bot" : "top";
    const cur = state.xy3ds[t] || { ox: 0, oy: 0, zoom: 1.0 };
    if ($("btn-xy-tab-top")) {
      $("btn-xy-tab-top").style.display = isPortrait ? "none" : "inline-flex";
      $("btn-xy-tab-top").classList.toggle("aqua-btn-primary", t === "top");
    }
    if ($("btn-xy-tab-bot")) {
      $("btn-xy-tab-bot").style.display = isPortrait ? "none" : "inline-flex";
      $("btn-xy-tab-bot").classList.toggle("aqua-btn-primary", t === "bot");
    }
    if ($("badge-xy-linked")) $("badge-xy-linked").style.display = isPortrait ? "inline-flex" : "none";
    if ($("lbl-3ds-xy-title")) {
      $("lbl-3ds-xy-title").textContent = isPortrait
        ? "跨轴整体构图（上下连动）"
        : "位置与缩放";
    }
    if ($("sld-3ds-ox")) $("sld-3ds-ox").value = Math.round(cur.ox);
    if ($("sld-3ds-oy")) $("sld-3ds-oy").value = Math.round(cur.oy);
    if ($("sld-3ds-zoom")) $("sld-3ds-zoom").value = Math.round(cur.zoom * 100);
    if ($("lbl-3ds-ox")) $("lbl-3ds-ox").textContent = `${cur.ox > 0 ? "+" : ""}${Math.round(cur.ox)}%`;
    if ($("lbl-3ds-oy")) $("lbl-3ds-oy").textContent = `${cur.oy > 0 ? "+" : ""}${Math.round(cur.oy)}%`;
    if ($("lbl-3ds-zoom")) $("lbl-3ds-zoom").textContent = `${Math.round(cur.zoom * 100)}%`;
  }

  function ensurePortraitPages(p) {
    if (!p || !p.theme_3ds) return [];
    const c3 = p.theme_3ds;
    if (!Array.isArray(c3.portrait_pages) || !c3.portrait_pages.length) {
      c3.portrait_pages = [{
        image_override: c3.top_image_override || "",
        time_sec: numOr(c3.top_time_sec, 15.0),
        offset_x: numOr(c3.top_offset_x, 0.0),
        offset_y: numOr(c3.top_offset_y, 0.0),
        zoom: numOr(c3.top_zoom, 1.0),
      }];
    }
    return c3.portrait_pages;
  }

  function saveActivePortraitPageFromControls() {
    if (!state.current) return;
    if (($("sel-3ds-mode")?.value || "") !== "portrait_hinge") return;
    const pages = ensurePortraitPages(state.current);
    const idx = Math.max(0, Math.min(pages.length - 1, state.portraitPageIdx || 0));
    const pg = pages[idx];
    pg.time_sec = numOr($("sld-3ds-top")?.value, 15.0);
    pg.offset_x = numOr(state.xy3ds.top.ox, 0.0);
    pg.offset_y = numOr(state.xy3ds.top.oy, 0.0);
    pg.zoom = numOr(state.xy3ds.top.zoom, 1.0);
    if (idx === 0) {
      state.current.theme_3ds.top_time_sec = pg.time_sec;
      state.current.theme_3ds.top_offset_x = pg.offset_x;
      state.current.theme_3ds.top_offset_y = pg.offset_y;
      state.current.theme_3ds.top_zoom = pg.zoom;
    }
  }

  function selectPortraitPage(idx) {
    if (!state.current) return;
    saveActivePortraitPageFromControls();
    const pages = ensurePortraitPages(state.current);
    const clamped = Math.max(0, Math.min(pages.length - 1, idx));
    state.portraitPageIdx = clamped;
    const pg = pages[clamped];
    const dur = Math.max(30, Math.round((state.current.source?.duration_sec || 240) * 10) / 10);
    const pt = Math.min(dur, Math.max(0, numOr(pg.time_sec, 15.0)));
    if ($("sld-3ds-top")) $("sld-3ds-top").value = pt.toFixed(1);
    if ($("num-3ds-top")) $("num-3ds-top").value = pt.toFixed(1);
    state.xy3ds.top = {
      ox: numOr(pg.offset_x, 0.0),
      oy: numOr(pg.offset_y, 0.0),
      zoom: numOr(pg.zoom, 1.0),
    };
    state.live3dsTop = true;
    state.live3dsBot = true;
    state.hwScrollPct = pages.length === 2 ? (clamped === 0 ? 0 : 100) : (pages.length === 3 ? clamped * 50 : 0);
    syncXyControlsUI();
    renderPortraitPagesStrip();
    update3dsPreviewImages();
  }

  function renderPortraitPagesStrip() {
    const p = state.current;
    const strip = $("portrait-pages-strip");
    if (!p || !strip) return;
    const mode = $("sel-3ds-mode")?.value || "slowscroll";
    if (mode !== "portrait_hinge") return;
    const pages = ensurePortraitPages(p);
    const activeIdx = Math.max(0, Math.min(pages.length - 1, state.portraitPageIdx || 0));
    state.portraitPageIdx = activeIdx;
    if ($("btn-3ds-portrait-add")) $("btn-3ds-portrait-add").disabled = pages.length >= 3;
    if ($("sel-3ds-portrait-scroll")) $("sel-3ds-portrait-scroll").style.display = pages.length >= 2 ? "inline-block" : "none";
    const labels = pages.length === 1 ? ["第 1 页"] : (pages.length === 2 ? ["第 1 页 (左)", "第 2 页 (右)"] : ["第 1 页 (左)", "第 2 页 (中)", "第 3 页 (右)"]);
    strip.innerHTML = "";
    pages.forEach((pg, i) => {
      const card = document.createElement("div");
      card.className = "portrait-page-card" + (i === activeIdx ? " active" : "");
      card.dataset.portraitIdx = String(i);
      const topU = build3dsPortraitPairUrl(p.id, "top", i);
      const botU = build3dsPortraitPairUrl(p.id, "bot", i);
      const subTag = pg.image_override ? "长图" : `${numOr(pg.time_sec, 15).toFixed(1)}s`;
      card.innerHTML = `
        <div class="portrait-page-mini-top"><img src="${topU}" alt="P${i + 1} Top" /></div>
        <div class="portrait-page-mini-hinge"></div>
        <div class="portrait-page-mini-bot"><img src="${botU}" alt="P${i + 1} Bot" /></div>
        <div class="portrait-page-foot">
          <span>${labels[i]} · <span style="font-weight:400; color:#556;">${subTag}</span></span>
          ${pages.length > 1 ? `<button type="button" class="portrait-page-del" data-pdel="${i}" title="移除此页">×</button>` : ""}
        </div>`;
      card.onclick = (e) => {
        if (e.target.closest("[data-pdel]")) return;
        selectPortraitPage(i);
      };
      const delBtn = card.querySelector("[data-pdel]");
      if (delBtn) {
        delBtn.onclick = async (e) => {
          e.stopPropagation();
          if (pages.length <= 1) return;
          pages.splice(i, 1);
          if (state.portraitPageIdx >= pages.length) state.portraitPageIdx = pages.length - 1;
          // Mirror new page 0 back to legacy fields
          const p0 = pages[0];
          p.theme_3ds.top_image_override = p0.image_override || "";
          p.theme_3ds.top_time_sec = numOr(p0.time_sec, 15.0);
          p.theme_3ds.top_offset_x = numOr(p0.offset_x, 0.0);
          p.theme_3ds.top_offset_y = numOr(p0.offset_y, 0.0);
          p.theme_3ds.top_zoom = numOr(p0.zoom, 1.0);
          await persistCurrent(true);
          renderCurrentProject();
        };
      }
      strip.appendChild(card);
    });
  }

  function build3dsPortraitPairUrl(pid, part, pageOverrideIdx = null) {
    const hinge = Number($("sld-3ds-hinge")?.value || 66);
    const pages = state.current ? ensurePortraitPages(state.current) : [];
    const idx = pageOverrideIdx !== null ? pageOverrideIdx : Math.max(0, Math.min(Math.max(0, pages.length - 1), state.portraitPageIdx || 0));
    const isCurrent = idx === (state.portraitPageIdx || 0);
    const pg = pages[idx] || {};
    const xy = isCurrent ? (state.xy3ds.top || { ox: 0, oy: 0, zoom: 1.0 }) : { ox: numOr(pg.offset_x, 0), oy: numOr(pg.offset_y, 0), zoom: numOr(pg.zoom, 1.0) };
    const tVal = isCurrent ? Number($("sld-3ds-top")?.value || 15) : numOr(pg.time_sec, 15);
    const useSim = $("chk-3ds-rgb565")?.checked !== false ? "1" : "0";
    const cropSub = $("chk-3ds-top-sub")?.checked ? "1" : "0";
    const pal = state.current?.theme_3ds?.palette || {};
    const params = new URLSearchParams({
      part,
      page: String(idx),
      hinge: String(Math.round(hinge)),
      ox: Number(xy.ox || 0).toFixed(1),
      oy: Number(xy.oy || 0).toFixed(1),
      zoom: Number(xy.zoom || 1.0).toFixed(2),
      t: Number(tVal).toFixed(1),
      crop_sub: cropSub,
      sim: useSim,
      dark: pal.dark || "#0c0a1c",
      accent: pal.accent || "#26f7d9",
    });
    return `/api/projects/${encodeURIComponent(pid)}/portrait_pair?${params.toString()}`;
  }

  function hasNonZeroXy(which) {
    const c = state.xy3ds[which] || { ox: 0, oy: 0, zoom: 1.0 };
    return Math.abs(c.ox) > 0.1 || Math.abs(c.oy) > 0.1 || Math.abs(c.zoom - 1.0) > 0.005;
  }

  function build3dsFrameUrl(pid, tSec, which) {
    const useSim = $("chk-3ds-rgb565")?.checked !== false;
    const cropSub = which === "top" ? $("chk-3ds-top-sub")?.checked : $("chk-3ds-bot-sub")?.checked;
    const pal = state.current?.theme_3ds?.palette || {};
    const xy = state.xy3ds[which] || { ox: 0, oy: 0, zoom: 1.0 };
    const params = new URLSearchParams({
      t: Number(tSec || 0).toFixed(1),
      w: which === "top" ? "400" : "320",
      h: "240",
      sim: useSim ? (which === "top" ? "3ds_top" : "3ds_bot") : "raw",
      crop_sub: cropSub ? "1" : "0",
      ox: Number(xy.ox || 0).toFixed(1),
      oy: Number(xy.oy || 0).toFixed(1),
      zoom: Number(xy.zoom || 1.0).toFixed(2),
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

  function build3dsSlowscrollUrl(projectId) {
    const style = $("sel-3ds-pan-style")?.value || "triptych";
    const t0 = style === "mirror" ? Number($("sld-3ds-top")?.value || 15) : Number($("sld-3ds-pan-0")?.value || 15);
    const t1 = Number($("sld-3ds-pan-1")?.value || 37);
    const t2 = Number($("sld-3ds-pan-2")?.value || 59);
    const cropSub = $("chk-3ds-top-sub")?.checked ? "1" : "0";
    const useSim = $("chk-3ds-rgb565")?.checked !== false ? "1" : "0";
    const pal = state.current?.theme_3ds?.palette || {};
    const dark = encodeURIComponent(pal.dark || "#0c0a1c");
    const xy = state.xy3ds.top || { ox: 0, oy: 0, zoom: 1.0 };
    return `/api/projects/${encodeURIComponent(projectId)}/slowscroll_preview?t0=${t0.toFixed(1)}&t1=${t1.toFixed(1)}&t2=${t2.toFixed(1)}&style=${encodeURIComponent(style)}&crop_sub=${cropSub}&sim=${useSim}&ox=${xy.ox.toFixed(1)}&oy=${xy.oy.toFixed(1)}&zoom=${xy.zoom.toFixed(2)}&dark=${dark}`;
  }

  function sync3dsModeControls() {
    const mode = $("sel-3ds-mode")?.value || "slowscroll";
    const panStyle = $("sel-3ds-pan-style")?.value || "triptych";
    const botMode = $("sel-3ds-bot-mode")?.value || "single";
    const isSlow = mode === "slowscroll";
    const isHinge = mode === "portrait_hinge";
    const isBotMulti = !isHinge && botMode !== "single";
    if ($("row-3ds-hinge")) $("row-3ds-hinge").style.display = isHinge ? "flex" : "none";
    if ($("box-3ds-portrait-pages")) $("box-3ds-portrait-pages").style.display = isHinge ? "block" : "none";
    if ($("box-3ds-slowscroll")) $("box-3ds-slowscroll").style.display = isSlow ? "block" : "none";
    if ($("pan-triptych-sliders")) $("pan-triptych-sliders").style.display = isSlow && panStyle === "triptych" ? "block" : "none";
    if ($("row-3ds-top-single")) $("row-3ds-top-single").style.display = isSlow && panStyle === "triptych" ? "none" : "flex";
    if ($("row-3ds-bot-mode")) $("row-3ds-bot-mode").style.display = isHinge ? "none" : "flex";
    if ($("row-3ds-bot-single")) $("row-3ds-bot-single").style.display = (isHinge || isBotMulti) ? "none" : "flex";
    if ($("box-3ds-bot-multi")) $("box-3ds-bot-multi").style.display = isBotMulti ? "block" : "none";
  }

  function activeBotTimeSec() {
    const botMode = $("sel-3ds-bot-mode")?.value || "single";
    if (botMode !== "single") {
      const idx = Math.max(0, Math.min(2, state.hwBotPage || 0));
      return numOr($(`sld-3ds-bot-${idx}`)?.value, numOr($("sld-3ds-bot")?.value, 45));
    }
    return numOr($("sld-3ds-bot")?.value, 45);
  }

  function renderBotMultiThumbs() {
    const p = state.current;
    if (!p) return;
    const botMode = $("sel-3ds-bot-mode")?.value || "single";
    if (botMode === "single") return;
    const hasVideo = !!p.source?.video_path;
    const hasBuilt = !!p.build?.preview_3ds_path;
    const useBotLive = (hasVideo && (state.view3dsMode === "live" || state.live3dsBot || !hasBuilt)) || hasNonZeroXy("bot");
    const activeIdx = Math.max(0, Math.min(2, state.hwBotPage || 0));
    for (let i = 0; i < 3; i++) {
      const btn = $(`btn-bot-thumb-${i}`);
      const im = $(`img-bot-thumb-${i}`);
      if (btn) btn.classList.toggle("active", i === activeIdx);
      if (im) {
        if (useBotLive && hasVideo) {
          const ts = numOr($(`sld-3ds-bot-${i}`)?.value, 45);
          im.src = build3dsFrameUrl(p.id, ts, "bot");
        } else if (hasBuilt) {
          im.src = `/api/projects/${encodeURIComponent(p.id)}/preview?kind=3ds_bot_p${i}`;
        }
      }
    }
  }

  function showBotActiveFrame() {
    const p = state.current;
    if (!p) return;
    const botMode = $("sel-3ds-bot-mode")?.value || "single";
    const hasVideo = !!p.source?.video_path;
    const hasBuilt = !!p.build?.preview_3ds_path;
    const useBotLive = (hasVideo && (state.view3dsMode === "live" || state.live3dsBot || !hasBuilt)) || hasNonZeroXy("bot");
    const activeIdx = Math.max(0, Math.min(2, state.hwBotPage || 0));
    for (let i = 0; i < 3; i++) {
      const btn = $(`btn-bot-thumb-${i}`);
      if (btn) btn.classList.toggle("active", i === activeIdx);
    }
    const vb = $("vid-3ds-bot");
    if (vb) vb.classList.remove("active");
    if (useBotLive && hasVideo) {
      scrub3dsBot(build3dsFrameUrl(p.id, activeBotTimeSec(), "bot"), true);
    } else if (hasBuilt) {
      const kind = botMode !== "single" ? `3ds_bot_p${activeIdx}` : "3ds_bot";
      if ($("img-3ds-bot")) $("img-3ds-bot").src = `/api/projects/${encodeURIComponent(p.id)}/preview?kind=${kind}`;
    }
  }

  function update3dsPreviewImages() {
    const p = state.current;
    if (!p) return;
    apply3dsFilterClasses();
    sync3dsModeControls();
    const hasVideo = !!p.source?.video_path;
    const hasBuilt = !!p.build?.preview_3ds_path;
    const mode = $("sel-3ds-mode")?.value || "slowscroll";
    const useTopLive = (hasVideo && (state.view3dsMode === "live" || state.live3dsTop || !hasBuilt)) || hasNonZeroXy("top");
    const useBotLive = (hasVideo && (state.view3dsMode === "live" || state.live3dsBot || !hasBuilt)) || hasNonZeroXy("bot");
    if ($("btn-3ds-view-live")) $("btn-3ds-view-live").classList.toggle("aqua-btn-primary", useTopLive || useBotLive);
    if ($("btn-3ds-view-built")) $("btn-3ds-view-built").classList.toggle("aqua-btn-primary", !(useTopLive || useBotLive));
    if ($("btn-3ds-upload-bot")) $("btn-3ds-upload-bot").style.display = mode === "portrait_hinge" ? "none" : "inline-flex";

    $("n3ds-mockup-live").style.display = "flex";
    $("n3ds-mockup-built").style.display = "none";

    const presetNow = SHELL_3DS_PRESETS.find((x) => x.id === state.shellId) || SHELL_3DS_PRESETS[0];
    const hinge = mode === "portrait_hinge" ? numOr($("sld-3ds-hinge").value, presetNow.hingePx || 66) : (presetNow.hingePx || 66);
    apply3dsShellTheme(state.shellId, false);
    applyPhysicalHingeHeight(hinge, presetNow);
    syncXyControlsUI();
    const useSim = $("chk-3ds-rgb565")?.checked !== false;
    $("mask-3ds-top-sub").style.display = useTopLive && !useSim && $("chk-3ds-top-sub").checked ? "flex" : "none";
    $("mask-3ds-bot-sub").style.display = useBotLive && !useSim && $("chk-3ds-bot-sub").checked ? "flex" : "none";

    // Portrait Hinge mode ALWAYS renders BOTH screens from ONE unbroken continuous canvas (1..3 pages)!
    const portraitPages = ensurePortraitPages(p);
    const hasUncutPortrait = !!(p.theme_3ds?.top_image_override) || portraitPages.some((pg) => !!pg.image_override) || portraitPages.length >= 2;
    if (mode === "portrait_hinge" && (hasUncutPortrait || useTopLive || hasNonZeroXy("top"))) {
      const vt = $("vid-3ds-top");
      const vb = $("vid-3ds-bot");
      if (vt) vt.classList.remove("active");
      if (vb) vb.classList.remove("active");
      if ($("img-3ds-top")) { $("img-3ds-top").style.transform = ""; $("img-3ds-top").style.transformOrigin = ""; }
      if ($("img-3ds-bot")) { $("img-3ds-bot").style.transform = ""; $("img-3ds-bot").style.transformOrigin = ""; }
      state.xyBaked.top = { ...state.xy3ds.top };
      state.xyBaked.bot = { ...state.xy3ds.top };
      scrub3dsTop(build3dsPortraitPairUrl(p.id, "top"), true);
      scrub3dsBot(build3dsPortraitPairUrl(p.id, "bot"), true);
      renderPortraitPagesStrip();
      if (window.apply3dsTopPan) window.apply3dsTopPan();
      if (window.render3dsInteractiveGrid) window.render3dsInteractiveGrid();
      return;
    }

    let topSrcForStrip = "";
    if ($("img-3ds-top")) { $("img-3ds-top").style.transform = ""; $("img-3ds-top").style.transformOrigin = ""; }
    if ($("img-3ds-bot")) { $("img-3ds-bot").style.transform = ""; $("img-3ds-bot").style.transformOrigin = ""; }
    if (useTopLive) {
      const vt = $("vid-3ds-top");
      if (vt) vt.classList.remove("active");
      state.xyBaked.top = { ...state.xy3ds.top };
      if (hasVideo && mode === "slowscroll") {
        topSrcForStrip = build3dsSlowscrollUrl(p.id);
        scrub3dsTop(topSrcForStrip, true);
      } else {
        topSrcForStrip = build3dsFrameUrl(p.id, $("sld-3ds-top").value || 15, "top");
        scrub3dsTop(topSrcForStrip, true);
      }
    } else if (hasBuilt) {
      const vt = $("vid-3ds-top");
      if (vt) vt.classList.remove("active");
      state.xyBaked.top = { ox: 0, oy: 0, zoom: 1.0 };
      // Load full panoramic 1008x240 top.png so D-Pad / drag genuinely SlowScrolls!
      topSrcForStrip = `/api/projects/${encodeURIComponent(p.id)}/preview?kind=3ds_top_pan`;
      $("img-3ds-top").src = topSrcForStrip;
    }
    if (topSrcForStrip && $("img-3ds-pan-strip")) {
      $("img-3ds-pan-strip").src = topSrcForStrip;
    }
    if (window.apply3dsTopPan) window.apply3dsTopPan();
    if (window.render3dsInteractiveGrid) window.render3dsInteractiveGrid();

    if (useBotLive) {
      const vb = $("vid-3ds-bot");
      if (vb) vb.classList.remove("active");
      state.xyBaked.bot = { ...state.xy3ds.bot };
      scrub3dsBot(build3dsFrameUrl(p.id, activeBotTimeSec(), "bot"), true);
    } else if (hasBuilt) {
      const vb = $("vid-3ds-bot");
      if (vb) vb.classList.remove("active");
      state.xyBaked.bot = { ox: 0, oy: 0, zoom: 1.0 };
      const botMode = $("sel-3ds-bot-mode")?.value || "single";
      const kind = botMode !== "single" ? `3ds_bot_p${Math.max(0, Math.min(2, state.hwBotPage || 0))}` : "3ds_bot";
      $("img-3ds-bot").src = `/api/projects/${encodeURIComponent(p.id)}/preview?kind=${kind}`;
    }
    renderBotMultiThumbs();
  }

  // --- PS Vita Notification Bubble & 21 System Icon Studio ---
  const PSV_BUBBLES_DEFAULT = {
    hue_shift: 0,
    saturation: 100,
    brightness: 100,
    tint_mode: "hsv",
    tint_color: "#33ffcc",
    tint_dark: "#101224",
    grad_color1: "#38b6ff",
    grad_color2: "#ff47c2",
    grad_color3: "#ffe066",
    grad_use3: false,
    grad_angle: 135,
    grad_style: "conic",
    ring_style: "none",
    notice_shape: "base",
    page_dot_shape: "base",
    bar_color: "#090812",
    indicator_color: "#33ffcc",
    notice_font_color: "#ffffff",
    notice_glow_color: "#33ffcc",
    notify_bg_color: "#090812",
    notify_border_color: "#33ffcc",
    notify_font_color: "#ffffff",
    custom_icons: {},
  };

  const PSV_SPECIAL_SLOTS = [
    { file: "notices.png", label: "平时气泡", sub: "无未读 (120×110)", cls: "is-notice" },
    { file: "notice.png", label: "新讯气泡", sub: "有未读 (120×110)", cls: "is-notice" },
    { file: "basePage.png", label: "未选页点", sub: "右侧页码 (22×22)", cls: "is-dot" },
    { file: "curPage.png", label: "当前页点", sub: "高亮页码 (22×22)", cls: "is-dot" },
  ];

  const PSV_APP_SLOTS = [
    { file: "icon_settings.png", label: "设定" },
    { file: "icon_photos.png", label: "相册" },
    { file: "icon_music.png", label: "音乐" },
    { file: "icon_videos.png", label: "视频" },
    { file: "icon_web.png", label: "浏览器" },
    { file: "icon_trophy.png", label: "奖杯" },
    { file: "icon_friends.png", label: "好友" },
    { file: "icon_messages.png", label: "信息" },
    { file: "icon_mail.png", label: "邮件" },
    { file: "icon_calendar.png", label: "日历" },
    { file: "icon_party.png", label: "派对" },
    { file: "icon_cma.png", label: "内容管理" },
    { file: "icon_ps4link.png", label: "PS4 遥控" },
    { file: "icon_ps3link.png", label: "PS3 遥控" },
    { file: "icon_near.png", label: "Near" },
    { file: "icon_parental.png", label: "家长控制" },
    { file: "icon_power.png", label: "电源" },
    { file: "icon_store.png", label: "PS Store*" },
    { file: "icon_welcome.png", label: "欢迎公园*" },
    { file: "icon_pano.png", label: "全景相机*" },
    { file: "icon_pkg.png", label: "安装包*" },
  ];

  const PSV_BUBBLE_PRESETS = {
    stock:    { hue_shift: 0,    saturation: 100, brightness: 100, tint_mode: "hsv",       tint_color: "#33ffcc", tint_dark: "#101224", ring_style: "none",   notice_shape: "base",   page_dot_shape: "base",   bar_color: "#090812", indicator_color: "#33ffcc", notice_font_color: "#ffffff", notice_glow_color: "#33ffcc", notify_bg_color: "#090812", notify_border_color: "#33ffcc", notify_font_color: "#ffffff" },
    sakura:   { hue_shift: 120,  saturation: 112, brightness: 112, tint_mode: "mono_tint", tint_color: "#ff7eb8", tint_dark: "#3b172c", ring_style: "glossy", notice_shape: "heart",  page_dot_shape: "heart",  bar_color: "#2b1322", indicator_color: "#ff9cc8", notice_font_color: "#ffffff", notice_glow_color: "#ff7eb8", notify_bg_color: "#2b1322", notify_border_color: "#ff8ec2", notify_font_color: "#fff4f9" },
    cyber:    { hue_shift: 0,    saturation: 135, brightness: 105, tint_mode: "duotone",   tint_color: "#26f7d9", tint_dark: "#0c0a24", ring_style: "neon",   notice_shape: "diamond",page_dot_shape: "diamond",bar_color: "#0a0820", indicator_color: "#26f7d9", notice_font_color: "#ffffff", notice_glow_color: "#26f7d9", notify_bg_color: "#0a0820", notify_border_color: "#26f7d9", notify_font_color: "#ebfffc" },
    obsidian: { hue_shift: 0,    saturation: 95,  brightness: 98,  tint_mode: "duotone",   tint_color: "#f2c14e", tint_dark: "#121216", ring_style: "double", notice_shape: "star",   page_dot_shape: "star",   bar_color: "#0e0e12", indicator_color: "#f2c14e", notice_font_color: "#121216", notice_glow_color: "#f2c14e", notify_bg_color: "#121216", notify_border_color: "#f2c14e", notify_font_color: "#fff8e6" },
    mint:     { hue_shift: -36,  saturation: 108, brightness: 112, tint_mode: "mono_tint", tint_color: "#4be3b8", tint_dark: "#0f2e28", ring_style: "glossy", notice_shape: "cat",    page_dot_shape: "circle", bar_color: "#102824", indicator_color: "#7ef5d4", notice_font_color: "#ffffff", notice_glow_color: "#4be3b8", notify_bg_color: "#102824", notify_border_color: "#4be3b8", notify_font_color: "#ebfff9" },
    sunset:   { hue_shift: -145, saturation: 122, brightness: 106, tint_mode: "duotone",   tint_color: "#ff8c42", tint_dark: "#261224", ring_style: "neon",   notice_shape: "circle", page_dot_shape: "star",   bar_color: "#1e0f1c", indicator_color: "#ffad66", notice_font_color: "#ffffff", notice_glow_color: "#ff8c42", notify_bg_color: "#1e0f1c", notify_border_color: "#ff8c42", notify_font_color: "#fff5eb" },
    mono:     { hue_shift: 0,    saturation: 0,   brightness: 108, tint_mode: "hsv",       tint_color: "#e6ecf5", tint_dark: "#14161a", ring_style: "double", notice_shape: "circle", page_dot_shape: "square", bar_color: "#101216", indicator_color: "#e6ecf5", notice_font_color: "#101216", notice_glow_color: "#ffffff", notify_bg_color: "#121418", notify_border_color: "#d0d8e4", notify_font_color: "#f5f8fc" },
  };

  function getPsvBubblesCfg(p = state.current) {
    if (!p) return { ...PSV_BUBBLES_DEFAULT, custom_icons: {} };
    const b = p.theme_psv?.bubbles || {};
    return { ...PSV_BUBBLES_DEFAULT, ...b, custom_icons: { ...(b.custom_icons || {}) } };
  }

  function readPsvBubblesFromControls() {
    const prev = getPsvBubblesCfg();
    return {
      ...prev,
      hue_shift: Math.round(numOr($("sld-psv-bub-hue")?.value, 0)),
      saturation: Math.round(numOr($("sld-psv-bub-sat")?.value, 100)),
      brightness: Math.round(numOr($("sld-psv-bub-bri")?.value, 100)),
      tint_mode: $("sel-psv-bub-mode")?.value || "hsv",
      ring_style: $("sel-psv-bub-ring")?.value || "none",
      notice_shape: $("sel-psv-notice-shape")?.value || "base",
      page_dot_shape: $("sel-psv-dot-shape")?.value || "base",
      tint_color: $("col-psv-tint")?.value || "#33ffcc",
      tint_dark: $("col-psv-dark")?.value || "#101224",
      grad_color1: $("col-psv-g1")?.value || "#38b6ff",
      grad_color2: $("col-psv-g2")?.value || "#ff47c2",
      grad_color3: $("col-psv-g3")?.value || "#ffe066",
      grad_use3: !!$("chk-psv-gu3")?.checked,
      grad_angle: Math.round(numOr($("sld-psv-gangle")?.value, 135)),
      grad_style: $("sel-psv-gstyle")?.value || "conic",
      bar_color: $("col-psv-bar")?.value || "#090812",
      indicator_color: $("col-psv-ind")?.value || "#33ffcc",
      notice_font_color: $("col-psv-nfont")?.value || "#ffffff",
      notice_glow_color: $("col-psv-nglow")?.value || "#33ffcc",
      notify_bg_color: $("col-psv-nbg")?.value || "#090812",
      notify_border_color: $("col-psv-nbd")?.value || "#33ffcc",
      notify_font_color: $("col-psv-nft")?.value || "#ffffff",
    };
  }

  function buildPsvBubbleUrl(pid, fname, bcfg) {
    const q = new URLSearchParams({
      name: fname,
      hue: String(Math.round(numOr(bcfg.hue_shift, 0))),
      sat: String(Math.round(numOr(bcfg.saturation, 100))),
      bri: String(Math.round(numOr(bcfg.brightness, 100))),
      mode: bcfg.tint_mode || "hsv",
      tint: bcfg.tint_color || "#33ffcc",
      dark: bcfg.tint_dark || "#101224",
      ring: bcfg.ring_style || "none",
      nshape: bcfg.notice_shape || "base",
      dshape: bcfg.page_dot_shape || "base",
      ind: bcfg.indicator_color || "#33ffcc",
      nglow: bcfg.notice_glow_color || "#33ffcc",
      g1: bcfg.grad_color1 || "#38b6ff",
      g2: bcfg.grad_color2 || "#ff47c2",
      g3: bcfg.grad_color3 || "#ffe066",
      gu3: bcfg.grad_use3 ? "1" : "0",
      gang: String(Math.round(numOr(bcfg.grad_angle, 135))),
      gstyle: bcfg.grad_style || "conic",
      v: String(state.psvBubbleRev || 0),
    });
    return `/api/projects/${encodeURIComponent(pid)}/psv_bubble?${q.toString()}`;
  }

  function syncPsvGradUI(bcfg) {
    const isGrad = (bcfg.tint_mode || "hsv") === "gradient";
    if ($("box-psv-grad")) $("box-psv-grad").style.display = isGrad ? "block" : "none";
    if ($("wrap-psv-g3")) $("wrap-psv-g3").style.display = bcfg.grad_use3 ? "inline-flex" : "none";
    if ($("psv-grad-bar")) {
      const c1 = bcfg.grad_color1 || "#38b6ff";
      const c2 = bcfg.grad_color2 || "#ff47c2";
      const c3 = bcfg.grad_color3 || "#ffe066";
      const stops = bcfg.grad_use3 ? `${c1} 0%, ${c2} 50%, ${c3} 100%` : `${c1} 0%, ${c2} 100%`;
      $("psv-grad-bar").style.background = `linear-gradient(90deg, ${stops})`;
    }
  }

  function updatePsvBubbleLiveStage(bcfg) {
    const p = state.current;
    if (!p) return;
    syncPsvGradUI(bcfg);
    if ($("psv-prev-topbar")) $("psv-prev-topbar").style.background = bcfg.bar_color || "#090812";
    if ($("psv-prev-ind-l")) $("psv-prev-ind-l").style.color = bcfg.indicator_color || "#33ffcc";
    if ($("psv-prev-ind-r")) $("psv-prev-ind-r").style.color = bcfg.indicator_color || "#33ffcc";
    if ($("lbl-psv-notice-count")) $("lbl-psv-notice-count").style.color = bcfg.notice_font_color || "#ffffff";
    if ($("psv-prev-notice-new")) $("psv-prev-notice-new").style.setProperty("--psv-nglow", bcfg.notice_glow_color || "#33ffcc");
    if ($("psv-prev-lock-notify")) {
      $("psv-prev-lock-notify").style.background = bcfg.notify_bg_color || "#090812";
      $("psv-prev-lock-notify").style.borderColor = bcfg.notify_border_color || "#33ffcc";
      $("psv-prev-lock-notify").style.color = bcfg.notify_font_color || "#ffffff";
    }
    if ($("img-psv-notice-idle")) $("img-psv-notice-idle").src = buildPsvBubbleUrl(p.id, "notices.png", bcfg);
    if ($("img-psv-notice-new")) $("img-psv-notice-new").src = buildPsvBubbleUrl(p.id, "notice.png", bcfg);
    const baseU = buildPsvBubbleUrl(p.id, "basePage.png", bcfg);
    const curU = buildPsvBubbleUrl(p.id, "curPage.png", bcfg);
    if ($("img-psv-dot-base1")) $("img-psv-dot-base1").src = baseU;
    if ($("img-psv-dot-base2")) $("img-psv-dot-base2").src = baseU;
    if ($("img-psv-dot-cur")) $("img-psv-dot-cur").src = curU;
  }

  let psvBubRefreshTimer = null;
  function refreshPsvBubbleThumbs(immediate = false) {
    const p = state.current;
    if (!p) return;
    const bcfg = readPsvBubblesFromControls();
    updatePsvBubbleLiveStage(bcfg);
    const doUpdate = () => {
      document.querySelectorAll("#psv-special-bubbles [data-bub-img], #psv-app-bubbles-grid [data-bub-img]").forEach((img) => {
        img.src = buildPsvBubbleUrl(p.id, img.dataset.bubImg, bcfg);
      });
    };
    if (psvBubRefreshTimer) clearTimeout(psvBubRefreshTimer);
    if (immediate) doUpdate();
    else psvBubRefreshTimer = setTimeout(doUpdate, 140);
  }

  function openPsvBubbleSlotSheet(slot) {
    const p = state.current;
    if (!p) return;
    const bcfg = getPsvBubblesCfg(p);
    const hasCustom = !!(bcfg.custom_icons && bcfg.custom_icons[slot.file]);
    const hasVideo = !!p.source?.video_path;
    const defSec = numOr(p.theme_psv?.pages?.[0]?.start_sec, 15.0);
    const prevUrl = buildPsvBubbleUrl(p.id, slot.file, bcfg);
    const isNotice = slot.file === "notices.png" || slot.file === "notice.png";
    const isDot = slot.file === "basePage.png" || slot.file === "curPage.png";
    openSheet({
      icon: ICON_APP,
      title: `替换气泡：${slot.label}`,
      desc: isNotice
        ? "上传本地图或截视频帧，自动裁切并叠加上方配色。"
        : isDot
        ? "上传透明小图或截视频帧作翻页点。"
        : "上传本地图或截视频帧，自动适配圆形气泡。",
      html: `
        <div style="display:flex; align-items:center; gap:14px; margin-bottom:10px;">
          <img src="${prevUrl}" style="width:68px; height:68px; object-fit:cover; border-radius:${isDot ? "8px" : isNotice ? "10px 6px 10px 26px" : "50%"}; border:2px solid #8fa3bd; background:#141926;" />
          <div style="flex:1; display:flex; flex-direction:column; gap:6px;">
            <button type="button" class="aqua-btn aqua-btn-primary" id="sh-bub-upload">上传本地图片…</button>
            ${hasVideo ? `<div style="display:flex; gap:6px; align-items:center;">
              <input type="number" class="aqua-input" id="sh-bub-vsec" step="0.5" min="0" value="${defSec.toFixed(1)}" style="width:74px;" />
              <span style="font-size:11px; color:#555;">秒</span>
              <button type="button" class="aqua-btn aqua-btn-small" id="sh-bub-fromvid">从视频截此帧作气泡</button>
            </div>` : ""}
            ${hasCustom ? `<button type="button" class="aqua-btn aqua-btn-small" id="sh-bub-clear">恢复此气泡原图</button>` : ""}
          </div>
        </div>`,
      buttons: [{ label: "关闭", onClick: closeSheet }],
    });
    if ($("sh-bub-upload")) {
      $("sh-bub-upload").onclick = () => {
        state.pendingPsvBubbleFile = slot.file;
        closeSheet();
        if ($("inp-psv-bubble-file")) $("inp-psv-bubble-file").click();
      };
    }
    if ($("sh-bub-fromvid")) {
      $("sh-bub-fromvid").onclick = async () => {
        const sec = numOr($("sh-bub-vsec")?.value, defSec);
        closeSheet();
        try {
          const res = await api(`/api/projects/${encodeURIComponent(p.id)}/upload_psv_bubble`, {
            method: "POST",
            body: JSON.stringify({ name: slot.file, from_video_sec: sec }),
          });
          state.current = res.project;
          state.psvBubbleRev = (state.psvBubbleRev || 0) + 1;
          recordProjectHistory(state.current);
          renderPsvBubblesUI(state.current);
          setStatus(`已截取 ${sec.toFixed(1)}s 视频画面设为 ${slot.label}`);
        } catch (err) {
          setStatus(`截帧失败：${err.message}`);
        }
      };
    }
    if ($("sh-bub-clear")) {
      $("sh-bub-clear").onclick = async () => {
        closeSheet();
        try {
          const res = await api(`/api/projects/${encodeURIComponent(p.id)}/clear_psv_bubble`, {
            method: "POST",
            body: JSON.stringify({ name: slot.file }),
          });
          state.current = res.project;
          state.psvBubbleRev = (state.psvBubbleRev || 0) + 1;
          recordProjectHistory(state.current);
          renderPsvBubblesUI(state.current);
          setStatus(`已恢复 ${slot.label} 为原图`);
        } catch (err) {
          setStatus(`恢复失败：${err.message}`);
        }
      };
    }
  }

  function renderPsvBubblesUI(p) {
    if (!p || !$("group-psv-bubbles")) return;
    const b = getPsvBubblesCfg(p);
    if ($("sel-psv-bub-mode")) $("sel-psv-bub-mode").value = b.tint_mode || "hsv";
    if ($("sel-psv-bub-ring")) $("sel-psv-bub-ring").value = b.ring_style || "none";
    if ($("sel-psv-notice-shape")) $("sel-psv-notice-shape").value = b.notice_shape || "base";
    if ($("sel-psv-dot-shape")) $("sel-psv-dot-shape").value = b.page_dot_shape || "base";
    if ($("sld-psv-bub-hue")) $("sld-psv-bub-hue").value = String(Math.round(numOr(b.hue_shift, 0)));
    if ($("lbl-psv-bub-hue")) $("lbl-psv-bub-hue").textContent = `${Math.round(numOr(b.hue_shift, 0))}°`;
    if ($("sld-psv-bub-sat")) $("sld-psv-bub-sat").value = String(Math.round(numOr(b.saturation, 100)));
    if ($("lbl-psv-bub-sat")) $("lbl-psv-bub-sat").textContent = `${Math.round(numOr(b.saturation, 100))}%`;
    if ($("sld-psv-bub-bri")) $("sld-psv-bub-bri").value = String(Math.round(numOr(b.brightness, 100)));
    if ($("lbl-psv-bub-bri")) $("lbl-psv-bub-bri").textContent = `${Math.round(numOr(b.brightness, 100))}%`;
    const colorMap = [
      ["col-psv-tint", b.tint_color],
      ["col-psv-dark", b.tint_dark],
      ["col-psv-bar", b.bar_color],
      ["col-psv-ind", b.indicator_color],
      ["col-psv-nfont", b.notice_font_color],
      ["col-psv-nglow", b.notice_glow_color],
      ["col-psv-nbg", b.notify_bg_color],
      ["col-psv-nbd", b.notify_border_color],
      ["col-psv-nft", b.notify_font_color],
    ];
    colorMap.forEach(([id, val]) => {
      if ($(id) && val) $(id).value = val;
    });

    if ($("col-psv-g1")) $("col-psv-g1").value = b.grad_color1 || "#38b6ff";
    if ($("col-psv-g2")) $("col-psv-g2").value = b.grad_color2 || "#ff47c2";
    if ($("col-psv-g3")) $("col-psv-g3").value = b.grad_color3 || "#ffe066";
    if ($("chk-psv-gu3")) $("chk-psv-gu3").checked = !!b.grad_use3;
    if ($("sel-psv-gstyle")) $("sel-psv-gstyle").value = b.grad_style || "conic";
    const gAng = Math.round(numOr(b.grad_angle, 135));
    if ($("sld-psv-gangle")) $("sld-psv-gangle").value = String(gAng);
    if ($("lbl-psv-gangle")) $("lbl-psv-gangle").textContent = `${gAng}°`;

    updatePsvBubbleLiveStage(b);
    const cmap = b.custom_icons || {};

    const specBox = $("psv-special-bubbles");
    if (specBox) {
      specBox.innerHTML = "";
      PSV_SPECIAL_SLOTS.forEach((slot) => {
        const card = document.createElement("div");
        card.className = `psv-bub-card ${slot.cls || ""}`;
        card.dataset.bubFile = slot.file;
        card.innerHTML = `
          <img data-bub-img="${slot.file}" src="${buildPsvBubbleUrl(p.id, slot.file, b)}" alt="${slot.label}" />
          <div class="psv-bub-card-info">
            <div class="psv-bub-card-name">${slot.label}</div>
            <div class="psv-bub-card-sub">${slot.sub}</div>
          </div>
          ${cmap[slot.file] ? `<span class="psv-bub-custom-tag">自定</span>` : ""}`;
        card.onclick = () => openPsvBubbleSlotSheet(slot);
        specBox.appendChild(card);
      });
    }

    const appGrid = $("psv-app-bubbles-grid");
    if (appGrid) {
      appGrid.innerHTML = "";
      PSV_APP_SLOTS.forEach((slot) => {
        const tile = document.createElement("div");
        tile.className = "psv-app-bub-tile";
        tile.dataset.bubFile = slot.file;
        tile.title = `${slot.label} (${slot.file}) — 点击上传图片或视频截帧`;
        tile.innerHTML = `
          <img loading="lazy" data-bub-img="${slot.file}" src="${buildPsvBubbleUrl(p.id, slot.file, b)}" alt="${slot.label}" />
          <span>${slot.label}</span>
          ${cmap[slot.file] ? `<span class="psv-bub-custom-tag">自定</span>` : ""}`;
        tile.onclick = () => openPsvBubbleSlotSheet(slot);
        appGrid.appendChild(tile);
      });
    }
  }

  function updatePsvFluidityBar() {
    const res = $("sel-psv-res").value;
    const fps = Number($("sel-psv-fps").value || 6);
    const pages = (state.current?.theme_psv?.pages || []).length || 7;
    const pxFactor = res === "320x176" ? 0.43 : (res === "400x224" ? 0.68 : 1.0);
    const load = pxFactor * (fps / 6.0);
    let rating = "Silky（默认频率也稳）";
    let cls = "";
    let pct = 36;
    if (load > 1.15) {
      rating = "Heavy（需超频 444MHz+）";
      cls = "warn";
      pct = 86;
    } else if (load > 0.85) {
      rating = "HD（480×272 · 建议轻超频）";
      pct = 66;
    } else if (load > 0.52) {
      rating = "Balanced（清晰防卡顿甜点）";
      pct = 50;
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
      card.dataset.psvPageIdx = String(idx);
      const wantAnim = $("chk-psv-animate")?.checked !== false;
      const curFps = Number($("sel-psv-fps")?.value || fpsVal || 6);
      const curRes = $("sel-psv-res")?.value || p.theme_psv?.resolution || "480x272";
      const curDur = Math.max(0.8, Math.min(8.0, Math.round((endVal - startVal) * 10) / 10));
      const clipUrl = `/api/projects/${encodeURIComponent(p.id)}/clip_preview?start=${startVal.toFixed(1)}&dur=${curDur.toFixed(1)}&fps=${curFps}&res=${encodeURIComponent(curRes)}`;
      const imgSrc = (hasVideo && (pg.clip_dirty || !hasBuiltPsv))
        ? (wantAnim ? clipUrl : buildPsvFrameUrl(p.id, startVal))
        : hasBuiltPsv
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
            <input type="range" class="aqua-slider" data-in-sld min="0" max="${Math.max(1, dur - 0.8).toFixed(1)}" step="0.1" value="${startVal.toFixed(1)}" ${!hasVideo ? "disabled" : ""} />
            <input type="number" class="psv-num-box" data-in-num min="0" max="${dur}" step="0.1" value="${startVal.toFixed(1)}" ${!hasVideo ? "disabled" : ""} />
          </div>
          <div class="psv-inout-row">
            <span class="io-lbl" title="此页循环片段长度（0.8s ~ 8.0s）">时长</span>
            <input type="range" class="aqua-slider" data-dur-sld min="0.8" max="${Math.min(8.0, Math.max(0.8, dur - startVal)).toFixed(1)}" step="0.1" value="${curDur.toFixed(1)}" ${!hasVideo ? "disabled" : ""} />
            <input type="number" class="psv-num-box" data-dur-num min="0.8" max="8.0" step="0.1" value="${curDur.toFixed(1)}" ${!hasVideo ? "disabled" : ""} />
          </div>
          <div class="psv-card-foot">
            <span>范围 <strong data-range-txt>${startVal.toFixed(1)}s → ${endVal.toFixed(1)}s</strong></span>
            <button class="aqua-btn aqua-btn-small" data-preview-clip ${!hasVideo ? "disabled" : ""}>试播此段</button>
          </div>
        </div>`;

      card.querySelector('[data-mv="-1"]').onclick = async () => {
        [pages[idx - 1], pages[idx]] = [pages[idx], pages[idx - 1]];
        pages.forEach((x, i) => { x.page = i + 1; x.clip_dirty = true; });
        await persistCurrent();
        renderPsvPages(p, dur);
      };
      card.querySelector('[data-mv="1"]').onclick = async () => {
        [pages[idx + 1], pages[idx]] = [pages[idx], pages[idx + 1]];
        pages.forEach((x, i) => { x.page = i + 1; x.clip_dirty = true; });
        await persistCurrent();
        renderPsvPages(p, dur);
      };
      card.querySelector('[data-del="1"]').onclick = async () => {
        pages.splice(idx, 1);
        pages.forEach((x, i) => { x.page = i + 1; x.clip_dirty = true; });
        await persistCurrent();
        renderPsvPages(p, dur);
        updatePsvFluidityBar();
      };

      const inSld = card.querySelector("[data-in-sld]");
      const inNum = card.querySelector("[data-in-num]");
      const durSld = card.querySelector("[data-dur-sld]");
      const durNum = card.querySelector("[data-dur-num]");
      attachScrubbyControl(inNum, inSld, { pxPerStep: 5 });
      attachScrubbyControl(durNum, durSld, { pxPerStep: 6 });
      const rangeTxt = card.querySelector("[data-range-txt]");
      const metaLbl = card.querySelector("[data-meta-lbl]");
      const prevBtn = card.querySelector("[data-preview-clip]");
      const img = card.querySelector("img");
      const scrubPage = createLiveScrubber(() => img);
      let clipReqGen = 0;

      function playClipLoop() {
        if (!img || !hasVideo) return;
        const myGen = ++clipReqGen;
        const s = Number(inNum.value);
        const dSec = Math.max(0.8, Math.min(8.0, Number(durNum.value || defaultDur)));
        const fpsNow = Number($("sel-psv-fps").value || 6);
        const resNow = $("sel-psv-res").value || "480x272";
        prevBtn.textContent = "生成动图…";
        prevBtn.disabled = true;
        const url = `/api/projects/${encodeURIComponent(p.id)}/clip_preview?start=${s.toFixed(1)}&dur=${dSec.toFixed(1)}&fps=${fpsNow}&res=${encodeURIComponent(resNow)}`;
        const loader = new Image();
        loader.onload = () => {
          if (myGen !== clipReqGen) return;
          img.src = url;
          prevBtn.textContent = "重播此段";
          prevBtn.disabled = false;
        };
        loader.onerror = () => {
          if (myGen !== clipReqGen) return;
          prevBtn.textContent = "试播此段";
          prevBtn.disabled = false;
        };
        loader.src = url;
      }

      function syncIO(newIn, newDur, previewEnd, immediate, save) {
        const s = Math.max(0, Math.min(dur - 0.8, Math.round(newIn * 10) / 10));
        const maxDur = Math.min(8.0, Math.max(0.8, Math.round((dur - s) * 10) / 10));
        const dSec = Math.max(0.8, Math.min(maxDur, Math.round(newDur * 10) / 10));
        const e = Math.round((s + dSec) * 10) / 10;
        const fCnt = Math.max(6, Math.round(dSec * Number($("sel-psv-fps").value || fpsVal)));
        inSld.value = s.toFixed(1);
        inNum.value = s.toFixed(1);
        durSld.max = maxDur.toFixed(1);
        durSld.value = dSec.toFixed(1);
        durNum.max = maxDur.toFixed(1);
        durNum.value = dSec.toFixed(1);
        rangeTxt.textContent = `${s.toFixed(1)}s → ${e.toFixed(1)}s`;
        metaLbl.textContent = `${dSec.toFixed(1)}s · ${fCnt}f`;
        pg.start_sec = s;
        pg.end_sec = e;
        pg.duration_sec = dSec;
        pg.clip_dirty = true;
        // Cancel any previous in-flight animated loop while scrubbing
        clipReqGen += 1;
        if (img && hasVideo) {
          scrubPage(buildPsvFrameUrl(p.id, previewEnd ? e : s), immediate);
        }
        if (save) {
          persistCurrent();
          if ($("chk-psv-animate")?.checked !== false && hasVideo) {
            playClipLoop();
          }
        }
      }

      // Moving In sets start time on full-video scale [0..dur], keeping clip duration unchanged
      const getKeepDur = () => Math.max(0.8, Math.min(8.0, Number(durNum.value || pg.duration_sec || defaultDur)));
      inSld.oninput = () => syncIO(Number(inSld.value), getKeepDur(), false, false, false);
      inSld.onchange = () => syncIO(Number(inSld.value), getKeepDur(), false, true, true);
      inNum.onchange = () => syncIO(Number(inNum.value), getKeepDur(), false, true, true);

      // Moving Duration adjusts loop length cleanly on [0.8s..8.0s] scale & previews exact end frame!
      durSld.oninput = () => syncIO(Number(inNum.value), Number(durSld.value), true, false, false);
      durSld.onchange = () => syncIO(Number(inNum.value), Number(durSld.value), true, true, true);
      durNum.onchange = () => syncIO(Number(inNum.value), Number(durNum.value), true, true, true);

      // Live animated loop preview of exact [In -> Out] clip before full build!
      prevBtn.onclick = () => playClipLoop();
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
    p.provider = $("inp-provider").value.trim() || "Shadow Cube";
    if ($("inp-folder")) p.folder = $("inp-folder").value.trim();
    p.source.youtube_url = $("inp-yt-url").value.trim();
    p.source.source_url = p.source.youtube_url;
    p.source.cookies_browser = $("sel-cookies-browser").value;
    p.source.video_path = $("inp-video-path").value.trim();
    p.source.audio_path = $("inp-audio-path").value.trim();

    p.theme_3ds.enabled = $("chk-3ds-enabled").checked;
    p.theme_3ds.zip_name = $("inp-3ds-zipname").value.trim() || `${p.id}.zip`;
    p.theme_3ds.mode = $("sel-3ds-mode").value;
    p.theme_3ds.hinge_gap_px = numOr($("sld-3ds-hinge").value, 66);
    p.theme_3ds.top_pan_style = $("sel-3ds-pan-style")?.value || "triptych";
    p.theme_3ds.top_pan_times = [
      numOr($("sld-3ds-pan-0")?.value, numOr($("sld-3ds-top").value, 15)),
      numOr($("sld-3ds-pan-1")?.value, 37),
      numOr($("sld-3ds-pan-2")?.value, 59),
    ];
    p.theme_3ds.top_time_sec = p.theme_3ds.mode === "slowscroll" && p.theme_3ds.top_pan_style === "triptych"
      ? p.theme_3ds.top_pan_times[0]
      : numOr($("sld-3ds-top").value, 15);
    p.theme_3ds.bottom_mode = $("sel-3ds-bot-mode")?.value || "single";
    p.theme_3ds.bottom_page_times = [
      numOr($("sld-3ds-bot-0")?.value, numOr($("sld-3ds-bot").value, 45)),
      numOr($("sld-3ds-bot-1")?.value, 67),
      numOr($("sld-3ds-bot-2")?.value, 89),
    ];
    p.theme_3ds.bottom_time_sec = p.theme_3ds.bottom_mode !== "single"
      ? p.theme_3ds.bottom_page_times[0]
      : numOr($("sld-3ds-bot").value, 45);
    p.theme_3ds.top_offset_x = numOr(state.xy3ds.top.ox, 0);
    p.theme_3ds.top_offset_y = numOr(state.xy3ds.top.oy, 0);
    p.theme_3ds.top_zoom = numOr(state.xy3ds.top.zoom, 1.0);
    p.theme_3ds.bottom_offset_x = numOr(state.xy3ds.bot.ox, 0);
    p.theme_3ds.bottom_offset_y = numOr(state.xy3ds.bot.oy, 0);
    p.theme_3ds.bottom_zoom = numOr(state.xy3ds.bot.zoom, 1.0);
    p.theme_3ds.portrait_scroll_mode = $("sel-3ds-portrait-scroll")?.value || "slowscroll";
    if (p.theme_3ds.mode === "portrait_hinge") {
      saveActivePortraitPageFromControls();
      const p0 = (p.theme_3ds.portrait_pages || [])[0];
      if (p0) {
        p.theme_3ds.top_time_sec = numOr(p0.time_sec, 15);
        p.theme_3ds.top_offset_x = numOr(p0.offset_x, 0);
        p.theme_3ds.top_offset_y = numOr(p0.offset_y, 0);
        p.theme_3ds.top_zoom = numOr(p0.zoom, 1.0);
      }
    }
    p.theme_3ds.top_crop_subtitle = $("chk-3ds-top-sub").checked;
    p.theme_3ds.bottom_crop_subtitle = $("chk-3ds-bot-sub").checked;
    p.theme_3ds.bgm_enabled = $("chk-3ds-bgm").checked;
    p.theme_3ds.reuse_existing_bgm = $("chk-3ds-reuse-bgm").checked;
    p.theme_3ds.bgm_start_sec = numOr($("sld-3ds-bgm-start")?.value, 0);
    p.theme_3ds.bgm_max_sec = numOr($("sld-3ds-bgm-max").value, 170);
    p.theme_3ds.bgm_gain_db = numOr($("sld-3ds-bgm-gain").value, -1.5);

    p.theme_psv.enabled = $("chk-psv-enabled").checked;
    p.theme_psv.reuse_existing_bgm = $("chk-psv-reuse-bgm").checked;
    p.theme_psv.theme_id = $("inp-psv-tid").value.trim() || `${p.id}_vta`;
    p.theme_psv.resolution = $("sel-psv-res").value;
    p.theme_psv.fps = numOr($("sel-psv-fps").value, 6);
    p.theme_psv.clip_frames = numOr($("inp-psv-frames").value, 21);
    p.theme_psv.bgm_gain_db = numOr($("sld-psv-gain").value, -6.0);
    p.theme_psv.scroll_effect = $("sel-psv-scroll-fx")?.value || "stock";
    p.theme_psv.scroll_ease = $("sel-psv-scroll-ease")?.value || "out";
    p.theme_psv.scroll_intensity = numOr($("sld-psv-scroll-intensity")?.value, 1.0);
    p.theme_psv.motion_depth = $("sel-psv-motion")?.value || "off";
    p.theme_psv.icon_layout = $("sel-psv-icon-layout")?.value || "grid";
    p.theme_psv.app_page_effect = $("sel-psv-app-fx")?.value || "stock";
    p.theme_psv.bubbles = readPsvBubblesFromControls();
  }

  async function persistCurrent(mark3dsDirty = false) {
    if (!state.current) return;
    collectFormIntoCurrent();
    if (mark3dsDirty) state.current.theme_3ds.preview_dirty = true;
    const data = await api(`/api/projects/${encodeURIComponent(state.current.id)}`, {
      method: "PUT",
      body: JSON.stringify(state.current),
    });
    state.current = data.project;
    const idx = state.projects.findIndex((x) => x.id === state.current.id);
    if (idx >= 0) state.projects[idx] = state.current;
    recordProjectHistory(state.current);
    renderDrawer();
  }

  // --- Console Fleet ---
  async function loadConsoles() {
    const data = await api("/api/consoles");
    state.consoles = data.consoles || [];
    renderFleet();
    render3dsShellDropdown();
    apply3dsShellTheme(state.shellId);
  }

  async function saveConsolesFleet() {
    await api("/api/consoles", { method: "POST", body: JSON.stringify({ consoles: state.consoles }) });
    render3dsShellDropdown();
    setStatus("掌机舰队配置已保存（实机配色 ★ 已同步）");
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
      const shellCell =
        c.platform === "3ds"
          ? `<select class="aqua-select" data-c-shell style="width:146px; height:20px; font-size:10.5px; padding-right:20px;">
              <option value="">未指定</option>
              ${SHELL_3DS_PRESETS.map((p) => `<option value="${p.id}" ${c.shell_color === p.id ? "selected" : ""}>${escapeHtml(p.name)}</option>`).join("")}
            </select>`
          : `<span style="color:#666; font-size:11px;">PS Vita</span>`;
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
        <td>${shellCell}</td>
        <td style="white-space:nowrap;">
          <input class="aqua-input" data-c-host style="width:118px; height:20px; font-family:var(--aqua-mono); font-size:11.5px;" value="${escapeHtml(c.host)}" /> :
          <input type="number" class="aqua-input" data-c-port style="width:54px; height:20px; font-family:var(--aqua-mono); font-size:11.5px;" value="${c.port}" />
        </td>
        <td>${statusHtml}</td>
        <td>${detailHtml}</td>
        <td><button class="aqua-btn aqua-btn-small" data-c-del style="min-width:26px; padding:0 5px;" title="移除此设备">×</button></td>`;
      tr.querySelector("[data-c-en]").onchange = (e) => { c.enabled = e.target.checked; saveConsolesFleet(); };
      tr.querySelector("[data-c-name]").onchange = (e) => { c.name = e.target.value.trim() || c.id; saveConsolesFleet(); };
      const csh = tr.querySelector("[data-c-shell]");
      if (csh) {
        csh.onchange = (e) => {
          c.shell_color = e.target.value;
          if (c.shell_color && Array.isArray(state.favoriteShells) && !state.favoriteShells.includes(c.shell_color)) {
            saveFavoriteShells([...state.favoriteShells, c.shell_color]);
          }
          saveConsolesFleet();
        };
      }
      tr.querySelector("[data-c-plat]").onchange = (e) => {
        c.platform = e.target.value;
        if (c.platform === "psv" && Number(c.port) === 5000) c.port = 1337;
        if (c.platform === "3ds" && Number(c.port) === 1337) c.port = 5000;
        saveConsolesFleet();
        renderFleet();
      };
      tr.querySelector("[data-c-host]").onchange = (e) => { c.host = e.target.value.trim(); saveConsolesFleet(); };
      tr.querySelector("[data-c-port]").onchange = (e) => { c.port = Number(e.target.value || (c.platform === "psv" ? 1337 : 5000)); saveConsolesFleet(); };
      tr.querySelector("[data-c-del]").onclick = () => {
        openSheet({
          icon: ICON_CAUTION,
          title: `移除掌机「${c.name || c.id}」？`,
          desc: `仅移除 ${c.host}:${c.port} 的连接记录，不改动掌机文件。`,
          buttons: [
            { label: "取消", onClick: closeSheet },
            {
              label: "确认移除",
              primary: true,
              onClick: async () => {
                closeSheet();
                const realIdx = state.consoles.indexOf(c);
                if (realIdx >= 0) state.consoles.splice(realIdx, 1);
                await saveConsolesFleet();
                renderFleet();
              },
            },
          ],
        });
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
    let mode = "single";
    const curFolder = (state.folderFilter && !state.folderFilter.startsWith("__"))
      ? state.folderFilter
      : (state.current?.folder || "");
    const folderOpts = allFolderNames().map((f) => `<option value="${escapeHtml(f)}"></option>`).join("");
    openSheet({
      icon: ICON_APP,
      title: "新建主题",
      desc: "可单个创建，或批量粘贴多条 YouTube / B站链接。",
      html: `
        <div class="sheet-mode-bar">
          <button type="button" class="aqua-btn aqua-btn-small aqua-btn-primary" id="sh-mode-single">单个创建</button>
          <button type="button" class="aqua-btn aqua-btn-small" id="sh-mode-batch">批量模式（多条链接）</button>
        </div>
        <div class="form-row">
          <label style="width:86px;">归入文件夹：</label>
          <input class="aqua-input flex-1" id="sh-folder" list="sh-folder-list" value="${escapeHtml(curFolder)}" placeholder="选已有文件夹或键入新文件夹名（可留空）" />
          <datalist id="sh-folder-list">${folderOpts}</datalist>
        </div>
        <div id="sh-pane-single">
          <div class="form-row"><label style="width:86px;">主题标题：</label><input class="aqua-input flex-1" id="sh-title" placeholder="例如：24_ZUTOMAYO_StudyMe（留空自动抓标题）" /></div>
          <div class="form-row"><label style="width:86px;">视频链接：</label><input class="aqua-input flex-1" id="sh-yt" placeholder="https://www.bilibili.com/video/BV... 或 youtu.be/..." /></div>
          <div class="form-row"><label style="width:86px;">或本地 MP4：</label><input class="aqua-input flex-1" id="sh-vid" placeholder="/Users/..." /></div>
        </div>
        <div id="sh-pane-batch" style="display:none;">
          <textarea class="aqua-textarea" id="sh-batch-urls" placeholder="每行一条链接（也支持空格分隔或「标题 | 链接」格式）：&#10;https://youtu.be/...&#10;BV1xx411c7mD&#10;夜游新曲 | https://b23.tv/..."></textarea>
          <div style="display:flex; gap:14px; margin-top:8px; font-size:11.5px; flex-wrap:wrap;">
            <label style="display:flex; align-items:center; gap:4px; cursor:pointer;"><input type="checkbox" id="sh-batch-ingest" checked /> 创建后自动拉流抽帧并选帧</label>
            <label style="display:flex; align-items:center; gap:4px; cursor:pointer;"><input type="checkbox" id="sh-batch-build" /> 顺便自动构建 3DS + PSV 成品</label>
          </div>
        </div>`,
      buttons: [
        { label: "取消", onClick: closeSheet },
        {
          label: "创建项目",
          primary: true,
          onClick: async () => {
            const folder = ($("sh-folder")?.value || "").trim();
            if (mode === "single") {
              const title = $("sh-title").value.trim() || `theme_${Date.now()}`;
              const yt = $("sh-yt").value.trim();
              const vid = $("sh-vid").value.trim();
              closeSheet();
              const res = await api("/api/projects", {
                method: "POST",
                body: JSON.stringify({ title, youtube_url: yt, video_path: vid, folder }),
              });
              await refreshProjects(res.project.id);
              switchTab("ingest");
              setStatus(`已创建项目 ${res.project.id}${folder ? `（文件夹：${folder}）` : ""}`);
              return;
            }
            // Batch mode parser: supports newline, space-separated URLs, or "Title | URL"
            const rawText = ($("sh-batch-urls")?.value || "").trim();
            const items = [];
            rawText.split(/\r?\n/).forEach((line) => {
              const s = line.trim();
              if (!s) return;
              if (s.includes("|")) {
                const [tPart, uPart] = s.split("|", 2).map((x) => x.trim());
                if (uPart) {
                  const isPath = uPart.startsWith("/") || /^[A-Za-z]:[\\/]/.test(uPart);
                  items.push(isPath ? { title: tPart, video_path: uPart } : { title: tPart, url: uPart });
                }
                return;
              }
              // Allow multiple space-separated links on a single line (just like pasting from chat!)
              const tokens = s.split(/\s+/).filter(Boolean);
              const urlTokens = tokens.filter((tk) => /^https?:\/\//i.test(tk) || /^BV[0-9A-Za-z]{8,}/i.test(tk) || /^b23\.tv\//i.test(tk));
              if (urlTokens.length > 1) {
                urlTokens.forEach((u) => items.push({ title: "", url: u }));
              } else {
                const isPath = s.startsWith("/") || /^[A-Za-z]:[\\/]/.test(s);
                items.push(isPath ? { title: "", video_path: s } : { title: "", url: s });
              }
            });
            if (!items.length) {
              setStatus("批量列表为空，请粘贴至少一条链接或本地视频路径");
              return;
            }
            const autoIngest = !!$("sh-batch-ingest")?.checked;
            const autoBuild = !!$("sh-batch-build")?.checked;
            closeSheet();
            const res = await api("/api/projects/batch", {
              method: "POST",
              body: JSON.stringify({ items, folder, auto_ingest: autoIngest, auto_build: autoBuild }),
            });
            await refreshProjects(res.projects?.[0]?.id || null);
            if (res.job_id) {
              switchTab("fleet");
              setStatus(`批量已建 ${res.count} 个项目，后台自动拉流队列执行中…`);
              watchJob(res.job_id, async () => {
                await refreshProjects(res.projects?.[0]?.id || null);
              });
            } else {
              setStatus(`批量已创建 ${res.count} 个项目${folder ? `（归入：${folder}）` : ""}`);
            }
          },
        },
      ],
    });
    const setMode = (m) => {
      mode = m;
      if ($("sh-mode-single")) $("sh-mode-single").classList.toggle("aqua-btn-primary", m === "single");
      if ($("sh-mode-batch")) $("sh-mode-batch").classList.toggle("aqua-btn-primary", m === "batch");
      if ($("sh-pane-single")) $("sh-pane-single").style.display = m === "single" ? "block" : "none";
      if ($("sh-pane-batch")) $("sh-pane-batch").style.display = m === "batch" ? "block" : "none";
      const submitBtn = document.querySelector("#sheet-footer .aqua-btn-primary");
      if (submitBtn) submitBtn.textContent = m === "batch" ? "批量创建并启动" : "创建项目";
    };
    if ($("sh-mode-single")) $("sh-mode-single").onclick = () => setMode("single");
    if ($("sh-mode-batch")) $("sh-mode-batch").onclick = () => setMode("batch");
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
      title: `${appDisplayName()} v${state.status?.version || "1.2.1"} — 关于与第三方开源声明`,
      desc: `${appDisplayName()} 为 100% 本地运行的 3DS & PS Vita 主题与动态壁纸工作站。所有外部编解码器与下载工具均以独立子进程调用，以下为第三方项目致谢：`,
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

  function promptDeployBatch(projectIds, labelText) {
    if (!projectIds || !projectIds.length) return;
    const selected = state.consoles.filter((c) => c.enabled);
    if (!selected.length) {
      openSheet({
        icon: ICON_CAUTION,
        title: "尚未勾选目标掌机",
        desc: "请先在「多机推送」勾选至少一台掌机。",
        buttons: [{ label: "去勾选", primary: true, onClick: () => { closeSheet(); switchTab("fleet"); } }],
      });
      return;
    }
    const touchesPsv = selected.some((c) => c.platform === "psv") && $("chk-deploy-appdb").checked;
    const names = selected.map((c) => c.name).join("、");
    const forceNow = !!$("chk-deploy-force")?.checked;
    const modeNote = forceNow ? "将强制覆盖全部文件。" : "默认增量同步，跳过未改动大文件。";
    openSheet({
      icon: ICON_CAUTION,
      title: `推送 ${labelText} 至 ${selected.length} 台掌机？`,
      desc: `目标：${names}。${modeNote}${touchesPsv ? " PSV 完成后自动注册主题。" : ""}`,
      buttons: [
        { label: "取消", onClick: closeSheet },
        {
          label: `确认推送 (${projectIds.length} 套)`,
          primary: true,
          onClick: async () => {
            closeSheet();
            switchTab("fleet");
            const res = await api("/api/deploy", {
              method: "POST",
              body: JSON.stringify({
                project_ids: projectIds,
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

  function promptDeployCurrent() {
    if (!state.current) return;
    promptDeployBatch([state.current.id], `「${state.current.title || state.current.id}」`);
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
    if ($("btn-toggle-drawer-dot")) $("btn-toggle-drawer-dot").onclick = toggleDrawer;
    if ($("btn-toggle-toolbar")) {
      $("btn-toggle-toolbar").onclick = () => {
        const tb = $("aqua-toolbar");
        tb.style.display = tb.style.display === "none" ? "flex" : "none";
      };
    }
    if ($("tb-refresh")) $("tb-refresh").onclick = () => refreshProjects();
    if ($("btn-refresh-all-dot")) $("btn-refresh-all-dot").onclick = () => refreshProjects();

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
        title: `删除项目「${title}」？`,
        desc: "仅删除工作站配置与缓存，不动原视频与掌机文件。",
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
    if ($("btn-menu-new")) $("btn-menu-new").onclick = openNewThemeSheet;

    const doImport = () => {
      openSheet({
        icon: ICON_APP,
        title: "导入本地主题",
        desc: "输入本地主题目录路径（留空扫描默认导入目录）。",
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
    if ($("btn-menu-import")) $("btn-menu-import").onclick = doImport;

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

    // Global keyboard UX: Esc closes open Aqua Sheet or Context Menu; Cmd/Ctrl+Z Undo, Cmd+Shift+Z / Ctrl+Y Redo, Cmd/Ctrl+S Save
    function closeCtxMenu() {
      const m = $("aqua-ctx-menu");
      if (m) m.classList.remove("open");
    }

    function openCtxMenu(x, y, title, items) {
      const m = $("aqua-ctx-menu");
      if (!m) return;
      m.innerHTML = "";
      if (title) {
        const hdr = document.createElement("div");
        hdr.className = "aqua-ctx-title";
        hdr.textContent = title;
        m.appendChild(hdr);
      }
      items.forEach((it) => {
        if (it === "---") {
          const sep = document.createElement("div");
          sep.className = "aqua-ctx-sep";
          m.appendChild(sep);
          return;
        }
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "aqua-ctx-item" + (it.danger ? " danger" : "");
        btn.disabled = !!it.disabled;
        btn.innerHTML = `<span>${escapeHtml(it.label)}</span>${it.hint ? `<span class="aqua-ctx-hint">${escapeHtml(it.hint)}</span>` : ""}`;
        btn.onclick = () => {
          closeCtxMenu();
          if (it.onClick) it.onClick();
        };
        m.appendChild(btn);
      });
      m.classList.add("open");
      const mw = m.offsetWidth || 190;
      const mh = m.offsetHeight || 160;
      const left = Math.max(8, Math.min(window.innerWidth - mw - 8, x));
      const top = Math.max(8, Math.min(window.innerHeight - mh - 8, y));
      m.style.left = `${left}px`;
      m.style.top = `${top}px`;
    }

    document.addEventListener("click", closeCtxMenu);
    document.addEventListener("scroll", closeCtxMenu, true);
    window.addEventListener("resize", closeCtxMenu);

    // Replace WKWebView's bare "Reload" right-click with rich Aqua Context Menus for cards, bubbles, projects & workspace!
    document.addEventListener("contextmenu", (e) => {
      const tag = (e.target?.tagName || "").toUpperCase();
      if (tag === "INPUT" || tag === "TEXTAREA") {
        const tp = (e.target.type || "text").toLowerCase();
        if (["text", "url", "search", "number", "email", "password"].includes(tp)) return; // keep native copy/paste inside text fields
      }
      e.preventDefault();

      // 1. PSV Page Card
      const psvCard = e.target.closest(".psv-page-card");
      if (psvCard && state.current) {
        const idx = Number(psvCard.dataset.psvPageIdx || 0);
        const pages = state.current.theme_psv?.pages || [];
        const pg = pages[idx];
        const hasVideo = !!state.current.source?.video_path;
        const dur = Math.max(30, state.current.source?.duration_sec || 240);
        if (pg) {
          openCtxMenu(e.clientX, e.clientY, `PSV Page ${idx + 1} (${numOr(pg.start_sec, 0).toFixed(1)}s)`, [
            { label: "试播 / 重播此段动图", disabled: !hasVideo, onClick: () => psvCard.querySelector("[data-preview-clip]")?.click() },
            { label: "复制此页到后面", onClick: async () => {
              const copy = { ...pg, page: idx + 2, clip_dirty: true };
              pages.splice(idx + 1, 0, copy);
              pages.forEach((x, i) => { x.page = i + 1; x.clip_dirty = true; });
              await persistCurrent();
              renderPsvPages(state.current, dur);
              updatePsvFluidityBar();
              setStatus(`已复制 Page ${idx + 1}`);
            }},
            "---",
            { label: "左移一页", hint: "←", disabled: idx === 0, onClick: () => psvCard.querySelector('[data-mv="-1"]')?.click() },
            { label: "右移一页", hint: "→", disabled: idx >= pages.length - 1, onClick: () => psvCard.querySelector('[data-mv="1"]')?.click() },
            "---",
            { label: "用此页入点作新消息气泡 (notice.png)", disabled: !hasVideo, onClick: async () => {
              const res = await api(`/api/projects/${encodeURIComponent(state.current.id)}/upload_psv_bubble`, {
                method: "POST",
                body: JSON.stringify({ name: "notice.png", from_video_sec: numOr(pg.start_sec, 15) }),
              });
              state.current = res.project;
              state.psvBubbleRev = (state.psvBubbleRev || 0) + 1;
              recordProjectHistory(state.current);
              renderPsvBubblesUI(state.current);
              setStatus(`已截 Page ${idx + 1} 入点设为新消息气泡`);
            }},
            "---",
            { label: "删除此页", danger: true, disabled: pages.length <= 1, onClick: () => psvCard.querySelector('[data-del="1"]')?.click() },
          ]);
          return;
        }
      }

      // 2. PSV System Bubble / Notification Bubble Card
      const bubEl = e.target.closest("[data-bub-file], [data-bub-slot]");
      if (bubEl && state.current) {
        const fname = bubEl.dataset.bubFile || bubEl.dataset.bubSlot;
        const slot = [...PSV_SPECIAL_SLOTS, ...PSV_APP_SLOTS].find((x) => x.file === fname) || { file: fname, label: fname, sub: "" };
        const hasCustom = !!((state.current.theme_psv?.bubbles?.custom_icons || {})[fname]);
        const hasVideo = !!state.current.source?.video_path;
        openCtxMenu(e.clientX, e.clientY, `${slot.label} (${fname})`, [
          { label: "上传本地图片替换…", onClick: () => {
            state.pendingPsvBubbleFile = fname;
            if ($("inp-psv-bubble-file")) $("inp-psv-bubble-file").click();
          }},
          { label: "从视频截帧作气泡…", disabled: !hasVideo, onClick: () => openPsvBubbleSlotSheet(slot) },
          "---",
          { label: "恢复此气泡原图", disabled: !hasCustom, danger: true, onClick: async () => {
            const res = await api(`/api/projects/${encodeURIComponent(state.current.id)}/clear_psv_bubble`, {
              method: "POST",
              body: JSON.stringify({ name: fname }),
            });
            state.current = res.project;
            state.psvBubbleRev = (state.psvBubbleRev || 0) + 1;
            recordProjectHistory(state.current);
            renderPsvBubblesUI(state.current);
            setStatus(`已恢复 ${slot.label} 为原图`);
          }},
        ]);
        return;
      }

      // 3. 3DS Portrait Hinge Multi-Page Card
      const pCard = e.target.closest(".portrait-page-card");
      if (pCard && state.current) {
        const pi = Number(pCard.dataset.portraitIdx || 0);
        const pages = ensurePortraitPages(state.current);
        openCtxMenu(e.clientX, e.clientY, `跨转轴 第 ${pi + 1} 页`, [
          { label: "切换到此页编辑", onClick: () => selectPortraitPage(pi) },
          { label: "为此页导入完整长图…", onClick: () => {
            selectPortraitPage(pi);
            if ($("inp-3ds-portrait-file")) $("inp-3ds-portrait-file").click();
          }},
          { label: "智能识别避开转轴", onClick: () => {
            selectPortraitPage(pi);
            $("btn-3ds-auto-frame")?.click();
          }},
          "---",
          { label: "删除此页", danger: true, disabled: pages.length <= 1, onClick: () => pCard.querySelector("[data-pdel]")?.click() },
        ]);
        return;
      }

      // 4. Drawer Theme Item
      const drItem = e.target.closest(".drawer-item");
      if (drItem && drItem.dataset.pid) {
        const pid = drItem.dataset.pid;
        const proj = state.projects.find((x) => x.id === pid);
        const title = proj?.title || pid;
        openCtxMenu(e.clientX, e.clientY, title, [
          { label: "打开编辑", onClick: () => selectProject(pid) },
          { label: "构建 3DS + PSV", onClick: async () => { await selectProject(pid); runBuild("both"); } },
          { label: "强制安检", onClick: async () => { await selectProject(pid); runValidate(); } },
          { label: "推送此主题至掌机…", onClick: () => promptDeployBatch([pid], `「${title}」`) },
          "---",
          { label: "归入新建/已有文件夹…", onClick: async () => { await selectProject(pid); openNewFolderSheet(); } },
          { label: "移出文件夹（未分类）", disabled: !(proj?.folder), onClick: () => moveProjectToFolder(pid, "") },
          "---",
          { label: "删除此项目…", danger: true, onClick: async () => { await selectProject(pid); $("btn-drawer-del")?.click(); } },
        ]);
        return;
      }

      // 5. General Workbench Context Menu
      const h = getProjectHistory(state.currentId);
      openCtxMenu(e.clientX, e.clientY, appDisplayName(), [
        { label: "撤销上一步", hint: "⌘Z", disabled: !(h && h.past.length), onClick: () => undoProject() },
        { label: "重做", hint: "⇧⌘Z", disabled: !(h && h.future.length), onClick: () => redoProject() },
        { label: "保存项目配置", hint: "⌘S", disabled: !state.current, onClick: () => window.__htsShortcut("save") },
        "---",
        { label: "刷新主题库", onClick: () => refreshProjects() },
      ]);
    });

    // Click outside Aqua Sheet backdrop closes modal cleanly
    if ($("sheet-backdrop")) {
      $("sheet-backdrop").addEventListener("mousedown", (e) => {
        if (e.target === $("sheet-backdrop")) closeSheet();
      });
    }

    document.addEventListener("keydown", (e) => {
      const sheetOpen = $("sheet-backdrop")?.classList.contains("open");
      if (e.key === "Escape") {
        closeCtxMenu();
        if (sheetOpen) {
          closeSheet();
          return;
        }
        if (document.activeElement === $("drawer-search") && $("drawer-search").value) {
          $("drawer-search").value = "";
          if ($("btn-drawer-search-clear")) $("btn-drawer-search-clear").classList.remove("visible");
          renderDrawer();
          return;
        }
        return;
      }
      if (sheetOpen && e.key === "Enter" && !e.shiftKey && !e.isComposing) {
        const tag = (document.activeElement?.tagName || "").toUpperCase();
        if (tag !== "TEXTAREA" && tag !== "BUTTON" && activeSheetPrimaryAction) {
          e.preventDefault();
          activeSheetPrimaryAction();
        }
        return;
      }
      if ((e.metaKey || e.ctrlKey) && !e.altKey) {
        const k = (e.key || "").toLowerCase();
        const ae = document.activeElement;
        const aeTag = (ae?.tagName || "").toUpperCase();
        const aeType = (ae?.type || "text").toLowerCase();
        const inTextEditor = !!ae?.isContentEditable
          || aeTag === "TEXTAREA"
          || (aeTag === "INPUT" && ["text", "url", "search", "number", "email", "password"].includes(aeType));
        if (k === "z") {
          // Never hijack native text undo/redo inside text fields or modal sheets!
          if (inTextEditor || sheetOpen) return;
          e.preventDefault();
          window.__htsShortcut(e.shiftKey ? "redo" : "undo");
        } else if (k === "y" && e.ctrlKey && !e.metaKey) {
          if (inTextEditor || sheetOpen) return;
          e.preventDefault();
          window.__htsShortcut("redo");
        } else if (k === "s") {
          e.preventDefault();
          window.__htsShortcut("save");
        }
      }
    });

    if ($("tb-undo")) $("tb-undo").onclick = () => undoProject();
    if ($("tb-redo")) $("tb-redo").onclick = () => redoProject();
    $("tb-save").onclick = async () => { await persistCurrent(); setStatus("项目配置已保存至 project.json"); };
    $("btn-save-meta").onclick = async () => { await persistCurrent(); setStatus("主题信息已保存"); };
    $("tb-validate").onclick = runValidate;
    $("btn-validate-3ds").onclick = runValidate;
    $("tb-build").onclick = () => runBuild("both");
    if ($("btn-menu-build")) $("btn-menu-build").onclick = () => runBuild("both");
    $("btn-build-3ds").onclick = () => runBuild("3ds");
    $("btn-build-psv").onclick = () => runBuild("psv");
    $("tb-deploy").onclick = promptDeployCurrent;
    $("btn-deploy-current").onclick = promptDeployCurrent;
    if ($("btn-deploy-all-passed")) {
      $("btn-deploy-all-passed").onclick = () => {
        const ready = state.projects.filter(
          (p) => (p.build?.validation_3ds?.passed || p.build?.validation_psv?.passed)
        );
        if (!ready.length) {
          setStatus("尚未有绿灯安检通过的主题，请先点抽屉顶部「全检」");
          return;
        }
        promptDeployBatch(ready.map((x) => x.id), `全部绿灯主题 (${ready.length} 套)`);
      };
    }
    if ($("btn-drawer-new-folder")) $("btn-drawer-new-folder").onclick = openNewFolderSheet;

    if ($("btn-upload-audio") && $("inp-audio-file")) {
      $("btn-upload-audio").onclick = () => $("inp-audio-file").click();
      $("inp-audio-file").onchange = (e) => {
        const file = e.target.files?.[0];
        if (!file || !state.current) return;
        setStatus(`正在导入音频 ${file.name}…`);
        const reader = new FileReader();
        reader.onload = async () => {
          try {
            const res = await api(`/api/projects/${encodeURIComponent(state.current.id)}/upload_audio`, {
              method: "POST",
              body: JSON.stringify({ data_url: reader.result, filename: file.name }),
            });
            state.current = res.project;
            recordProjectHistory(state.current);
            renderCurrentProject();
            setStatus(`已替换 BGM 音频源：${file.name}（可直接点试听，构建时将重新压制）`);
          } catch (err) {
            setStatus(`音频导入失败：${err.message}`);
          }
          e.target.value = "";
        };
        reader.readAsDataURL(file);
      };
    }
    if ($("btn-3ds-upload-bot") && $("inp-3ds-bot-file")) {
      $("btn-3ds-upload-bot").onclick = () => $("inp-3ds-bot-file").click();
      $("inp-3ds-bot-file").onchange = (e) => {
        const file = e.target.files?.[0];
        if (!file || !state.current) return;
        const reader = new FileReader();
        reader.onload = async () => {
          try {
            const res = await api(`/api/projects/${encodeURIComponent(state.current.id)}/upload_portrait`, {
              method: "POST",
              body: JSON.stringify({ data_url: reader.result, filename: file.name, slot: "bottom" }),
            });
            state.current = res.project;
            recordProjectHistory(state.current);
            state.live3dsBot = true;
            renderCurrentProject();
            setStatus(res.analysis?.label || `已替换下屏静图：${file.name}`);
          } catch (err) {
            setStatus(`下屏图导入失败：${err.message}`);
          }
          e.target.value = "";
        };
        reader.readAsDataURL(file);
      };
    }
    if ($("btn-3ds-clear-ov")) {
      $("btn-3ds-clear-ov").onclick = async () => {
        if (!state.current) return;
        state.current.theme_3ds.top_image_override = "";
        state.current.theme_3ds.bottom_image_override = "";
        await persistCurrent(true);
        renderCurrentProject();
        setStatus("已清除自定义覆盖静图，恢复视频时间轴抽帧");
      };
    }

    $("btn-probe-fleet").onclick = probeFleet;
    if ($("btn-menu-probe")) $("btn-menu-probe").onclick = probeFleet;
    $("btn-run-ingest").onclick = runIngest;

    if ($("tb-about")) $("tb-about").onclick = openAboutSheet;
    if ($("btn-apple-about")) $("btn-apple-about").onclick = openAboutSheet;
    if ($("btn-menu-about")) $("btn-menu-about").onclick = openAboutSheet;
    if ($("btn-menu-help")) $("btn-menu-help").onclick = openAboutSheet;
    if ($("btn-status-credits")) $("btn-status-credits").onclick = openAboutSheet;
    if ($("sel-ui-lang")) {
      $("sel-ui-lang").onchange = (e) => {
        const lang = e.target.value || "zh";
        if (window.HTS_I18N) window.HTS_I18N.apply(lang);
        savePrefsToDisk({ ui_lang: lang });
      };
    }

    const syncDrawerSearchClear = () => {
      if ($("btn-drawer-search-clear")) {
        $("btn-drawer-search-clear").classList.toggle("visible", !!($("drawer-search")?.value));
      }
    };
    $("drawer-search").oninput = () => {
      syncDrawerSearchClear();
      renderDrawer();
    };
    if ($("btn-drawer-search-clear")) {
      $("btn-drawer-search-clear").onclick = () => {
        $("drawer-search").value = "";
        syncDrawerSearchClear();
        renderDrawer();
        $("drawer-search").focus();
      };
    }
    if ($("drawer-folder-filter")) {
      $("drawer-folder-filter").onchange = () => {
        state.folderFilter = $("drawer-folder-filter").value;
        renderDrawer();
      };
    }
    if ($("btn-drawer-toggle-folders")) {
      $("btn-drawer-toggle-folders").onclick = () => {
        const names = [...allFolderNames(), "未分类"];
        const anyOpen = names.some((n) => !state.collapsedFolders[n]);
        names.forEach((n) => { state.collapsedFolders[n] = anyOpen; });
        $("btn-drawer-toggle-folders").textContent = anyOpen ? "展开" : "折叠";
        savePrefsToDisk({ collapsed_folders: state.collapsedFolders });
        renderDrawer();
      };
    }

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
      applyPhysicalHingeHeight($("sld-3ds-hinge").value);
      if ($("sel-3ds-mode")?.value === "portrait_hinge") {
        pumpXyLiveRender(false);
      }
    };
    $("sld-3ds-hinge").onchange = () => {
      applyPhysicalHingeHeight($("sld-3ds-hinge").value);
      if ($("sel-3ds-mode")?.value === "portrait_hinge") {
        pumpXyLiveRender(true);
      } else {
        update3dsPreviewImages();
      }
      persistCurrent(true);
    };
    $("sel-3ds-mode").onchange = () => {
      sync3dsModeControls();
      renderPortraitPagesStrip();
      update3dsPreviewImages();
      persistCurrent(true);
    };
    if ($("sel-3ds-portrait-scroll")) {
      $("sel-3ds-portrait-scroll").onchange = () => persistCurrent(true);
    }
    if ($("btn-3ds-portrait-add")) {
      $("btn-3ds-portrait-add").onclick = async () => {
        if (!state.current) return;
        saveActivePortraitPageFromControls();
        const pages = ensurePortraitPages(state.current);
        if (pages.length >= 3) {
          setStatus("3DS 硬件上限为 3 页跨转轴画面");
          return;
        }
        const dur = Math.max(30, state.current.source?.duration_sec || 240);
        const last = pages[pages.length - 1] || { time_sec: 15.0 };
        const nextT = Math.min(Math.max(0, dur - 1), Math.round((numOr(last.time_sec, 15.0) + 22.0) * 10) / 10);
        pages.push({
          image_override: "",
          time_sec: nextT,
          offset_x: 0.0,
          offset_y: 0.0,
          zoom: 1.0,
        });
        state.portraitPageIdx = pages.length - 1;
        state.live3dsTop = true;
        state.live3dsBot = true;
        await persistCurrent(true);
        selectPortraitPage(state.portraitPageIdx);
        setStatus(`已新增第 ${pages.length} 页跨转轴画面（可点「导入长图」或拖时间轴选帧）`);
      };
    }
    if ($("sel-3ds-pan-style")) {
      $("sel-3ds-pan-style").onchange = () => {
        if (state.current?.source?.video_path) state.live3dsTop = true;
        sync3dsModeControls();
        update3dsPreviewImages();
        persistCurrent(true);
      };
    }

    function apply3dsPanSlot(idx, val, immediate, save) {
      const t = Math.max(0, Number(val || 0));
      const sld = $(`sld-3ds-pan-${idx}`);
      const num = $(`num-3ds-pan-${idx}`);
      if (sld) sld.value = t.toFixed(1);
      if (num) num.value = t.toFixed(1);
      if (idx === 0) {
        $("sld-3ds-top").value = t.toFixed(1);
        $("num-3ds-top").value = t.toFixed(1);
      }
      if (!state.current?.source?.video_path) return;
      state.live3dsTop = true;
      // Pan viewport right onto the segment being edited (Left 0%, Mid 50%, Right 100%)
      state.hwScrollPct = idx === 0 ? 0 : idx === 1 ? 50 : 100;
      if (window.apply3dsTopPan) window.apply3dsTopPan();

      const vid = $("vid-3ds-top");
      if (!immediate && vid && vid.readyState >= 1) {
        vid.classList.add("active");
        seekVideoExact(vid, t);
      } else {
        const url = build3dsSlowscrollUrl(state.current.id);
        const loader = new Image();
        loader.onload = () => {
          if ($("img-3ds-top")) $("img-3ds-top").src = url;
          if ($("img-3ds-pan-strip")) $("img-3ds-pan-strip").src = url;
          if (vid) vid.classList.remove("active");
          if (window.apply3dsTopPan) window.apply3dsTopPan();
        };
        loader.src = url;
      }
      if (save) persistCurrent(true);
    }
    for (let pi = 0; pi < 3; pi++) {
      const sld = $(`sld-3ds-pan-${pi}`);
      const num = $(`num-3ds-pan-${pi}`);
      if (sld) {
        sld.oninput = () => apply3dsPanSlot(pi, sld.value, false, false);
        sld.onchange = () => apply3dsPanSlot(pi, sld.value, true, true);
      }
      if (num) num.onchange = () => apply3dsPanSlot(pi, num.value, true, true);
    }
    // Auto-save all text/select metadata inputs on change so nothing is ever lost on tab/project switch!
    [
      "inp-title", "inp-short-title", "inp-provider", "inp-folder", "inp-yt-url",
      "sel-cookies-browser", "inp-video-path", "inp-audio-path",
      "inp-3ds-zipname", "inp-psv-tid",
    ].forEach((id) => {
      const el = $(id);
      if (el) el.onchange = () => persistCurrent();
    });

    // Bottom multi-frame (up to 3 frames) handlers
    if ($("sel-3ds-bot-mode")) {
      $("sel-3ds-bot-mode").onchange = () => {
        state.live3dsBot = true;
        state.hwBotPage = 0;
        sync3dsModeControls();
        update3dsPreviewImages();
        persistCurrent(true);
      };
    }
    function apply3dsBotPageSlot(idx, val, immediate, save) {
      const t = Math.max(0, numOr(val, 0));
      state.hwBotPage = idx;
      const sld = $(`sld-3ds-bot-${idx}`);
      const num = $(`num-3ds-bot-${idx}`);
      if (sld) sld.value = t.toFixed(1);
      if (num) num.value = t.toFixed(1);
      if (idx === 0) {
        $("sld-3ds-bot").value = t.toFixed(1);
        $("num-3ds-bot").value = t.toFixed(1);
      }
      if (!state.current?.source?.video_path) return;
      state.live3dsBot = true;
      const vid = $("vid-3ds-bot");
      if (!immediate && vid && vid.readyState >= 1) {
        vid.classList.add("active");
        seekVideoExact(vid, t);
      } else {
        const url = build3dsFrameUrl(state.current.id, t, "bot");
        const loader = new Image();
        loader.onload = () => {
          if ($("img-3ds-bot")) $("img-3ds-bot").src = url;
          if ($(`img-bot-thumb-${idx}`)) $(`img-bot-thumb-${idx}`).src = url;
          if (vid) vid.classList.remove("active");
          for (let j = 0; j < 3; j++) {
            const btn = $(`btn-bot-thumb-${j}`);
            if (btn) btn.classList.toggle("active", j === idx);
          }
        };
        loader.src = url;
      }
      if (save) persistCurrent(true);
    }
    for (let bi = 0; bi < 3; bi++) {
      const sld = $(`sld-3ds-bot-${bi}`);
      const num = $(`num-3ds-bot-${bi}`);
      const btn = $(`btn-bot-thumb-${bi}`);
      if (btn) {
        btn.onclick = () => {
          state.hwBotPage = bi;
          showBotActiveFrame();
        };
      }
      if (sld) {
        sld.oninput = () => apply3dsBotPageSlot(bi, sld.value, false, false);
        sld.onchange = () => apply3dsBotPageSlot(bi, sld.value, true, true);
      }
      if (num) {
        num.onchange = () => apply3dsBotPageSlot(bi, num.value, true, true);
        attachScrubbyControl(num, sld, { pxPerStep: 5 });
      }
    }

    $("chk-3ds-enabled").onchange = () => persistCurrent();
    $("chk-3ds-bgm").onchange = () => persistCurrent();
    $("chk-3ds-reuse-bgm").onchange = () => persistCurrent();

    function apply3dsTime(which, val, immediate, save) {
      const t = Math.max(0, Number(val || 0));
      const vid = which === "top" ? $("vid-3ds-top") : $("vid-3ds-bot");
      if (which === "top") {
        $("sld-3ds-top").value = t.toFixed(1);
        $("num-3ds-top").value = t.toFixed(1);
      } else {
        $("sld-3ds-bot").value = t.toFixed(1);
        $("num-3ds-bot").value = t.toFixed(1);
      }
      if (!state.current?.source?.video_path) return;
      if (which === "top") state.live3dsTop = true;
      else state.live3dsBot = true;

      if (!immediate && vid && vid.readyState >= 1) {
        // Frame-accurate Apple VideoToolbox scrub (zero keyframe snapping!)
        vid.classList.add("active");
        seekVideoExact(vid, t);
      } else {
        // On release / typed input: lock in exact backend RGB565 / SlowScroll / Portrait Hinge PNG
        const curMode = $("sel-3ds-mode")?.value || "slowscroll";
        if (which === "top" && curMode === "portrait_hinge") {
          saveActivePortraitPageFromControls();
          update3dsPreviewImages();
          if (save) persistCurrent(true);
          return;
        }
        const isMirrorSlow = which === "top" && curMode === "slowscroll";
        const url = isMirrorSlow ? build3dsSlowscrollUrl(state.current.id) : build3dsFrameUrl(state.current.id, t, which);
        const loader = new Image();
        loader.onload = () => {
          const img = which === "top" ? $("img-3ds-top") : $("img-3ds-bot");
          if (img) img.src = url;
          if (isMirrorSlow && $("img-3ds-pan-strip")) $("img-3ds-pan-strip").src = url;
          if (vid) vid.classList.remove("active");
        };
        loader.src = url;
      }
      if (save) persistCurrent(true);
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
      persistCurrent(true);
    };
    $("chk-3ds-bot-sub").onchange = () => {
      if (state.current?.source?.video_path) state.live3dsBot = true;
      update3dsPreviewImages();
      persistCurrent(true);
    };

    // --- 3DS Image Framing X / Y / Zoom Controls (Zero-jump delta CSS + live backend render pump!) ---
    let xyInFlight = false;
    let xyPending = false;
    let xyPendingCommit = false;

    function pumpXyLiveRender(isFinal) {
      if (!state.current) return;
      if (xyInFlight) {
        xyPending = true;
        if (isFinal) xyPendingCommit = true;
        return;
      }
      xyInFlight = true;
      const mode = $("sel-3ds-mode")?.value || "slowscroll";
      const isPortrait = mode === "portrait_hinge";
      const t = isPortrait ? "top" : (state.xyTarget === "bot" ? "bot" : "top");
      const snap = { ...state.xy3ds[t] };
      const imgTop = $("img-3ds-top");
      const imgBot = $("img-3ds-bot");

      const finishCycle = () => {
        xyInFlight = false;
        if (xyPending) {
          const runFinal = xyPendingCommit;
          xyPending = false;
          xyPendingCommit = false;
          pumpXyLiveRender(runFinal);
        }
      };

      if (isPortrait) {
        state.live3dsTop = true;
        state.live3dsBot = true;
        const uTop = build3dsPortraitPairUrl(state.current.id, "top");
        const uBot = build3dsPortraitPairUrl(state.current.id, "bot");
        let done = 0;
        const onBoth = () => {
          done += 1;
          if (done < 2) return;
          state.xyBaked.top = snap;
          state.xyBaked.bot = snap;
          if (imgTop) { imgTop.style.transition = "none"; imgTop.style.transform = ""; imgTop.style.transformOrigin = ""; imgTop.src = uTop; }
          if (imgBot) { imgBot.style.transition = "none"; imgBot.style.transform = ""; imgBot.style.transformOrigin = ""; imgBot.src = uBot; }
          // Re-apply any tiny delta accumulated while this frame was in flight!
          applyDeltaTransformOnly();
          finishCycle();
        };
        const l1 = new Image(); l1.onload = onBoth; l1.onerror = onBoth; l1.src = uTop;
        const l2 = new Image(); l2.onload = onBoth; l2.onerror = onBoth; l2.src = uBot;
        return;
      }

      const img = t === "top" ? imgTop : imgBot;
      if (t === "top") state.live3dsTop = true;
      else state.live3dsBot = true;
      const hasVideo = !!state.current.source?.video_path;
      const url = (t === "top" && hasVideo && mode === "slowscroll")
        ? build3dsSlowscrollUrl(state.current.id)
        : build3dsFrameUrl(state.current.id, t === "top" ? ($("sld-3ds-top").value || 15) : ($("sld-3ds-bot").value || 45), t);
      const loader = new Image();
      loader.onload = () => {
        state.xyBaked[t] = snap;
        if (img) {
          img.style.transition = "none";
          img.style.transform = "";
          img.style.transformOrigin = "";
          img.src = url;
        }
        if (t === "top" && $("img-3ds-pan-strip")) $("img-3ds-pan-strip").src = url;
        applyDeltaTransformOnly();
        finishCycle();
      };
      loader.onerror = finishCycle;
      loader.src = url;
    }

    function applyDeltaTransformOnly() {
      const mode = $("sel-3ds-mode")?.value || "slowscroll";
      const isPortrait = mode === "portrait_hinge";
      const t = isPortrait ? "top" : (state.xyTarget === "bot" ? "bot" : "top");
      const cur = state.xy3ds[t] || { ox: 0, oy: 0, zoom: 1.0 };
      const baked = state.xyBaked[t] || { ox: 0, oy: 0, zoom: 1.0 };
      const dOx = cur.ox - baked.ox;
      const dOy = cur.oy - baked.oy;
      const dZoom = cur.zoom / Math.max(0.01, baked.zoom);
      const isIdentity = Math.abs(dOx) < 0.05 && Math.abs(dOy) < 0.05 && Math.abs(dZoom - 1.0) < 0.002;

      const imgTop = $("img-3ds-top");
      const imgBot = $("img-3ds-bot");
      if (isPortrait) {
        if (isIdentity) {
          if (imgTop) { imgTop.style.transform = ""; imgTop.style.transformOrigin = ""; }
          if (imgBot) { imgBot.style.transform = ""; imgBot.style.transformOrigin = ""; }
          return;
        }
        const hinge = Number($("sld-3ds-hinge")?.value || 66);
        const totalH = 480 + hinge;
        // Exact pixel-matched delta relative to each 240px screen & unified hinge transform origin!
        const dyPct = dOy * 0.35 * (totalH / 240);
        const dxTopPct = dOx * 0.35;
        const dxBotPct = dOx * 0.35 * (400 / 320);
        const origTopY = ((240 + hinge / 2) / 240) * 100;
        const origBotY = ((-hinge / 2) / 240) * 100;
        if (imgTop) {
          imgTop.style.transition = "none";
          imgTop.style.transformOrigin = `50% ${origTopY.toFixed(1)}%`;
          imgTop.style.transform = `translate(${dxTopPct.toFixed(2)}%, ${dyPct.toFixed(2)}%) scale(${dZoom.toFixed(4)})`;
        }
        if (imgBot) {
          imgBot.style.transition = "none";
          imgBot.style.transformOrigin = `50% ${origBotY.toFixed(1)}%`;
          imgBot.style.transform = `translate(${dxBotPct.toFixed(2)}%, ${dyPct.toFixed(2)}%) scale(${dZoom.toFixed(4)})`;
        }
      } else {
        const img = t === "top" ? imgTop : imgBot;
        if (!img) return;
        if (isIdentity) {
          img.style.transform = "";
          img.style.transformOrigin = "";
          return;
        }
        img.style.transition = "none";
        img.style.transformOrigin = "50% 50%";
        img.style.transform = `translate(${(dOx * 0.35).toFixed(2)}%, ${(dOy * 0.35).toFixed(2)}%) scale(${dZoom.toFixed(4)})`;
      }
    }

    function apply3dsXyChange(commit) {
      const mode = $("sel-3ds-mode")?.value || "slowscroll";
      const isPortrait = mode === "portrait_hinge";
      const t = isPortrait ? "top" : (state.xyTarget === "bot" ? "bot" : "top");
      const ox = numOr($("sld-3ds-ox")?.value, 0);
      const oy = numOr($("sld-3ds-oy")?.value, 0);
      const zoom = numOr($("sld-3ds-zoom")?.value, 100) / 100.0;
      state.xy3ds[t] = { ox, oy, zoom };
      syncXyControlsUI();
      applyDeltaTransformOnly();
      pumpXyLiveRender(commit);
      if (commit) {
        persistCurrent(true).then(() => {
          if (isPortrait) renderPortraitPagesStrip();
        });
      }
    }

    if ($("btn-3ds-auto-frame")) {
      $("btn-3ds-auto-frame").onclick = async () => {
        if (!state.current) return;
        setStatus("正在识别图片比例与视觉主体，自动避开当前机型转轴...");
        try {
          const hinge = Number($("sld-3ds-hinge")?.value || 66);
          const isHinge = ($("sel-3ds-mode")?.value || "") === "portrait_hinge";
          const res = await api(`/api/projects/${encodeURIComponent(state.current.id)}/auto_frame`, {
            method: "POST",
            body: JSON.stringify({
              hinge_gap_px: hinge,
              top_time_sec: Number($("sld-3ds-top")?.value || 15),
              page_idx: isHinge ? state.portraitPageIdx : null,
            }),
          });
          state.current = res.project;
          recordProjectHistory(state.current);
          state.live3dsTop = true;
          state.live3dsBot = true;
          renderCurrentProject();
          setStatus(res.analysis?.label || "智能构图识别完成");
        } catch (e) {
          setStatus(`智能识别失败：${e.message}`);
        }
      };
    }

    if ($("btn-3ds-upload-portrait") && $("inp-3ds-portrait-file")) {
      $("btn-3ds-upload-portrait").onclick = () => $("inp-3ds-portrait-file").click();
      $("inp-3ds-portrait-file").onchange = async (e) => {
        const file = e.target.files?.[0];
        if (!file || !state.current) return;
        const isHinge = ($("sel-3ds-mode")?.value || "") === "portrait_hinge";
        setStatus(`正在导入完整原图 ${file.name}（绝不预切分）并识别构图...`);
        const reader = new FileReader();
        reader.onload = async () => {
          try {
            const hinge = Number($("sld-3ds-hinge")?.value || 66);
            const res = await api(`/api/projects/${encodeURIComponent(state.current.id)}/upload_portrait`, {
              method: "POST",
              body: JSON.stringify({
                data_url: reader.result,
                filename: file.name,
                hinge_gap_px: hinge,
                page_idx: isHinge ? state.portraitPageIdx : null,
              }),
            });
            state.current = res.project;
            recordProjectHistory(state.current);
            state.live3dsTop = true;
            state.live3dsBot = true;
            renderCurrentProject();
            setStatus(`已载入完整原图${isHinge ? `（第 ${state.portraitPageIdx + 1} 页）` : ""}：${res.analysis?.label || file.name}`);
          } catch (err) {
            setStatus(`导入失败：${err.message}`);
          }
          e.target.value = "";
        };
        reader.readAsDataURL(file);
      };
    }

    if ($("btn-xy-tab-top")) $("btn-xy-tab-top").onclick = () => { state.xyTarget = "top"; syncXyControlsUI(); };
    if ($("btn-xy-tab-bot")) $("btn-xy-tab-bot").onclick = () => { state.xyTarget = "bot"; syncXyControlsUI(); };
    if ($("btn-3ds-xy-reset")) {
      $("btn-3ds-xy-reset").onclick = () => {
        const t = state.xyTarget === "bot" ? "bot" : "top";
        state.xy3ds[t] = { ox: 0, oy: 0, zoom: 1.0 };
        syncXyControlsUI();
        apply3dsXyChange(true);
      };
    }
    ["sld-3ds-ox", "sld-3ds-oy", "sld-3ds-zoom"].forEach((id) => {
      const el = $(id);
      if (!el) return;
      el.oninput = () => apply3dsXyChange(false);
      el.onchange = () => apply3dsXyChange(true);
    });

    // Enable Scrubby Mouse-Drag Precision on ALL numeric inputs & readout labels!
    attachScrubbyControl($("num-3ds-pan-0"), $("sld-3ds-pan-0"), { pxPerStep: 5 });
    attachScrubbyControl($("num-3ds-pan-1"), $("sld-3ds-pan-1"), { pxPerStep: 5 });
    attachScrubbyControl($("num-3ds-pan-2"), $("sld-3ds-pan-2"), { pxPerStep: 5 });
    attachScrubbyControl($("num-3ds-top"), $("sld-3ds-top"), { pxPerStep: 5 });
    attachScrubbyControl($("num-3ds-bot"), $("sld-3ds-bot"), { pxPerStep: 5 });
    attachScrubbyControl($("lbl-3ds-ox"), $("sld-3ds-ox"), { pxPerStep: 3 });
    attachScrubbyControl($("lbl-3ds-oy"), $("sld-3ds-oy"), { pxPerStep: 3 });
    attachScrubbyControl($("lbl-3ds-zoom"), $("sld-3ds-zoom"), { pxPerStep: 4 });
    attachScrubbyControl($("lbl-3ds-hinge"), $("sld-3ds-hinge"), { pxPerStep: 5 });
    attachScrubbyControl($("lbl-3ds-bgm-max"), $("sld-3ds-bgm-max"), { pxPerStep: 8 });
    attachScrubbyControl($("lbl-3ds-bgm-gain"), $("sld-3ds-bgm-gain"), { pxPerStep: 6 });
    attachScrubbyControl($("lbl-psv-gain"), $("sld-psv-gain"), { pxPerStep: 6 });
    // --- Interactive 3DS Hardware Shell Controls (Official Stock Built-in Apps: Mixed Wide & Square Logos) ---
    const HW_APPS = [
      {
        name: "游戏卡带",
        shape: "wide",
        wideMain: "GAME CARD",
        wideSub: "NINTENDO 3DS SOFTWARE",
        bg: "linear-gradient(145deg, #f3f6fb, #cad3e2)",
        fg: "#3c4a64",
        svg: `<svg viewBox="0 0 24 24" fill="none"><path d="M5 4h11l3 3v12a1.5 1.5 0 0 1-1.5 1.5H5.5A1.5 1.5 0 0 1 4 19V5.5A1.5 1.5 0 0 1 5 4Z" fill="currentColor" opacity="0.22" stroke="currentColor" stroke-width="1.8"/><rect x="7" y="8" width="10" height="7" rx="1.2" fill="currentColor" opacity="0.82"/><path d="M9 17.5h6" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>`,
      },
      {
        name: "Nintendo 3DS Camera",
        shape: "wide",
        wideMain: "3DS Camera",
        wideSub: "3D PHOTO & VIDEO",
        bg: "linear-gradient(145deg, #ff70a8, #dd387b)",
        fg: "#ffffff",
        svg: `<svg viewBox="0 0 24 24" fill="none"><path d="M4 8.5A2 2 0 0 1 6 6.5h2.2l1.2-1.8h5.2l1.2 1.8H18a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-8Z" fill="currentColor" opacity="0.92"/><circle cx="9.2" cy="12.5" r="2.3" fill="#dd387b"/><circle cx="14.8" cy="12.5" r="2.3" fill="#dd387b"/><circle cx="9.2" cy="12.5" r="1.1" fill="#fff"/><circle cx="14.8" cy="12.5" r="1.1" fill="#fff"/></svg>`,
      },
      {
        name: "Nintendo 3DS Sound",
        shape: "square",
        bg: "linear-gradient(145deg, #ffc845, #f08d16)",
        fg: "#ffffff",
        svg: `<svg viewBox="0 0 24 24" fill="none"><path d="M10 17.5a2.6 2.6 0 1 1-2.6-2.6c.4 0 .8.1 1.1.2V7.2l8.5-1.7v8.8a2.6 2.6 0 1 1-2.6-2.6c.4 0 .8.1 1.1.2V8.2l-5.5 1.1v8.2Z" fill="currentColor"/></svg>`,
      },
      {
        name: "Mii 工作室",
        shape: "square",
        bg: "linear-gradient(145deg, #8ce05a, #49ae34)",
        fg: "#ffffff",
        svg: `<svg viewBox="0 0 24 24" fill="none"><circle cx="12" cy="8.2" r="3.8" fill="currentColor"/><path d="M5.5 19.2c.4-3.7 3-5.8 6.5-5.8s6.1 2.1 6.5 5.8H5.5Z" fill="currentColor"/><circle cx="10.7" cy="8" r="0.65" fill="#49ae34"/><circle cx="13.3" cy="8" r="0.65" fill="#49ae34"/><path d="M10.7 9.8c.7.6 1.9.6 2.6 0" stroke="#49ae34" stroke-width="1" stroke-linecap="round"/></svg>`,
      },
      {
        name: "Nintendo eShop",
        shape: "wide",
        wideMain: "Nintendo eShop",
        wideSub: "DIGITAL STOREFRONT",
        bg: "linear-gradient(145deg, #ffa63b, #f26c13)",
        fg: "#ffffff",
        svg: `<svg viewBox="0 0 24 24" fill="none"><path d="M6.2 9.2h11.6l.9 9.3a1.5 1.5 0 0 1-1.5 1.6H6.8a1.5 1.5 0 0 1-1.5-1.6l.9-9.3Z" fill="currentColor"/><path d="M9 9.2V7.4a3 3 0 0 1 6 0v1.8" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><circle cx="9.6" cy="12" r="0.9" fill="#f26c13"/><circle cx="14.4" cy="12" r="0.9" fill="#f26c13"/></svg>`,
      },
      {
        name: "本体设置",
        shape: "square",
        bg: "linear-gradient(145deg, #6ab4f7, #3778c8)",
        fg: "#ffffff",
        svg: `<svg viewBox="0 0 24 24" fill="none"><path d="M14.7 6.3a4.3 4.3 0 0 0-5.4 5.4l-4.2 4.2a1.7 1.7 0 0 0 2.4 2.4l4.2-4.2a4.3 4.3 0 0 0 5.4-5.4l-2.3 2.3-2.4-2.4 2.3-2.3Z" fill="currentColor"/></svg>`,
      },
      {
        name: "文件夹",
        shape: "folder",
        bg: "linear-gradient(145deg, #ffe270, #e6aa20)",
        fg: "#ffffff",
        folder: true,
        svg: `<svg viewBox="0 0 24 24" fill="none"><path d="M3.5 7.2A1.7 1.7 0 0 1 5.2 5.5h4.3l1.7 2h7.6a1.7 1.7 0 0 1 1.7 1.7v8.1a1.7 1.7 0 0 1-1.7 1.7H5.2a1.7 1.7 0 0 1-1.7-1.7V7.2Z" fill="currentColor"/><path d="M6.5 11h11" stroke="#e6aa20" stroke-width="1.6" stroke-linecap="round"/></svg>`,
      },
    ];

    function gridShape() {
      if (state.hwZoomLevel === 0) return { cols: 4, rows: 2, cls: "zoom-large", label: "2×4 大图标" };
      if (state.hwZoomLevel === 2) return { cols: 6, rows: 4, cls: "zoom-small", label: "4×6 小图标" };
      return { cols: 5, rows: 3, cls: "", label: "3×5 经典" };
    }

    window.apply3dsTopPan = function apply3dsTopPan() {
      const img = $("img-3ds-top");
      const pct = Math.max(0, Math.min(100, state.hwScrollPct));
      if (img) img.style.objectPosition = `${pct}% 50%`;
      const vpBox = $("pan-viewport-box");
      if (vpBox) {
        // 400 / 1008 = 39.683% width -> left travels 0% .. 60.317%
        vpBox.style.left = `${(pct * 0.60317).toFixed(2)}%`;
      }
    };

    // Direct drag on 3DS top screen: pans 1008px panorama in SlowScroll, or nudges X/Y directly in Single / Portrait Hinge!
    const topScreenEl = document.querySelector(".n3ds-screen-top");
    if (topScreenEl) {
      let draggingTop = false;
      let dragMode = "pan";
      let startX = 0;
      let startY = 0;
      let startPct = 0;
      let startOx = 0;
      let startOy = 0;
      topScreenEl.addEventListener("pointerdown", (e) => {
        if (e.button !== 0) return;
        stopAutoScroll();
        draggingTop = true;
        const img = $("img-3ds-top");
        const isSlowPan = ($("sel-3ds-mode")?.value === "slowscroll") && img && img.naturalWidth > 420;
        dragMode = isSlowPan ? "pan" : "xy";
        startX = e.clientX;
        startY = e.clientY;
        startPct = state.hwScrollPct;
        startOx = state.xy3ds.top.ox || 0;
        startOy = state.xy3ds.top.oy || 0;
        topScreenEl.classList.add("dragging");
        topScreenEl.setPointerCapture(e.pointerId);
      });
      topScreenEl.addEventListener("pointermove", (e) => {
        if (!draggingTop) return;
        const rect = topScreenEl.getBoundingClientRect();
        const dx = e.clientX - startX;
        const dy = e.clientY - startY;
        if (dragMode === "pan") {
          const w = Math.max(120, rect.width);
          state.hwScrollPct = Math.max(0, Math.min(100, startPct - (dx / w) * 100));
          window.apply3dsTopPan();
        } else {
          state.xyTarget = "top";
          const nx = Math.max(-100, Math.min(100, Math.round(startOx + (dx / Math.max(100, rect.width * 0.45)) * 100)));
          const ny = Math.max(-100, Math.min(100, Math.round(startOy + (dy / Math.max(80, rect.height * 0.45)) * 100)));
          if ($("sld-3ds-ox")) $("sld-3ds-ox").value = nx;
          if ($("sld-3ds-oy")) $("sld-3ds-oy").value = ny;
          apply3dsXyChange(false);
        }
      });
      const endTopDrag = () => {
        if (!draggingTop) return;
        draggingTop = false;
        topScreenEl.classList.remove("dragging");
        if (dragMode === "xy") apply3dsXyChange(true);
      };
      topScreenEl.addEventListener("pointerup", endTopDrag);
      topScreenEl.addEventListener("pointercancel", endTopDrag);
      topScreenEl.addEventListener("wheel", (e) => {
        const delta = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : (e.shiftKey ? e.deltaY : 0);
        if (!delta) return;
        e.preventDefault();
        stopAutoScroll();
        state.hwScrollPct = Math.max(0, Math.min(100, state.hwScrollPct + delta * 0.25));
        window.apply3dsTopPan();
      }, { passive: false });
    }

    // Direct drag on 3DS bottom screen: drags X/Y framing (auto-switches to bottom target, or linked in Portrait Hinge) without breaking icon taps!
    const botScreenEl = document.querySelector(".n3ds-screen-bot");
    if (botScreenEl) {
      let draggingBot = false;
      let movedBot = false;
      let bStartX = 0;
      let bStartY = 0;
      let bStartOx = 0;
      let bStartOy = 0;
      let bTarget = "bot";
      botScreenEl.addEventListener("pointerdown", (e) => {
        if (e.button !== 0) return;
        draggingBot = true;
        movedBot = false;
        bStartX = e.clientX;
        bStartY = e.clientY;
        const isPortrait = ($("sel-3ds-mode")?.value || "") === "portrait_hinge";
        bTarget = isPortrait ? "top" : "bot";
        bStartOx = (state.xy3ds[bTarget]?.ox) || 0;
        bStartOy = (state.xy3ds[bTarget]?.oy) || 0;
      });
      botScreenEl.addEventListener("pointermove", (e) => {
        if (!draggingBot) return;
        const dx = e.clientX - bStartX;
        const dy = e.clientY - bStartY;
        if (!movedBot) {
          if (Math.hypot(dx, dy) < 5) return;
          movedBot = true;
          botScreenEl.classList.add("dragging");
          try { botScreenEl.setPointerCapture(e.pointerId); } catch (_) {}
          state.xyTarget = bTarget;
          syncXyControlsUI();
        }
        const rect = botScreenEl.getBoundingClientRect();
        const nx = Math.max(-100, Math.min(100, Math.round(bStartOx + (dx / Math.max(90, rect.width * 0.45)) * 100)));
        const ny = Math.max(-100, Math.min(100, Math.round(bStartOy + (dy / Math.max(70, rect.height * 0.45)) * 100)));
        if ($("sld-3ds-ox")) $("sld-3ds-ox").value = nx;
        if ($("sld-3ds-oy")) $("sld-3ds-oy").value = ny;
        apply3dsXyChange(false);
      });
      const endBotDrag = () => {
        if (!draggingBot) return;
        draggingBot = false;
        botScreenEl.classList.remove("dragging");
        if (movedBot) {
          movedBot = false;
          apply3dsXyChange(true);
        }
      };
      botScreenEl.addEventListener("pointerup", endBotDrag);
      botScreenEl.addEventListener("pointercancel", endBotDrag);
    }

    const panStripWrap = $("pan-strip-wrap");
    if (panStripWrap) {
      let draggingStrip = false;
      let grabOffsetNorm = 0;
      const vpFrac = 400 / 1008;
      const setPctFromBoxLeft = (leftNorm) => {
        const pct = (leftNorm / (1 - vpFrac)) * 100;
        state.hwScrollPct = Math.max(0, Math.min(100, pct));
        window.apply3dsTopPan();
      };
      panStripWrap.addEventListener("pointerdown", (e) => {
        if (e.button !== 0) return;
        stopAutoScroll();
        draggingStrip = true;
        panStripWrap.classList.add("dragging");
        if (topScreenEl) topScreenEl.classList.add("dragging");
        panStripWrap.setPointerCapture(e.pointerId);
        const rect = panStripWrap.getBoundingClientRect();
        const normX = (e.clientX - rect.left) / Math.max(1, rect.width);
        const curLeft = (state.hwScrollPct / 100) * (1 - vpFrac);
        // Preserve grab offset if clicking inside the 400px box (zero jump!), else center on click
        if (normX >= curLeft && normX <= curLeft + vpFrac) {
          grabOffsetNorm = normX - curLeft;
        } else {
          grabOffsetNorm = vpFrac / 2;
          setPctFromBoxLeft(normX - grabOffsetNorm);
        }
      });
      panStripWrap.addEventListener("pointermove", (e) => {
        if (!draggingStrip) return;
        const rect = panStripWrap.getBoundingClientRect();
        const normX = (e.clientX - rect.left) / Math.max(1, rect.width);
        setPctFromBoxLeft(normX - grabOffsetNorm);
      });
      const endStripDrag = () => {
        if (!draggingStrip) return;
        draggingStrip = false;
        panStripWrap.classList.remove("dragging");
        if (topScreenEl) topScreenEl.classList.remove("dragging");
      };
      panStripWrap.addEventListener("pointerup", endStripDrag);
      panStripWrap.addEventListener("pointercancel", endStripDrag);
    }

    function updateTopBannerOcclusion() {
      const banner = $("hud-3ds-banner");
      const card = $("hud-3ds-banner-card");
      const icon = $("hud-3ds-banner-icon");
      const title = $("hud-3ds-banner-title");
      const sub = $("hud-3ds-banner-sub");
      if (!banner || !card) return;

      const app = HW_APPS[state.hwCursor];
      let show = false;
      let shape = "square";
      let item = app || HW_APPS[0];

      if (state.hwBannerMode === 0) {
        // Auto: floats official 3D app/folder logo (square or wide) when cursor sits on occupied slot, hides on empty slot!
        if (app) {
          show = true;
          shape = app.shape || (app.folder ? "folder" : "square");
        }
      } else if (state.hwBannerMode === 1) {
        show = true;
        shape = "wide";
        item = HW_APPS[0]; // Wide Game Card banner
      } else if (state.hwBannerMode === 2) {
        show = true;
        shape = "square";
        item = HW_APPS[5]; // Square System Settings emblem
      } else if (state.hwBannerMode === 3) {
        show = true;
        shape = "folder";
        item = HW_APPS[HW_APPS.length - 1]; // Folder
      } else {
        show = false;
      }

      banner.classList.toggle("visible", show);
      card.classList.toggle("folder-mode", shape === "folder");
      card.classList.toggle("wide-mode", shape === "wide");
      if (icon) {
        icon.style.setProperty("--banner-bg", item.bg);
        icon.style.color = item.fg || "#fff";
        if (shape === "wide") {
          icon.innerHTML = `${item.svg}<div class="hud-3ds-banner-wide-text"><span class="hud-3ds-banner-wide-main">${item.wideMain || item.name}</span><span class="hud-3ds-banner-wide-sub">${item.wideSub || "NINTENDO 3DS"}</span></div>`;
        } else {
          icon.innerHTML = item.svg;
        }
      }
      if (title) {
        title.textContent = item.name;
        title.style.display = shape === "wide" ? "none" : "block";
      }
    }

    window.render3dsInteractiveGrid = function render3dsInteractiveGrid() {
      const grid = $("hud-3ds-icon-grid");
      if (!grid) return;
      const { cols, rows, cls } = gridShape();
      const total = cols * rows;
      state.hwCursor = Math.max(0, Math.min(total - 1, state.hwCursor));
      grid.className = `hud-3ds-icon-grid ${cls}`.trim();
      grid.innerHTML = "";
      for (let i = 0; i < total; i++) {
        const app = HW_APPS[i];
        const slot = document.createElement("div");
        slot.className = `hud-3ds-icon-slot${app ? " has-app" : ""}${i === state.hwCursor ? " cursor" : ""}`;
        if (app) {
          slot.style.setProperty("--tile-bg", app.bg);
          slot.style.color = app.fg || "#fff";
          slot.innerHTML = app.svg;
        }
        slot.title = app ? `${app.name}（点击选中并在上屏飘动 3D Logo）` : "空槽（点击隐藏上屏 Logo）";
        slot.onclick = () => {
          state.hwCursor = i;
          state.hwBannerMode = 0;
          const colIdx = i % cols;
          state.hwScrollPct = cols > 1 ? Math.round((colIdx / (cols - 1)) * 100) : 50;
          window.apply3dsTopPan();
          window.render3dsInteractiveGrid();
        };
        grid.appendChild(slot);
      }
      updateTopBannerOcclusion();
    };

    function move3dsCursor(dx, dy) {
      const { cols, rows } = gridShape();
      let r = Math.floor(state.hwCursor / cols);
      let c = state.hwCursor % cols;
      c = Math.max(0, Math.min(cols - 1, c + dx));
      r = Math.max(0, Math.min(rows - 1, r + dy));
      state.hwCursor = r * cols + c;
      if (dx !== 0) {
        const curMode = $("sel-3ds-mode")?.value || "slowscroll";
        // In Multi-Page Portrait Hinge, D-Pad ←/→ flips cross-hinge pages 1 <-> 2 <-> 3 smoothly!
        if (curMode === "portrait_hinge" && state.current) {
          const pages = ensurePortraitPages(state.current);
          if (pages.length >= 2) {
            const nextIdx = (state.portraitPageIdx + (dx > 0 ? 1 : pages.length - 1)) % pages.length;
            selectPortraitPage(nextIdx);
            if (state.hwBannerMode !== 4) state.hwBannerMode = 0;
            window.render3dsInteractiveGrid();
            return;
          }
        }
        state.hwScrollPct = Math.max(0, Math.min(100, state.hwScrollPct + dx * 25));
        window.apply3dsTopPan();
        // Also flip multi-frame bottom screen (PageScroll 1->2->3 / BounceScroll 1->2->3->2) in BOTH built & live modes!
        const botMode = $("sel-3ds-bot-mode")?.value || "single";
        if (botMode !== "single" && state.current && curMode !== "portrait_hinge") {
          if (botMode === "bouncescroll") {
            const seq = [0, 1, 2, 1];
            state.hwBotBounceStep = (state.hwBotBounceStep + (dx > 0 ? 1 : 3)) % 4;
            state.hwBotPage = seq[state.hwBotBounceStep];
          } else {
            state.hwBotPage = (state.hwBotPage + (dx > 0 ? 1 : 2)) % 3;
          }
          showBotActiveFrame();
        }
      }
      if (state.hwBannerMode !== 4) state.hwBannerMode = 0;
      window.render3dsInteractiveGrid();
    }

    function stopAutoScroll() {
      if (state.hwAutoScrollTimer) {
        clearInterval(state.hwAutoScrollTimer);
        state.hwAutoScrollTimer = null;
      }
    }

    function toggleAutoScroll() {
      if (state.hwAutoScrollTimer) {
        stopAutoScroll();
        setStatus("已暂停 SlowScroll 自动慢滚");
        return;
      }
      setStatus("开始 SlowScroll 自动左右慢滚演示（再按 START 暂停）");
      state.hwAutoScrollTimer = setInterval(() => {
        state.hwScrollPct += state.hwAutoScrollDir * 4;
        if (state.hwScrollPct >= 100) { state.hwScrollPct = 100; state.hwAutoScrollDir = -1; }
        if (state.hwScrollPct <= 0) { state.hwScrollPct = 0; state.hwAutoScrollDir = 1; }
        window.apply3dsTopPan();
      }, 90);
    }

    function cycleOwnedShells() {
      const owned = Array.from(ownedShellSet());
      const pool = owned.length ? owned : SHELL_3DS_PRESETS.map((x) => x.id);
      const curIdx = pool.indexOf(state.shellId);
      const nextIdx = (curIdx + 1) % pool.length;
      const nextId = pool[nextIdx];
      apply3dsShellTheme(nextId, true);
      render3dsShellDropdown();
      const preset = SHELL_3DS_PRESETS.find((x) => x.id === nextId);
      const tag = owned.length ? `★ 收藏 (${nextIdx + 1}/${pool.length})` : `全系 (${nextIdx + 1}/${pool.length})`;
      if (preset) setStatus(`SELECT 切换实机 [${tag}]：${preset.name}`);
      if ($("sel-3ds-mode")?.value === "portrait_hinge") {
        update3dsPreviewImages();
        persistCurrent();
      }
    }

    if ($("hw-left")) $("hw-left").onclick = () => { stopAutoScroll(); move3dsCursor(-1, 0); };
    if ($("hw-right")) $("hw-right").onclick = () => { stopAutoScroll(); move3dsCursor(1, 0); };
    if ($("hw-up")) $("hw-up").onclick = () => move3dsCursor(0, -1);
    if ($("hw-down")) $("hw-down").onclick = () => move3dsCursor(0, 1);

    if ($("hw-cpad")) {
      $("hw-cpad").onclick = (e) => {
        const rect = e.currentTarget.getBoundingClientRect();
        const rx = (e.clientX - rect.left) / rect.width - 0.5;
        const ry = (e.clientY - rect.top) / rect.height - 0.5;
        const dx = Math.abs(rx) >= Math.abs(ry) ? (rx >= 0 ? 1 : -1) : 0;
        const dy = Math.abs(ry) > Math.abs(rx) ? (ry >= 0 ? 1 : -1) : 0;
        e.currentTarget.style.transform = `translate(${dx * 4}px, ${dy * 4}px)`;
        setTimeout(() => { e.currentTarget.style.transform = ""; }, 150);
        stopAutoScroll();
        move3dsCursor(dx, dy);
      };
    }

    if ($("hw-x")) {
      $("hw-x").onclick = () => {
        state.hwBannerMode = (state.hwBannerMode + 1) % 5;
        updateTopBannerOcclusion();
        const modeNames = ["自动跟随光标", "方块应用 Logo", "宽条 eShop Logo", "文件夹图标", "隐藏上屏 Logo"];
        setStatus(`X 键上屏遮挡预览：${modeNames[state.hwBannerMode] || ""}`);
      };
    }
    if ($("hw-y")) {
      $("hw-y").onclick = () => {
        state.hwZoomLevel = (state.hwZoomLevel + 1) % 3;
        window.render3dsInteractiveGrid();
        setStatus(`Y 键切换下屏图标网格：${gridShape().label}`);
      };
    }
    if ($("hw-a")) {
      $("hw-a").onclick = () => {
        const pill = $("hud-3ds-open-pill");
        if (pill) {
          pill.classList.add("flash");
          setTimeout(() => pill.classList.remove("flash"), 280);
        }
      };
    }
    if ($("hw-b")) {
      $("hw-b").onclick = () => {
        stopAutoScroll();
        state.hwBannerMode = 4;
        state.hwScrollPct = 0;
        const { cols, rows } = gridShape();
        state.hwCursor = Math.min(cols * rows - 1, Math.max(HW_APPS.length, cols * rows - 1));
        window.apply3dsTopPan();
        window.render3dsInteractiveGrid();
        setStatus("B 键已隐藏上屏 Logo 并回中滚屏");
      };
    }
    if ($("hw-cstick")) {
      $("hw-cstick").onclick = () => {
        const topScr = document.querySelector(".n3ds-screen-top");
        if (topScr) {
          const on = topScr.classList.toggle("parallax-shift");
          setStatus(`C 摇杆 3D 视差微移：${on ? "开" : "关"}`);
        }
      };
    }
    const toggleHudHome = () => {
      const chk = $("chk-3ds-hud");
      if (chk) {
        chk.checked = !chk.checked;
        apply3dsFilterClasses();
        savePrefsToDisk({ show_hud_3ds: chk.checked });
        setStatus(`HOME 键叠加系统图标/底栏：${chk.checked ? "显示" : "隐藏"}`);
      }
    };
    if ($("hw-home")) $("hw-home").onclick = toggleHudHome;
    if ($("hw-home-2ds")) $("hw-home-2ds").onclick = toggleHudHome;
    if ($("hw-start-side")) $("hw-start-side").onclick = toggleAutoScroll;
    if ($("hw-start-foot")) $("hw-start-foot").onclick = toggleAutoScroll;
    if ($("hw-select-side")) $("hw-select-side").onclick = cycleOwnedShells;
    if ($("hw-select-foot")) $("hw-select-foot").onclick = cycleOwnedShells;

    window.render3dsInteractiveGrid();

    if ($("btn-3ds-shell-star")) $("btn-3ds-shell-star").onclick = toggleCurrentShellFavorite;
    if ($("btn-3ds-shell-favs")) $("btn-3ds-shell-favs").onclick = openShellFavoritesSheet;

    $("sel-3ds-shell").onchange = (e) => {
      apply3dsShellTheme(e.target.value, true);
      if ($("sel-3ds-mode")?.value === "portrait_hinge") {
        update3dsPreviewImages();
        persistCurrent();
      }
    };
    $("sel-3ds-panel-filter").onchange = () => {
      apply3dsFilterClasses();
      savePrefsToDisk({ panel_filter_3ds: $("sel-3ds-panel-filter").value });
    };
    $("chk-3ds-hud").onchange = () => {
      apply3dsFilterClasses();
      savePrefsToDisk({ show_hud_3ds: $("chk-3ds-hud").checked });
    };
    $("chk-3ds-rgb565").onchange = () => {
      savePrefsToDisk({ rgb565_3ds: $("chk-3ds-rgb565").checked });
      update3dsPreviewImages();
    };
    if ($("sld-3ds-bgm-start")) {
      $("sld-3ds-bgm-start").oninput = () => {
        $("lbl-3ds-bgm-start").textContent = `${Number($("sld-3ds-bgm-start").value).toFixed(1)}s`;
        update3dsBudgetBar();
      };
      $("sld-3ds-bgm-start").onchange = () => persistCurrent();
      attachScrubbyControl($("lbl-3ds-bgm-start"), $("sld-3ds-bgm-start"), { pxPerStep: 5 });
    }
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
    const getCurDur = () => {
      const r = Number(state.current?.source?.duration_sec || 0);
      return r > 1 ? Math.max(5, Math.round(r * 10) / 10) : 240;
    };
    $("sel-psv-res").onchange = () => {
      updatePsvFluidityBar();
      (state.current?.theme_psv?.pages || []).forEach((pg) => { pg.clip_dirty = true; });
      persistCurrent();
      if (state.current) renderPsvPages(state.current, getCurDur());
    };
    $("sel-psv-fps").onchange = () => {
      updatePsvFluidityBar();
      (state.current?.theme_psv?.pages || []).forEach((pg) => { pg.clip_dirty = true; });
      persistCurrent();
      if (state.current) renderPsvPages(state.current, getCurDur());
    };
    $("inp-psv-frames").onchange = () => {
      if (state.current) {
        const f = Math.max(6, Math.min(48, numOr($("inp-psv-frames").value, 21)));
        const fps = Math.max(2, numOr($("sel-psv-fps").value, 6));
        const newDur = Math.max(0.8, Math.min(8.0, Math.round((f / fps) * 10) / 10));
        const maxT = getCurDur();
        (state.current.theme_psv?.pages || []).forEach((pg) => {
          const s = numOr(pg.start_sec, 15);
          pg.duration_sec = Math.min(newDur, Math.max(0.8, Math.round((maxT - s) * 10) / 10));
          pg.end_sec = Math.round((s + pg.duration_sec) * 10) / 10;
          pg.clip_dirty = true;
        });
        persistCurrent();
        renderPsvPages(state.current, maxT);
      }
    };
    $("chk-psv-enabled").onchange = () => persistCurrent();
    $("chk-psv-reuse-bgm").onchange = () => persistCurrent();
    $("sld-psv-gain").onchange = () => persistCurrent();
    $("sel-psv-panel-filter").onchange = () => {
      applyPsvFilterClasses();
      savePrefsToDisk({ panel_filter_psv: $("sel-psv-panel-filter").value });
    };
    $("chk-psv-hud").onchange = () => {
      applyPsvFilterClasses();
      savePrefsToDisk({ show_hud_psv: $("chk-psv-hud").checked });
    };
    $("chk-psv-vtvsim").onchange = () => {
      savePrefsToDisk({ vtvsim_psv: $("chk-psv-vtvsim").checked });
      if (state.current) renderPsvPages(state.current, Math.max(30, state.current.source?.duration_sec || 240));
    };
    $("chk-psv-animate").onchange = () => {
      savePrefsToDisk({ animate_psv: $("chk-psv-animate").checked });
      if (state.current) renderPsvPages(state.current, Math.max(30, state.current.source?.duration_sec || 240));
    };
    $("sld-psv-gain").oninput = () => {
      $("lbl-psv-gain").textContent = `${Number($("sld-psv-gain").value).toFixed(1)}dB`;
    };

    // PSV vtatheme.suprx scroll/transition animations + interactive demo stage
    function playPsvFxDemo() {
      const stage = $("psv-fx-stage");
      if (!stage) return;
      let fx = $("sel-psv-scroll-fx")?.value || "stock";
      if (fx === "random") {
        const pool = ["cube_out", "cascade", "wave", "card"];
        fx = pool[Math.floor(Math.random() * pool.length)];
      }
      if ($("psv-fx-stage-tag")) $("psv-fx-stage-tag").textContent = fx;
      stage.className = "psv-fx-stage";
      void stage.offsetWidth; // force CSS reflow to replay animation cleanly
      stage.classList.add(`fx-${fx}`);
    }
    if ($("btn-psv-fx-demo")) $("btn-psv-fx-demo").onclick = playPsvFxDemo;
    if ($("psv-fx-stage")) $("psv-fx-stage").onclick = playPsvFxDemo;
    if ($("sel-psv-scroll-fx")) {
      $("sel-psv-scroll-fx").onchange = () => {
        playPsvFxDemo();
        persistCurrent();
      };
    }
    if ($("sel-psv-scroll-ease")) $("sel-psv-scroll-ease").onchange = () => { playPsvFxDemo(); persistCurrent(); };
    if ($("sld-psv-scroll-intensity")) {
      $("sld-psv-scroll-intensity").oninput = () => {
        $("lbl-psv-scroll-intensity").textContent = `${Number($("sld-psv-scroll-intensity").value).toFixed(1)}×`;
      };
      $("sld-psv-scroll-intensity").onchange = () => { playPsvFxDemo(); persistCurrent(); };
      attachScrubbyControl($("lbl-psv-scroll-intensity"), $("sld-psv-scroll-intensity"), { pxPerStep: 6 });
    }
    ["sel-psv-motion", "sel-psv-icon-layout", "sel-psv-app-fx"].forEach((id) => {
      const el = $(id);
      if (el) el.onchange = () => persistCurrent();
    });

    // PSV Bubble & Notification Studio controls
    if ($("inp-psv-bubble-file")) {
      $("inp-psv-bubble-file").onchange = (e) => {
        const file = e.target.files?.[0];
        const slotFile = state.pendingPsvBubbleFile;
        if (!file || !slotFile || !state.current) return;
        const reader = new FileReader();
        reader.onload = async () => {
          try {
            const res = await api(`/api/projects/${encodeURIComponent(state.current.id)}/upload_psv_bubble`, {
              method: "POST",
              body: JSON.stringify({ name: slotFile, data_url: reader.result, filename: file.name }),
            });
            state.current = res.project;
            state.psvBubbleRev = (state.psvBubbleRev || 0) + 1;
            recordProjectHistory(state.current);
            renderPsvBubblesUI(state.current);
            setStatus(`已上传自定义 PSV 气泡：${slotFile}`);
          } catch (err) {
            setStatus(`气泡上传失败：${err.message}`);
          }
          e.target.value = "";
        };
        reader.readAsDataURL(file);
      };
    }
    document.querySelectorAll("[data-bub-slot]").forEach((el) => {
      el.onclick = () => {
        const fn = el.dataset.bubSlot;
        const slot = PSV_SPECIAL_SLOTS.find((x) => x.file === fn) || { file: fn, label: fn, sub: "" };
        openPsvBubbleSlotSheet(slot);
      };
    });
    if ($("psv-bub-presets")) {
      $("psv-bub-presets").querySelectorAll("[data-bpreset]").forEach((btn) => {
        btn.onclick = async () => {
          if (!state.current) return;
          const preset = PSV_BUBBLE_PRESETS[btn.dataset.bpreset];
          if (!preset) return;
          const prevCustom = getPsvBubblesCfg().custom_icons || {};
          state.current.theme_psv.bubbles = { ...preset, custom_icons: prevCustom };
          renderPsvBubblesUI(state.current);
          await persistCurrent();
          setStatus(`已套用气泡风格：${btn.textContent}`);
        };
      });
    }
    if ($("btn-psv-bub-sync")) {
      $("btn-psv-bub-sync").onclick = async () => {
        if (!state.current) return;
        const pal = state.current.theme_3ds?.palette || {};
        const acc = pal.accent || "#33ffcc";
        const dk = pal.dark || "#090812";
        const txt = pal.text_main || "#ffffff";
        const prev = getPsvBubblesCfg();
        state.current.theme_psv.bubbles = {
          ...prev,
          tint_mode: "harmonize",
          tint_color: acc,
          tint_dark: dk,
          grad_color1: acc,
          grad_color2: pal.close_light || pal.accent_light || "#ff47c2",
          grad_color3: pal.accent_light || "#ffffff",
          ring_style: prev.ring_style || "none",
          bar_color: dk,
          indicator_color: acc,
          notice_font_color: txt,
          notice_glow_color: acc,
          notify_bg_color: dk,
          notify_border_color: acc,
          notify_font_color: txt,
        };
        renderPsvBubblesUI(state.current);
        await persistCurrent();
        setStatus("已一键同步主题主色与深底至 PSV 气泡和顶栏");
      };
    }
    if ($("btn-psv-bub-reset")) {
      $("btn-psv-bub-reset").onclick = async () => {
        if (!state.current) return;
        await api(`/api/projects/${encodeURIComponent(state.current.id)}/clear_psv_bubble`, {
          method: "POST",
          body: JSON.stringify({ name: "__all__" }),
        });
        state.current.theme_psv.bubbles = { ...PSV_BUBBLES_DEFAULT, custom_icons: {} };
        state.psvBubbleRev = (state.psvBubbleRev || 0) + 1;
        renderPsvBubblesUI(state.current);
        await persistCurrent();
        setStatus("已将全部 PSV 气泡与顶栏恢复为原厂默认");
      };
    }
    if ($("btn-psv-bub-toggle-grid")) {
      $("btn-psv-bub-toggle-grid").onclick = () => {
        const g = $("psv-app-bubbles-grid");
        if (!g) return;
        g.classList.toggle("collapsed");
        $("btn-psv-bub-toggle-grid").textContent = g.classList.contains("collapsed") ? "展开列表" : "收起列表";
      };
    }
    [
      ["sld-psv-bub-hue", "lbl-psv-bub-hue", "°"],
      ["sld-psv-bub-sat", "lbl-psv-bub-sat", "%"],
      ["sld-psv-bub-bri", "lbl-psv-bub-bri", "%"],
    ].forEach(([sid, lid, unit]) => {
      const sld = $(sid);
      const lbl = $(lid);
      if (!sld) return;
      sld.oninput = () => {
        if (lbl) lbl.textContent = `${sld.value}${unit}`;
        refreshPsvBubbleThumbs(false);
      };
      sld.onchange = () => {
        if (lbl) lbl.textContent = `${sld.value}${unit}`;
        refreshPsvBubbleThumbs(true);
        persistCurrent();
      };
      attachScrubbyControl(lbl, sld, { pxPerStep: 3 });
    });
    ["sel-psv-bub-mode", "sel-psv-bub-ring", "sel-psv-notice-shape", "sel-psv-dot-shape"].forEach((id) => {
      const el = $(id);
      if (!el) return;
      el.onchange = () => {
        refreshPsvBubbleThumbs(true);
        persistCurrent();
      };
    });
    ["col-psv-tint", "col-psv-dark", "col-psv-bar", "col-psv-ind", "col-psv-nfont", "col-psv-nglow", "col-psv-nbg", "col-psv-nbd", "col-psv-nft", "col-psv-g1", "col-psv-g2", "col-psv-g3"].forEach((id) => {
      const el = $(id);
      if (!el) return;
      el.oninput = () => refreshPsvBubbleThumbs(false);
      el.onchange = () => {
        refreshPsvBubbleThumbs(true);
        persistCurrent();
      };
    });
    if ($("chk-psv-gu3")) {
      $("chk-psv-gu3").onchange = () => {
        refreshPsvBubbleThumbs(true);
        persistCurrent();
      };
    }
    if ($("sel-psv-gstyle")) {
      $("sel-psv-gstyle").onchange = () => {
        refreshPsvBubbleThumbs(true);
        persistCurrent();
      };
    }
    if ($("sld-psv-gangle")) {
      $("sld-psv-gangle").oninput = () => {
        if ($("lbl-psv-gangle")) $("lbl-psv-gangle").textContent = `${$("sld-psv-gangle").value}°`;
        refreshPsvBubbleThumbs(false);
      };
      $("sld-psv-gangle").onchange = () => {
        if ($("lbl-psv-gangle")) $("lbl-psv-gangle").textContent = `${$("sld-psv-gangle").value}°`;
        refreshPsvBubbleThumbs(true);
        persistCurrent();
      };
      attachScrubbyControl($("lbl-psv-gangle"), $("sld-psv-gangle"), { pxPerStep: 3 });
    }
    if ($("btn-psv-grad-swap")) {
      $("btn-psv-grad-swap").onclick = async () => {
        if (!$("col-psv-g1") || !$("col-psv-g2")) return;
        const use3 = !!$("chk-psv-gu3")?.checked;
        if (use3 && $("col-psv-g3")) {
          const tmp = $("col-psv-g1").value;
          $("col-psv-g1").value = $("col-psv-g3").value;
          $("col-psv-g3").value = tmp;
        } else {
          const tmp = $("col-psv-g1").value;
          $("col-psv-g1").value = $("col-psv-g2").value;
          $("col-psv-g2").value = tmp;
        }
        refreshPsvBubbleThumbs(true);
        await persistCurrent();
      };
    }
    const PSV_GRAD_PRESETS = {
      bluepink:  { g1: "#38b6ff", g2: "#ff47c2", g3: "#ffffff", u3: false, st: "conic", ang: 135 },
      aurora:    { g1: "#26f7d9", g2: "#7c5cff", g3: "#ff66d4", u3: true,  st: "conic", ang: 120 },
      sunset:    { g1: "#ff3b30", g2: "#ff9d2e", g3: "#ffe66d", u3: true,  st: "linear", ang: 135 },
      sakura:    { g1: "#ff7eb8", g2: "#ffb38a", g3: "#e0b3ff", u3: true,  st: "conic", ang: 45 },
      cybergold: { g1: "#26f7d9", g2: "#ffcc26", g3: "#ff47c2", u3: false, st: "radial", ang: 90 },
    };
    document.querySelectorAll("[data-gpreset]").forEach((btn) => {
      btn.onclick = async () => {
        const gp = PSV_GRAD_PRESETS[btn.dataset.gpreset];
        if (!gp) return;
        if ($("sel-psv-bub-mode")) $("sel-psv-bub-mode").value = "gradient";
        if ($("col-psv-g1")) $("col-psv-g1").value = gp.g1;
        if ($("col-psv-g2")) $("col-psv-g2").value = gp.g2;
        if ($("col-psv-g3")) $("col-psv-g3").value = gp.g3;
        if ($("chk-psv-gu3")) $("chk-psv-gu3").checked = gp.u3;
        if ($("sel-psv-gstyle")) $("sel-psv-gstyle").value = gp.st;
        if ($("sld-psv-gangle")) $("sld-psv-gangle").value = String(gp.ang);
        if ($("lbl-psv-gangle")) $("lbl-psv-gangle").textContent = `${gp.ang}°`;
        refreshPsvBubbleThumbs(true);
        await persistCurrent();
      };
    });
    if ($("btn-psv-antilag")) {
      $("btn-psv-antilag").onclick = () => {
        if (!state.current) return;
        openSheet({
          icon: ICON_APP,
          title: "PSV 防卡顿优化",
          desc: "选择轻量画质档位，自动复用音频快速重编：",
          html: `
            <div style="display:flex; flex-direction:column; gap:8px; font-size:12px;">
              <label style="display:flex; gap:6px; align-items:center; cursor:pointer;"><input type="radio" name="psv-lag-tier" value="balanced" checked /> <strong>均衡推荐</strong>：400×224 · 5 fps · 16 帧/页</label>
              <label style="display:flex; gap:6px; align-items:center; cursor:pointer;"><input type="radio" name="psv-lag-tier" value="silky" /> <strong>轻量极顺</strong>：320×176 · 5 fps · 14 帧/页（免超频）</label>
            </div>`,
          buttons: [
            { label: "取消", onClick: closeSheet },
            {
              label: "应用并立即重编 PSV",
              primary: true,
              onClick: async () => {
                const tier = document.querySelector('input[name="psv-lag-tier"]:checked')?.value || "balanced";
                closeSheet();
                const isSilky = tier === "silky";
                $("sel-psv-res").value = isSilky ? "320x176" : "400x224";
                $("sel-psv-fps").value = "5";
                $("inp-psv-frames").value = isSilky ? "14" : "16";
                $("chk-psv-reuse-bgm").checked = true;
                (state.current.theme_psv.pages || []).forEach((pg) => {
                  const d = isSilky ? 2.8 : 3.2;
                  pg.duration_sec = d;
                  pg.end_sec = Math.round((numOr(pg.start_sec, 15) + d) * 10) / 10;
                });
                updatePsvFluidityBar();
                await persistCurrent();
                renderCurrentProject();
                await runBuild("psv");
              },
            },
          ],
        });
      };
    }
    $("btn-psv-sort-chrono").onclick = async () => {
      if (!state.current) return;
      const pages = state.current.theme_psv.pages || [];
      pages.sort((a, b) => Number(a.start_sec || 0) - Number(b.start_sec || 0));
      pages.forEach((x, i) => { x.page = i + 1; x.clip_dirty = true; });
      await persistCurrent();
      renderCurrentProject();
      setStatus("已按视频时间轴先后重排 PSV 页面");
    };
    $("btn-psv-add-page").onclick = async () => {
      if (!state.current) return;
      const pages = state.current.theme_psv.pages || [];
      const last = pages.length ? Number(pages[pages.length - 1].start_sec || 0) : 10;
      pages.push({ page: pages.length + 1, start_sec: Math.round((last + 15) * 10) / 10, label: `Page ${pages.length + 1}`, clip_dirty: true });
      await persistCurrent();
      renderCurrentProject();
    };
  }

  async function init() {
    const isNativeApp = new URLSearchParams(window.location.search).get("native") === "1"
      || (!window.chrome && /AppleWebKit/.test(navigator.userAgent) && !/Safari\//.test(navigator.userAgent));
    if (isNativeApp) document.body.classList.add("native-app");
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
      const [prefsData] = await Promise.all([
        api("/api/prefs").catch(() => ({ prefs: {} })),
        refreshProjects(),
        loadConsoles(),
      ]);
      const pf = prefsData?.prefs || {};
      if (Array.isArray(pf.favorite_shells)) {
        state.favoriteShells = pf.favorite_shells;
      }
      if (pf.shell_id) {
        state.shellId = pf.shell_id;
        render3dsShellDropdown();
        apply3dsShellTheme(state.shellId, false);
      } else {
        render3dsShellDropdown();
      }
      if (pf.panel_filter_3ds && $("sel-3ds-panel-filter")) $("sel-3ds-panel-filter").value = pf.panel_filter_3ds;
      if (typeof pf.show_hud_3ds === "boolean" && $("chk-3ds-hud")) $("chk-3ds-hud").checked = pf.show_hud_3ds;
      if (typeof pf.rgb565_3ds === "boolean" && $("chk-3ds-rgb565")) $("chk-3ds-rgb565").checked = pf.rgb565_3ds;
      if (pf.panel_filter_psv && $("sel-psv-panel-filter")) $("sel-psv-panel-filter").value = pf.panel_filter_psv;
      if (typeof pf.show_hud_psv === "boolean" && $("chk-psv-hud")) $("chk-psv-hud").checked = pf.show_hud_psv;
      if (typeof pf.vtvsim_psv === "boolean" && $("chk-psv-vtvsim")) $("chk-psv-vtvsim").checked = pf.vtvsim_psv;
      if (typeof pf.animate_psv === "boolean" && $("chk-psv-animate")) $("chk-psv-animate").checked = pf.animate_psv;
      if (pf.collapsed_folders && typeof pf.collapsed_folders === "object") {
        state.collapsedFolders = pf.collapsed_folders;
        renderDrawer();
      }
      const savedLang = pf.ui_lang || localStorage.getItem("hts_ui_lang") || "zh";
      if (window.HTS_I18N) window.HTS_I18N.apply(savedLang);
      apply3dsFilterClasses();
      applyPsvFilterClasses();
      update3dsPreviewImages();
      setStatus(`已载入 ${state.projects.length} 套主题项目`);
    } catch (e) {
      setStatus(`初始化失败: ${e.message}`);
    }
  }

  init();
})();
