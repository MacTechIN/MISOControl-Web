(function () {
  "use strict";

  const P = window.MisoHexPatcher;
  let currentBaseHexText = window.DEFAULT_MISO_HEX || "";
  let currentSourceLabel = "기본 MISOControl.hex 내장 로드됨";

  const TAB1_SPECS = [
    ["param1_dispense1_ds", "추출 1 시간 (b 메뉴 · 원액)", "0.1초 (1~99)", "int", "PA15(OUT2) 가동 시간. 80 입력 시 8.0초"],
    ["param2_dispense2_ds", "추출 2 총 시간 (n 메뉴 · 온수)", "0.1초 (10~99)", "int", "PB4(OUT5) 총 시간(선행 1초 포함). 90 입력 시 9.0초"],
    ["param3_heat_off_c", "히터 정지 상한 온도 (h 메뉴)", "°C (40~99)", "int", "현재 온도가 이 값 이상이면 히터(PC14) OFF"],
    ["param4_heat_on_c", "히터 재가동 하한 온도", "°C (35~98)", "int", "현재 온도가 이 값 미만이면 히터(PC14) ON"],
    ["param5_ready_init_c", "출수 허용 최소 온도 (초기값)", "°C (30~95)", "int", "이 온도 이상이어야 준비 LED 점등 및 추출 버튼 동작"],
    ["param5_ready_save_c", "출수 허용 온도 (메뉴 저장 시)", "°C (30~95)", "int", "기기 버튼으로 메뉴 저장할 때 자동 기록되는 최소 온도"],
    ["heater_hysteresis_c", "히터 온도차 (히스테리시스)", "°C (1~15)", "int", "메뉴 저장 시 재가동 온도 = 상한 온도 - 온도차"],
    ["param6_flag", "예비 설정 플래그 (Param6)", "0 또는 1", "int", "구조체 오프셋 +12 예비 값 (기본 1)"],
    ["flash_magic_byte", "Flash 초기화 시그니처 (16진수)", "0x01~0xFE", "hex", "기본 0x31. 변경 시 기존 보드 설정을 새 초기값으로 덮어씀"],
  ];

  const TAB2_SPECS = [
    ["autofill_timeout_ms", "자동 급수 최대 보호 시간", "ms (1000~60000)", "int", "PB6(OUT6) 급수 밸브 안전 타임아웃 (기본 20000 = 20초)"],
    ["clean_out2_ms", "세척 모드 추출 1(OUT2) 시간", "ms (1000~30000)", "int", "세척(CL) 실행 시 원액 밸브 가동 시간 (기본 5000 = 5초)"],
    ["clean_out5_extra_ms", "세척 모드 추출 2(OUT5) 추가", "ms (1000~30000)", "int", "세척 시 선행 1초 이후 추가 가동 시간 (기본 6000 → 총 7초)"],
    ["beep_click_ms", "버튼 클릭 부저 길이", "ms (10~250)", "int", "메뉴 진입/증가/감소/저장 클릭 시 울림 시간 (기본 50 ms)"],
    ["beep_start_ms", "추출 시작 부저 길이", "ms (20~250)", "int", "추출 버튼 누름 시 울리는 시작음 길이 (기본 150 ms)"],
    ["beep_done_count", "완료 부저 반복 횟수", "회 (1~10)", "int", "추출/세척 완료 시 300ms 알림음 반복 횟수 (기본 3회)"],
    ["menu3_min_temp_c", "h 메뉴 설정 최저 온도", "°C (30~90)", "int", "기기 버튼으로 설정할 수 있는 최저 목표 온도 (기본 60°C)"],
    ["menu3_max_temp_c", "h 메뉴 설정 최고 온도", "°C (65~99)", "int", "기기 버튼으로 설정할 수 있는 최고 목표 온도 (기본 95°C)"],
    ["menu2_min_ds", "n 메뉴 설정 최소 시간", "0.1초 (1~50)", "int", "기기 버튼으로 설정할 수 있는 최소 온수 시간 (기본 10 = 1.0초)"],
  ];

  const TAB3_SPECS = [
    ["ntc_vref_v", "ADC 기준 전압 (Vref)", "V (2.5~5.5)", "float", "STM32 아날로그 기준 전압 (기본 3.3 V)"],
    ["ntc_r25_ohm", "기준/분압 저항 (R25)", "Ω (1000~200000)", "float", "회로 분압 저항 및 25°C NTC 저항값 (기본 10000 Ω)"],
    ["ntc_b_constant", "NTC B-상수 (Beta)", "K (2000~6000)", "float", "서미스터 B-상수. HEX에 1/B(float32)로 자동 환산 (기본 3950)"],
    ["ntc_t25_c", "NTC 기준 온도 (T25)", "°C (0~50)", "float", "기준 저항 측정 온도. HEX에 1/(T+273.15)로 환산 (기본 25.0)"],
    ["adc_sample_count", "ADC 평균 샘플 횟수", "회 (1~64)", "int", "5ms 간격으로 ADC를 읽어 평균내는 횟수 (기본 16회)"],
  ];

  const ALL_SPECS = [...TAB1_SPECS, ...TAB2_SPECS, ...TAB3_SPECS];
  const DEFAULTS = P.defaultConfig();

  function renderSpecRows(tbodyId, specs) {
    const tbody = document.getElementById(tbodyId);
    tbody.innerHTML = "";
    for (const [key, label, unitRange, kind, desc] of specs) {
      const tr = document.createElement("tr");
      const inputType = kind === "hex" ? "text" : "number";
      const stepAttr = kind === "float" ? 'step="any"' : 'step="1"';
      tr.innerHTML = `
        <td><strong>${label}</strong></td>
        <td><input type="${inputType}" ${stepAttr} id="f_${key}" data-key="${key}" data-kind="${kind}"></td>
        <td class="hint">${unitRange}</td>
        <td class="hint">${desc}</td>
      `;
      tbody.appendChild(tr);
    }
  }

  function loadConfigToUI(cfg) {
    for (const [key, , , kind] of ALL_SPECS) {
      const el = document.getElementById("f_" + key);
      if (!el) continue;
      if (kind === "hex") {
        el.value = "0x" + Number(cfg[key]).toString(16).toUpperCase().padStart(2, "0");
      } else {
        el.value = String(cfg[key]);
      }
    }
    document.getElementById("f_include_settings_page").checked = Boolean(cfg.include_settings_page);
    refreshAll();
  }

  function parseField(key, kind) {
    const raw = document.getElementById("f_" + key).value.trim();
    if (kind === "float") {
      const v = Number(raw);
      if (!Number.isFinite(v)) throw new Error(`${key}: 실수 입력 오류`);
      return v;
    }
    const v = kind === "hex" ? parseInt(raw, 16) : parseInt(raw, 10);
    if (!Number.isInteger(v)) throw new Error(`${key}: 정수 입력 오류`);
    return v;
  }

  function readConfigFromUI() {
    const cfg = P.defaultConfig();
    for (const [key, , , kind] of ALL_SPECS) {
      cfg[key] = parseField(key, kind);
    }
    cfg.include_settings_page = document.getElementById("f_include_settings_page").checked;
    return cfg;
  }

  function updateFndPreview(cfg) {
    const bStr = `b${(cfg.param1_dispense1_ds / 10).toFixed(1)}`;
    const nStr = `n${(cfg.param2_dispense2_ds / 10).toFixed(1)}`;
    const hStr = `h${cfg.param3_heat_off_c}`;
    document.getElementById("fndB").textContent = bStr;
    document.getElementById("fndN").textContent = nStr;
    document.getElementById("fndH").textContent = hStr;
    document.getElementById("fndHSub").textContent = `가열 ${cfg.param4_heat_on_c}~${cfg.param3_heat_off_c}°C`;
  }

  function updateNtcSimulator(cfg) {
    const adc = parseInt(document.getElementById("simAdcInput").value, 10);
    const out = document.getElementById("simResultText");
    if (!Number.isInteger(adc) || adc < 0 || adc > 4095) {
      out.textContent = "ADC 값은 0~4095 사이여야 합니다.";
      return;
    }
    const v = (adc / 4095.0) * cfg.ntc_vref_v;
    const t = P.calcNtcTemperature(adc, cfg);
    out.textContent = `→ ${v.toFixed(3)} V  |  환산 온도: ${t.toFixed(2)} °C`;
  }

  function highlightChangedInputs(cfg) {
    for (const [key] of ALL_SPECS) {
      const el = document.getElementById("f_" + key);
      if (!el) continue;
      if (cfg[key] !== DEFAULTS[key]) {
        el.classList.add("changed");
      } else {
        el.classList.remove("changed");
      }
    }
  }

  function updateDiffTable(cfg) {
    const tbody = document.getElementById("diffBody");
    tbody.innerHTML = "";
    const patches = P.buildPatchList(cfg);
    let changedCount = 0;

    for (const p of patches) {
      const isChanged = !P.bytesEqual(p.newBytes, p.expectedOrig);
      if (isChanged) changedCount++;
      const tr = document.createElement("tr");
      tr.className = isChanged ? "row-changed" : "row-same";
      tr.innerHTML = `
        <td>${isChanged ? "변경됨" : "동일"}</td>
        <td>${p.name}</td>
        <td><code>0x${p.address.toString(16).toUpperCase().padStart(8, "0")}</code></td>
        <td><code>${P.toHex(p.expectedOrig)}</code></td>
        <td><code>${P.toHex(p.newBytes)}</code></td>
        <td>${p.description}</td>
      `;
      tbody.appendChild(tr);
    }

    if (cfg.include_settings_page) {
      const pageBytes = P.buildSettingsPageBytes(cfg);
      const tr = document.createElement("tr");
      tr.className = "row-extra";
      tr.innerHTML = `
        <td>추가</td>
        <td>Flash 설정 페이지</td>
        <td><code>0x${P.SETTINGS_PAGE_ADDR.toString(16).toUpperCase().padStart(8, "0")}</code></td>
        <td>(미포함)</td>
        <td><code>${P.toHex(pageBytes.slice(0, 4))}...</code></td>
        <td>16B 전체: <code>${P.toHex(pageBytes)}</code></td>
      `;
      tbody.appendChild(tr);
    }

    const badge = document.getElementById("changeCountBadge");
    badge.textContent =
      `변경 항목: ${changedCount}건` + (cfg.include_settings_page ? " + 설정페이지" : "");
    badge.className = changedCount > 0 ? "pill pill-warn" : "pill pill-info";
  }

  function showAlert(kind, msg) {
    const el = document.getElementById("resultAlert");
    el.className = "alert " + kind;
    el.textContent = msg;
  }

  function clearAlert() {
    const el = document.getElementById("resultAlert");
    el.className = "alert";
    el.textContent = "";
  }

  function refreshAll() {
    try {
      const cfg = readConfigFromUI();
      highlightChangedInputs(cfg);
      updateFndPreview(cfg);
      updateNtcSimulator(cfg);
      updateDiffTable(cfg);
    } catch (_e) {
      // 사용자가 입력 중인 중간 상태는 무시
    }
  }

  function downloadTextFile(filename, content, mime) {
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function setBaseHex(text, label) {
    try {
      const img = P.IntelHexImage.parse(text);
      currentBaseHexText = text;
      currentSourceLabel = label;
      const lineCount = text.trim().split(/\r?\n/).length;
      document.getElementById("hexStatusBadge").textContent = label;
      document.getElementById("hexStatusBadge").className = "pill pill-ok";
      document.getElementById("hexMetaInfo").textContent = `${img.memory.size.toLocaleString()} B · ${lineCount}행 · 체크섬 정상`;
      clearAlert();
    } catch (e) {
      showAlert("err", `원본 HEX 파일 검증 실패:\n${e.message}`);
    }
  }

  function init() {
    renderSpecRows("tab1Body", TAB1_SPECS);
    renderSpecRows("tab2Body", TAB2_SPECS);
    renderSpecRows("tab3Body", TAB3_SPECS);

    // 날짜 기본 출력 파일명
    const d = new Date();
    const ymd =
      String(d.getFullYear()).slice(2) +
      String(d.getMonth() + 1).padStart(2, "0") +
      String(d.getDate()).padStart(2, "0");
    document.getElementById("outFileName").value = `MISOControl_custom_${ymd}.hex`;

    // 탭 전환
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
        document.querySelectorAll(".tab-pane").forEach((p) => p.classList.remove("active"));
        btn.classList.add("active");
        document.getElementById(btn.dataset.tab).classList.add("active");
        refreshAll();
      });
    });

    // 입력 변경 이벤트
    document.querySelectorAll("#tab1Body input, #tab2Body input, #tab3Body input").forEach((inp) => {
      inp.addEventListener("input", refreshAll);
    });
    document.getElementById("f_include_settings_page").addEventListener("change", refreshAll);

    // NTC 시뮬레이터 연동
    const simInput = document.getElementById("simAdcInput");
    const simRange = document.getElementById("simAdcRange");
    simInput.addEventListener("input", () => {
      simRange.value = simInput.value;
      refreshAll();
    });
    simRange.addEventListener("input", () => {
      simInput.value = simRange.value;
      refreshAll();
    });

    // 원본 HEX 업로드 & 드래그앤드롭
    const handleHexFile = (file) => {
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => setBaseHex(String(reader.result), `사용자 HEX: ${file.name}`);
      reader.readAsText(file);
    };
    document.getElementById("hexFileInput").addEventListener("change", (e) => {
      handleHexFile(e.target.files[0]);
      e.target.value = "";
    });
    const dz = document.getElementById("dropZone");
    dz.addEventListener("dragover", (e) => {
      e.preventDefault();
      dz.classList.add("dragover");
    });
    dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
    dz.addEventListener("drop", (e) => {
      e.preventDefault();
      dz.classList.remove("dragover");
      handleHexFile(e.dataTransfer.files[0]);
    });
    document.getElementById("btnUseEmbedded").addEventListener("click", () => {
      setBaseHex(window.DEFAULT_MISO_HEX || "", "기본 MISOControl.hex 내장 로드됨");
    });

    // JSON 저장/불러오기
    document.getElementById("btnSaveJson").addEventListener("click", () => {
      try {
        const cfg = readConfigFromUI();
        downloadTextFile(
          "miso_config.json",
          JSON.stringify(cfg, null, 2),
          "application/json;charset=utf-8"
        );
        showAlert("ok", "현재 변수 설정을 miso_config.json 파일로 저장하였습니다.");
      } catch (e) {
        showAlert("err", `설정 저장 오류: ${e.message}`);
      }
    });

    document.getElementById("jsonFileInput").addEventListener("change", (e) => {
      const file = e.target.files[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        try {
          const parsed = JSON.parse(String(reader.result));
          const merged = Object.assign(P.defaultConfig(), parsed);
          loadConfigToUI(merged);
          showAlert("ok", `설정 파일(${file.name})을 불러왔습니다.`);
        } catch (err) {
          showAlert("err", `JSON 파싱 오류: ${err.message}`);
        }
      };
      reader.readAsText(file);
      e.target.value = "";
    });

    // 초기값 복원
    document.getElementById("btnResetDefaults").addEventListener("click", () => {
      loadConfigToUI(P.defaultConfig());
      showAlert("ok", "원본 MISOControl.hex 공장 초기값으로 복원하였습니다.");
    });

    // HEX 컴파일 및 다운로드
    document.getElementById("btnCompileHex").addEventListener("click", () => {
      try {
        const cfg = readConfigFromUI();
        const errs = P.validateConfig(cfg);
        if (errs.length > 0) {
          showAlert("err", "아래 입력값 범위를 확인해 주십시오:\n- " + errs.join("\n- "));
          return;
        }
        const res = P.compilePatchedHex(currentBaseHexText, cfg);
        let outName = document.getElementById("outFileName").value.trim() || "MISOControl_custom.hex";
        if (!outName.toLowerCase().endsWith(".hex")) outName += ".hex";
        downloadTextFile(outName, res.hexText, "text/plain;charset=ascii");

        const summary = [
          `[HEX 컴파일 및 자체 검증 완료]`,
          `• 다운로드 파일: ${outName}`,
          `• 총 레코드 수: ${res.totalLines}행 (Intel HEX 체크섬 100% 검증 통과)`,
          `• 코드/상수 패치 항목: ${res.changed.length}건`,
          `• Flash 설정 페이지(0x0800F000): ${cfg.include_settings_page ? "포함됨 (16바이트)" : "미포함"}`,
        ];
        if (res.changed.length > 0) {
          summary.push("• 주요 변경: " + res.changed.slice(0, 6).map((c) => `${c.name}(${c.description})`).join(", "));
        }
        showAlert("ok", summary.join("\n"));
      } catch (e) {
        showAlert("err", `HEX 생성 실패:\n${e.message}`);
      }
    });

    // 초기 로드
    setBaseHex(currentBaseHexText, currentSourceLabel);
    loadConfigToUI(P.defaultConfig());
  }

  document.addEventListener("DOMContentLoaded", init);
})();
