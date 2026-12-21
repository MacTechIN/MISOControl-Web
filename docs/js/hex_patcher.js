/**
 * MISOControl.hex 브라우저 기반 바이너리 패치 & Intel HEX 생성 엔진
 * tools/hex_patcher.py 와 100% 동일한 ARM Thumb/Thumb-2 기계어 인코딩 및 체크섬 로직을 수행합니다.
 */
(function (global) {
  "use strict";

  const SETTINGS_PAGE_ADDR = 0x0800f000;

  function toHex(bytes) {
    return Array.from(bytes, (b) => b.toString(16).toUpperCase().padStart(2, "0")).join("");
  }

  function fromHex(hexStr) {
    const clean = hexStr.trim();
    const out = new Uint8Array(clean.length / 2);
    for (let i = 0; i < out.length; i++) {
      out[i] = parseInt(clean.slice(i * 2, i * 2 + 2), 16);
    }
    return out;
  }

  function bytesEqual(a, b) {
    if (a.length !== b.length) return false;
    for (let i = 0; i < a.length; i++) {
      if (a[i] !== b[i]) return false;
    }
    return true;
  }

  function packU16LE(val) {
    return new Uint8Array([val & 0xff, (val >>> 8) & 0xff]);
  }

  function packU16BE(val) {
    return new Uint8Array([(val >>> 8) & 0xff, val & 0xff]);
  }

  function packU32BE(val) {
    return new Uint8Array([
      (val >>> 24) & 0xff,
      (val >>> 16) & 0xff,
      (val >>> 8) & 0xff,
      val & 0xff,
    ]);
  }

  function encodeMovsImm8(rd, imm8) {
    if (rd < 0 || rd > 7 || imm8 < 0 || imm8 > 0xff) {
      throw new Error(`movs 범위 초과: r${rd}, #${imm8}`);
    }
    return packU16LE(0x2000 | (rd << 8) | imm8);
  }

  function encodeCmpImm8(rn, imm8) {
    if (rn < 0 || rn > 7 || imm8 < 0 || imm8 > 0xff) {
      throw new Error(`cmp 범위 초과: r${rn}, #${imm8}`);
    }
    return packU16LE(0x2800 | (rn << 8) | imm8);
  }

  function encodeSubsImm8(rd, imm8) {
    if (rd < 0 || rd > 7 || imm8 < 0 || imm8 > 0xff) {
      throw new Error(`subs 범위 초과: r${rd}, #${imm8}`);
    }
    return packU16LE(0x3800 | (rd << 8) | imm8);
  }

  function encodeMovwImm16(rd, imm16) {
    if (rd < 0 || rd > 12 || imm16 < 0 || imm16 > 0xffff) {
      throw new Error(`movw 범위 초과: r${rd}, #${imm16}`);
    }
    const i = (imm16 >>> 11) & 1;
    const imm4 = (imm16 >>> 12) & 0xf;
    const imm3 = (imm16 >>> 8) & 0x7;
    const imm8 = imm16 & 0xff;
    const hw1 = 0xf240 | (i << 10) | imm4;
    const hw2 = (imm3 << 12) | (rd << 8) | imm8;
    return new Uint8Array([hw1 & 0xff, (hw1 >>> 8) & 0xff, hw2 & 0xff, (hw2 >>> 8) & 0xff]);
  }

  function encodeF32(value) {
    const buf = new ArrayBuffer(4);
    new DataView(buf).setFloat32(0, Number(value), true);
    return new Uint8Array(buf);
  }

  function defaultConfig() {
    return {
      param1_dispense1_ds: 80,
      param2_dispense2_ds: 90,
      param3_heat_off_c: 95,
      param4_heat_on_c: 92,
      param5_ready_init_c: 75,
      param5_ready_save_c: 70,
      heater_hysteresis_c: 3,
      param6_flag: 1,
      flash_magic_byte: 0x31,
      include_settings_page: true,

      autofill_timeout_ms: 20000,
      clean_out2_ms: 5000,
      clean_out5_extra_ms: 6000,
      beep_click_ms: 50,
      beep_start_ms: 150,
      beep_done_count: 3,
      menu3_min_temp_c: 60,
      menu3_max_temp_c: 95,
      menu2_min_ds: 10,

      ntc_vref_v: 3.3,
      ntc_r25_ohm: 10000.0,
      ntc_b_constant: 3950.0,
      ntc_t25_c: 25.0,
      adc_sample_count: 16,
    };
  }

  function validateConfig(cfg) {
    const errs = [];
    const inRange = (v, lo, hi) => Number.isFinite(v) && v >= lo && v <= hi;
    const isInt = (v, lo, hi) => Number.isInteger(v) && v >= lo && v <= hi;

    if (!isInt(cfg.param1_dispense1_ds, 1, 99))
      errs.push("추출 1 시간(b)은 1 ~ 99 (0.1초 ~ 9.9초) 정수여야 합니다.");
    if (!isInt(cfg.param2_dispense2_ds, 10, 99))
      errs.push("추출 2 시간(n)은 10 ~ 99 (1.0초 ~ 9.9초) 정수여야 합니다.");
    if (cfg.param2_dispense2_ds < cfg.param1_dispense1_ds)
      errs.push("추출 2(온수) 시간은 추출 1(원액) 시간 이상으로 설정해야 합니다.");
    if (!isInt(cfg.param3_heat_off_c, 40, 99))
      errs.push("히터 정지 온도(h)는 40 ~ 99 °C 정수여야 합니다.");
    if (!isInt(cfg.param4_heat_on_c, 35, 98) || cfg.param4_heat_on_c >= cfg.param3_heat_off_c)
      errs.push("히터 재가동 온도는 35°C 이상이며 히터 정지 온도보다 낮아야 합니다.");
    if (!isInt(cfg.param5_ready_init_c, 30, 95))
      errs.push("출수 허용 온도(초기값)는 30 ~ 95 °C 정수여야 합니다.");
    if (!isInt(cfg.param5_ready_save_c, 30, 95))
      errs.push("출수 허용 온도(저장 시)는 30 ~ 95 °C 정수여야 합니다.");
    if (!isInt(cfg.heater_hysteresis_c, 1, 15))
      errs.push("히터 온도차(히스테리시스)는 1 ~ 15 °C 정수여야 합니다.");
    if (cfg.param6_flag !== 0 && cfg.param6_flag !== 1)
      errs.push("예비 플래그(Param6)는 0 또는 1이어야 합니다.");
    if (!isInt(cfg.flash_magic_byte, 1, 0xfe))
      errs.push("Flash 시그니처는 0x01 ~ 0xFE 범위여야 합니다.");
    if (!isInt(cfg.autofill_timeout_ms, 1000, 60000))
      errs.push("자동 급수 타임아웃은 1,000 ~ 60,000 ms 범위여야 합니다.");
    if (!isInt(cfg.clean_out2_ms, 1000, 30000))
      errs.push("세척 추출 1 시간은 1,000 ~ 30,000 ms 범위여야 합니다.");
    if (!isInt(cfg.clean_out5_extra_ms, 1000, 30000))
      errs.push("세척 추출 2 추가 시간은 1,000 ~ 30,000 ms 범위여야 합니다.");
    if (!isInt(cfg.beep_click_ms, 10, 250))
      errs.push("버튼 클릭음 길이는 10 ~ 250 ms 범위여야 합니다.");
    if (!isInt(cfg.beep_start_ms, 20, 250))
      errs.push("추출 시작음 길이는 20 ~ 250 ms 범위여야 합니다.");
    if (!isInt(cfg.beep_done_count, 1, 10))
      errs.push("완료음 반복 횟수는 1 ~ 10 회 범위여야 합니다.");
    if (
      !isInt(cfg.menu3_min_temp_c, 30, 90) ||
      !isInt(cfg.menu3_max_temp_c, 65, 99) ||
      cfg.menu3_min_temp_c >= cfg.menu3_max_temp_c
    )
      errs.push("메뉴 온도 하한/상한은 30 ≤ 하한 < 상한 ≤ 99 °C 범위여야 합니다.");
    if (!isInt(cfg.menu2_min_ds, 1, 50))
      errs.push("메뉴 2 최소 시간은 1 ~ 50 (0.1초 ~ 5.0초) 범위여야 합니다.");
    if (!inRange(cfg.ntc_vref_v, 2.5, 5.5))
      errs.push("기준 전압(Vref)은 2.5 ~ 5.5 V 범위여야 합니다.");
    if (!inRange(cfg.ntc_r25_ohm, 1000, 200000))
      errs.push("NTC 기준/분압 저항은 1,000 ~ 200,000 Ω 범위여야 합니다.");
    if (!inRange(cfg.ntc_b_constant, 2000, 6000))
      errs.push("NTC B-상수는 2,000 ~ 6,000 K 범위여야 합니다.");
    if (!inRange(cfg.ntc_t25_c, 0, 50))
      errs.push("NTC 기준 온도는 0 ~ 50 °C 범위여야 합니다.");
    if (!isInt(cfg.adc_sample_count, 1, 64))
      errs.push("ADC 평균 샘플 횟수는 1 ~ 64 회 범위여야 합니다.");
    return errs;
  }

  class IntelHexImage {
    constructor() {
      this.memory = new Map();
      this.startLinearAddr = null;
      this.recordLayout = [];
    }

    static parse(text) {
      const img = new IntelHexImage();
      let upperAddr = 0;
      const lines = text.split(/\r?\n/);
      for (let i = 0; i < lines.length; i++) {
        const line = lines[i].trim();
        if (!line) continue;
        if (!line.startsWith(":")) {
          throw new Error(`${i + 1}행: Intel HEX 시작 문자(':')가 없습니다.`);
        }
        const raw = fromHex(line.slice(1));
        const byteCount = raw[0];
        const addr = (raw[1] << 8) | raw[2];
        const recType = raw[3];
        const data = raw.slice(4, 4 + byteCount);
        const checksum = raw[4 + byteCount];
        let sum = 0;
        for (let k = 0; k < raw.length - 1; k++) sum += raw[k];
        const calc = (-sum) & 0xff;
        if (calc !== checksum) {
          throw new Error(
            `${i + 1}행: 체크섬 불일치 (파일=0x${checksum.toString(16).toUpperCase()}, 계산=0x${calc
              .toString(16)
              .toUpperCase()})`
          );
        }
        if (recType === 0x00) {
          const fullAddr = (upperAddr + addr) >>> 0;
          img.recordLayout.push([fullAddr, byteCount]);
          for (let k = 0; k < data.length; k++) {
            img.memory.set((fullAddr + k) >>> 0, data[k]);
          }
        } else if (recType === 0x04) {
          upperAddr = (((data[0] << 8) | data[1]) << 16) >>> 0;
        } else if (recType === 0x05) {
          img.startLinearAddr =
            (((data[0] << 24) | (data[1] << 16) | (data[2] << 8) | data[3]) >>> 0);
        } else if (recType === 0x01) {
          break;
        }
      }
      return img;
    }

    readBytes(addr, length) {
      const out = new Uint8Array(length);
      for (let i = 0; i < length; i++) {
        const v = this.memory.get((addr + i) >>> 0);
        if (v === undefined) {
          throw new Error(`주소 0x${((addr + i) >>> 0).toString(16).toUpperCase()} 데이터가 없습니다.`);
        }
        out[i] = v;
      }
      return out;
    }

    writeBytes(addr, bytes) {
      for (let i = 0; i < bytes.length; i++) {
        this.memory.set((addr + i) >>> 0, bytes[i]);
      }
    }

    static formatRecord(addr16, recType, data) {
      const header = new Uint8Array(4 + data.length);
      header[0] = data.length;
      header[1] = (addr16 >>> 8) & 0xff;
      header[2] = addr16 & 0xff;
      header[3] = recType & 0xff;
      header.set(data, 4);
      let sum = 0;
      for (let i = 0; i < header.length; i++) sum += header[i];
      const cs = (-sum) & 0xff;
      return ":" + toHex(header) + cs.toString(16).toUpperCase().padStart(2, "0");
    }

    toHexString(extraRegions = []) {
      const lines = [];
      let currentUpper = null;

      const emitChunk = (fullAddr, data) => {
        const upper = (fullAddr >>> 16) & 0xffff;
        if (upper !== currentUpper) {
          lines.push(IntelHexImage.formatRecord(0x0000, 0x04, packU16BE(upper)));
          currentUpper = upper;
        }
        lines.push(IntelHexImage.formatRecord(fullAddr & 0xffff, 0x00, data));
      };

      for (const [addr, len] of this.recordLayout) {
        emitChunk(addr, this.readBytes(addr, len));
      }

      for (const [baseAddr, payload] of extraRegions) {
        for (let off = 0; off < payload.length; off += 16) {
          emitChunk((baseAddr + off) >>> 0, payload.slice(off, off + 16));
        }
      }

      if (this.startLinearAddr !== null) {
        lines.push(IntelHexImage.formatRecord(0x0000, 0x05, packU32BE(this.startLinearAddr)));
      }
      lines.push(":00000001FF");
      return lines.join("\n") + "\n";
    }
  }

  function buildPatchList(cfg) {
    const invB = 1.0 / cfg.ntc_b_constant;
    const invT0 = 1.0 / (cfg.ntc_t25_c + 273.15);

    return [
      { name: "Flash 시그니처 비교", address: 0x080007fa, expectedOrig: fromHex("312A"), newBytes: encodeCmpImm8(2, cfg.flash_magic_byte), description: `초기화 시그니처 = 0x${cfg.flash_magic_byte.toString(16).toUpperCase().padStart(2, "0")}` },
      { name: "추출 1 시간(b) 초기값", address: 0x080007fe, expectedOrig: fromHex("5022"), newBytes: encodeMovsImm8(2, cfg.param1_dispense1_ds), description: `${(cfg.param1_dispense1_ds / 10).toFixed(1)}초 (${cfg.param1_dispense1_ds})` },
      { name: "추출 2 시간(n) 초기값", address: 0x08000802, expectedOrig: fromHex("5A22"), newBytes: encodeMovsImm8(2, cfg.param2_dispense2_ds), description: `${(cfg.param2_dispense2_ds / 10).toFixed(1)}초 (${cfg.param2_dispense2_ds})` },
      { name: "히터 정지 온도(h) 초기값", address: 0x08000806, expectedOrig: fromHex("5F22"), newBytes: encodeMovsImm8(2, cfg.param3_heat_off_c), description: `${cfg.param3_heat_off_c} °C` },
      { name: "히터 재가동 온도 초기값", address: 0x0800080a, expectedOrig: fromHex("5C22"), newBytes: encodeMovsImm8(2, cfg.param4_heat_on_c), description: `${cfg.param4_heat_on_c} °C` },
      { name: "출수 허용 온도 초기값", address: 0x0800080e, expectedOrig: fromHex("4B22"), newBytes: encodeMovsImm8(2, cfg.param5_ready_init_c), description: `${cfg.param5_ready_init_c} °C` },
      { name: "예비 플래그(Param6)", address: 0x08000812, expectedOrig: fromHex("0122"), newBytes: encodeMovsImm8(2, cfg.param6_flag), description: `${cfg.param6_flag}` },
      { name: "Flash 시그니처 기록", address: 0x08000816, expectedOrig: fromHex("3122"), newBytes: encodeMovsImm8(2, cfg.flash_magic_byte), description: `시그니처 기록 = 0x${cfg.flash_magic_byte.toString(16).toUpperCase().padStart(2, "0")}` },
      { name: "메뉴 저장 시 온도차", address: 0x080010a2, expectedOrig: fromHex("033B"), newBytes: encodeSubsImm8(3, cfg.heater_hysteresis_c), description: `Param4 = Param3 - ${cfg.heater_hysteresis_c} °C` },
      { name: "메뉴 저장 시 출수허용온도", address: 0x080010a6, expectedOrig: fromHex("4623"), newBytes: encodeMovsImm8(3, cfg.param5_ready_save_c), description: `${cfg.param5_ready_save_c} °C` },
      { name: "자동 급수 타임아웃", address: 0x08001194, expectedOrig: fromHex("44F62062"), newBytes: encodeMovwImm16(2, cfg.autofill_timeout_ms), description: `${cfg.autofill_timeout_ms} ms (${(cfg.autofill_timeout_ms / 1000).toFixed(1)}초)` },
      { name: "세척 추출 1(OUT2) 시간", address: 0x080013be, expectedOrig: fromHex("41F28832"), newBytes: encodeMovwImm16(2, cfg.clean_out2_ms), description: `${cfg.clean_out2_ms} ms (${(cfg.clean_out2_ms / 1000).toFixed(1)}초)` },
      { name: "세척 추출 2(OUT5) 추가", address: 0x080013ca, expectedOrig: fromHex("41F27072"), newBytes: encodeMovwImm16(2, cfg.clean_out5_extra_ms), description: `${cfg.clean_out5_extra_ms} ms (총 ${((cfg.clean_out5_extra_ms + 1000) / 1000).toFixed(1)}초)` },
      { name: "버튼 클릭 부저 #1", address: 0x08000f42, expectedOrig: fromHex("3222"), newBytes: encodeMovsImm8(2, cfg.beep_click_ms), description: `${cfg.beep_click_ms} ms` },
      { name: "버튼 클릭 부저 #2", address: 0x08000f98, expectedOrig: fromHex("3222"), newBytes: encodeMovsImm8(2, cfg.beep_click_ms), description: `${cfg.beep_click_ms} ms` },
      { name: "버튼 클릭 부저 #3", address: 0x08000fd8, expectedOrig: fromHex("3222"), newBytes: encodeMovsImm8(2, cfg.beep_click_ms), description: `${cfg.beep_click_ms} ms` },
      { name: "버튼 클릭 부저 #4", address: 0x08001048, expectedOrig: fromHex("3222"), newBytes: encodeMovsImm8(2, cfg.beep_click_ms), description: `${cfg.beep_click_ms} ms` },
      { name: "버튼 클릭 부저 #5", address: 0x080010d4, expectedOrig: fromHex("3222"), newBytes: encodeMovsImm8(2, cfg.beep_click_ms), description: `${cfg.beep_click_ms} ms` },
      { name: "추출 시작 부저 길이", address: 0x080014ae, expectedOrig: fromHex("9620"), newBytes: encodeMovsImm8(0, cfg.beep_start_ms), description: `${cfg.beep_start_ms} ms` },
      { name: "완료 부저 반복 횟수", address: 0x0800151c, expectedOrig: fromHex("022B"), newBytes: encodeCmpImm8(3, cfg.beep_done_count - 1), description: `${cfg.beep_done_count} 회 (cmp #${cfg.beep_done_count - 1})` },
      { name: "h 메뉴 최고 온도 제한", address: 0x08000ff8, expectedOrig: fromHex("5E2B"), newBytes: encodeCmpImm8(3, cfg.menu3_max_temp_c - 1), description: `최대 ${cfg.menu3_max_temp_c} °C` },
      { name: "h 메뉴 최저 온도 제한", address: 0x0800106a, expectedOrig: fromHex("3C2B"), newBytes: encodeCmpImm8(3, cfg.menu3_min_temp_c), description: `최소 ${cfg.menu3_min_temp_c} °C` },
      { name: "n 메뉴 최소 시간 제한", address: 0x08001064, expectedOrig: fromHex("0A2B"), newBytes: encodeCmpImm8(3, cfg.menu2_min_ds), description: `최소 ${(cfg.menu2_min_ds / 10).toFixed(1)}초` },
      { name: "ADC 평균 샘플 횟수", address: 0x08000a48, expectedOrig: fromHex("1020"), newBytes: encodeMovsImm8(0, cfg.adc_sample_count), description: `${cfg.adc_sample_count} 회` },
      { name: "NTC 기준전압 (Vref)", address: 0x080009dc, expectedOrig: fromHex("33335340"), newBytes: encodeF32(cfg.ntc_vref_v), description: `${cfg.ntc_vref_v} V` },
      { name: "NTC 기준/분압 저항 (R25)", address: 0x080009e0, expectedOrig: fromHex("00401C46"), newBytes: encodeF32(cfg.ntc_r25_ohm), description: `${cfg.ntc_r25_ohm.toFixed(1)} Ω` },
      { name: "NTC 1/B 상수", address: 0x080009e4, expectedOrig: fromHex("2CBB8439"), newBytes: encodeF32(invB), description: `B=${cfg.ntc_b_constant} K (1/B=${invB.toFixed(8)})` },
      { name: "NTC 1/T0 상수", address: 0x080009e8, expectedOrig: fromHex("0FCF5B3B"), newBytes: encodeF32(invT0), description: `T25=${cfg.ntc_t25_c} °C (1/T0=${invT0.toFixed(8)})` },
    ];
  }

  function buildSettingsPageBytes(cfg) {
    const buf = new ArrayBuffer(16);
    const dv = new DataView(buf);
    dv.setUint8(0, cfg.flash_magic_byte);
    dv.setUint8(1, 0x00);
    dv.setUint16(2, cfg.param1_dispense1_ds, true);
    dv.setUint16(4, cfg.param2_dispense2_ds, true);
    dv.setUint16(6, cfg.param3_heat_off_c, true);
    dv.setUint16(8, cfg.param4_heat_on_c, true);
    dv.setUint16(10, cfg.param5_ready_init_c, true);
    dv.setUint8(12, cfg.param6_flag);
    dv.setUint8(13, 0x00);
    dv.setUint8(14, 0xff);
    dv.setUint8(15, 0xff);
    return new Uint8Array(buf);
  }

  function calcNtcTemperature(adcVal, cfg) {
    const v = (adcVal / 4095.0) * cfg.ntc_vref_v;
    if (v >= cfg.ntc_vref_v || v <= 0.0) return -273.15;
    const r = (v * cfg.ntc_r25_ohm) / (cfg.ntc_vref_v - v);
    const invT =
      1.0 / (cfg.ntc_t25_c + 273.15) + (1.0 / cfg.ntc_b_constant) * Math.log(r / cfg.ntc_r25_ohm);
    return 1.0 / invT - 273.15;
  }

  function compilePatchedHex(baseHexText, cfg) {
    const errs = validateConfig(cfg);
    if (errs.length > 0) {
      throw new Error(errs.join("\n"));
    }

    const img = IntelHexImage.parse(baseHexText);
    const patches = buildPatchList(cfg);
    const changed = [];

    for (const p of patches) {
      const actual = img.readBytes(p.address, p.expectedOrig.length);
      if (!bytesEqual(actual, p.expectedOrig)) {
        throw new Error(
          `원본 HEX 불일치 [${p.name} @ 0x${p.address.toString(16).toUpperCase()}]: 예상=${toHex(
            p.expectedOrig
          )}, 실제=${toHex(actual)}`
        );
      }
    }

    for (const p of patches) {
      if (!bytesEqual(p.newBytes, p.expectedOrig)) {
        img.writeBytes(p.address, p.newBytes);
        changed.push(p);
      }
    }

    const extraRegions = [];
    if (cfg.include_settings_page) {
      extraRegions.push([SETTINGS_PAGE_ADDR, buildSettingsPageBytes(cfg)]);
    }

    const hexText = img.toHexString(extraRegions);

    // 생성 결과 자체 검증
    const verifyImg = IntelHexImage.parse(hexText);
    for (const p of patches) {
      const got = verifyImg.readBytes(p.address, p.newBytes.length);
      if (!bytesEqual(got, p.newBytes)) {
        throw new Error(`생성된 HEX 검증 실패 @ 0x${p.address.toString(16).toUpperCase()}`);
      }
    }
    if (cfg.include_settings_page) {
      const gotPage = verifyImg.readBytes(SETTINGS_PAGE_ADDR, 16);
      if (!bytesEqual(gotPage, buildSettingsPageBytes(cfg))) {
        throw new Error("0x0800F000 설정 페이지 검증 실패");
      }
    }

    return {
      hexText,
      changed,
      totalLines: hexText.trim().split("\n").length,
    };
  }

  const api = {
    SETTINGS_PAGE_ADDR,
    toHex,
    fromHex,
    bytesEqual,
    defaultConfig,
    validateConfig,
    IntelHexImage,
    buildPatchList,
    buildSettingsPageBytes,
    calcNtcTemperature,
    compilePatchedHex,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  } else {
    global.MisoHexPatcher = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
