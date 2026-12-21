# -*- coding: utf-8 -*-
"""
MISOControl.hex 바이너리 패치 & Intel HEX 생성 엔진
- 원본 MISOControl.hex(STM32F103xB)의 기계어 즉시값(Thumb/Thumb-2),
  NTC float32 리터럴 풀, 그리고 선택적 Flash 설정 페이지(0x0800F000)를
  정확하게 패치하고 체크섬을 재계산하여 즉시 플래싱 가능한 Intel HEX를 생성합니다.
"""

from __future__ import annotations

import json
import math
import struct
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List, Tuple


FLASH_BASE = 0x08000000
SETTINGS_PAGE_ADDR = 0x0800F000


def encode_movs_imm8(rd: int, imm8: int) -> bytes:
    if not (0 <= rd <= 7 and 0 <= imm8 <= 0xFF):
        raise ValueError(f"movs 범위 초과: r{rd}, #{imm8}")
    hw = 0x2000 | (rd << 8) | imm8
    return struct.pack("<H", hw)


def encode_cmp_imm8(rn: int, imm8: int) -> bytes:
    if not (0 <= rn <= 7 and 0 <= imm8 <= 0xFF):
        raise ValueError(f"cmp 범위 초과: r{rn}, #{imm8}")
    hw = 0x2800 | (rn << 8) | imm8
    return struct.pack("<H", hw)


def encode_subs_imm8(rd: int, imm8: int) -> bytes:
    if not (0 <= rd <= 7 and 0 <= imm8 <= 0xFF):
        raise ValueError(f"subs 범위 초과: r{rd}, #{imm8}")
    hw = 0x3800 | (rd << 8) | imm8
    return struct.pack("<H", hw)


def encode_movw_imm16(rd: int, imm16: int) -> bytes:
    """Thumb-2 T3 encoding: MOVW Rd, #imm16"""
    if not (0 <= rd <= 12 and 0 <= imm16 <= 0xFFFF):
        raise ValueError(f"movw 범위 초과: r{rd}, #{imm16}")
    i = (imm16 >> 11) & 1
    imm4 = (imm16 >> 12) & 0xF
    imm3 = (imm16 >> 8) & 0x7
    imm8 = imm16 & 0xFF
    hw1 = 0xF240 | (i << 10) | imm4
    hw2 = (imm3 << 12) | (rd << 8) | imm8
    return struct.pack("<HH", hw1, hw2)


def encode_f32(value: float) -> bytes:
    return struct.pack("<f", float(value))


@dataclass
class MisoConfig:
    # 1. 기본 운전 / Flash 설정값
    param1_dispense1_ds: int = 80       # b 메뉴: 추출 1(원액) 시간 (0.1초 단위, 기본 80 = 8.0초)
    param2_dispense2_ds: int = 90       # n 메뉴: 추출 2(온수) 총 시간 (0.1초 단위, 기본 90 = 9.0초)
    param3_heat_off_c: int = 95         # h 메뉴: 히터 정지 상한 온도 (°C)
    param4_heat_on_c: int = 92          # 히터 재가동 하한 온도 (°C)
    param5_ready_init_c: int = 75       # 출수 허용 최소 온도 초기값 (°C)
    param5_ready_save_c: int = 70       # 메뉴 저장 시 기록되는 출수 허용 최소 온도 (°C)
    heater_hysteresis_c: int = 3        # 메뉴 저장 시 히터 온도차 (Param4 = Param3 - Hyst)
    param6_flag: int = 1                # 예비 플래그 (0 또는 1)
    flash_magic_byte: int = 0x31        # Flash 초기화 시그니처 (기본 0x31)
    include_settings_page: bool = True  # 0x0800F000 설정 페이지 HEX 직접 포함 여부

    # 2. 타이밍 / 세척 / 부저 / 메뉴 범위
    autofill_timeout_ms: int = 20000    # 자동 급수 최대 보호 시간 (ms)
    clean_out2_ms: int = 5000           # 세척 모드 추출 1(OUT[2]) 시간 (ms)
    clean_out5_extra_ms: int = 6000     # 세척 모드 추출 2(OUT[5]) 추가 시간 (ms, 선행 1초 별도)
    beep_click_ms: int = 50             # 버튼 클릭 부저 길이 (ms)
    beep_start_ms: int = 150            # 추출 시작 부저 길이 (ms)
    beep_done_count: int = 3            # 완료 부저 반복 횟수 (회)
    menu3_min_temp_c: int = 60          # h 메뉴 설정 가능 최저 온도 (°C)
    menu3_max_temp_c: int = 95          # h 메뉴 설정 가능 최고 온도 (°C)
    menu2_min_ds: int = 10              # n 메뉴 설정 가능 최소 시간 (0.1초)

    # 3. NTC 온도 센서 보정
    ntc_vref_v: float = 3.3             # ADC 기준 전압 (V)
    ntc_r25_ohm: float = 10000.0        # 분압 저항 및 25°C 기준 NTC 저항 (Ω)
    ntc_b_constant: float = 3950.0      # NTC B-상수 (K)
    ntc_t25_c: float = 25.0             # 기준 온도 (°C)
    adc_sample_count: int = 16          # ADC 평균 샘플 횟수 (회)

    def validate(self) -> List[str]:
        errs: List[str] = []
        if not (1 <= self.param1_dispense1_ds <= 99):
            errs.append("추출 1 시간(b)은 1 ~ 99 (0.1초 ~ 9.9초) 범위여야 합니다.")
        if not (10 <= self.param2_dispense2_ds <= 99):
            errs.append("추출 2 시간(n)은 10 ~ 99 (1.0초 ~ 9.9초) 범위여야 합니다.")
        if self.param2_dispense2_ds < self.param1_dispense1_ds:
            errs.append("추출 2(온수) 시간은 추출 1(원액) 시간 이상으로 설정하는 것을 권장합니다.")
        if not (40 <= self.param3_heat_off_c <= 99):
            errs.append("히터 정지 온도(h)는 40 ~ 99 °C 범위여야 합니다.")
        if not (35 <= self.param4_heat_on_c < self.param3_heat_off_c):
            errs.append("히터 재가동 온도는 35°C 이상이며 히터 정지 온도보다 낮아야 합니다.")
        if not (30 <= self.param5_ready_init_c <= 95):
            errs.append("출수 허용 온도(초기값)는 30 ~ 95 °C 범위여야 합니다.")
        if not (30 <= self.param5_ready_save_c <= 95):
            errs.append("출수 허용 온도(저장 시)는 30 ~ 95 °C 범위여야 합니다.")
        if not (1 <= self.heater_hysteresis_c <= 15):
            errs.append("히터 온도차(히스테리시스)는 1 ~ 15 °C 범위여야 합니다.")
        if self.param6_flag not in (0, 1):
            errs.append("예비 플래그(Param6)는 0 또는 1이어야 합니다.")
        if not (1 <= self.flash_magic_byte <= 0xFE):
            errs.append("Flash 시그니처는 0x01 ~ 0xFE 범위여야 합니다.")
        if not (1000 <= self.autofill_timeout_ms <= 60000):
            errs.append("자동 급수 타임아웃은 1,000 ~ 60,000 ms 범위여야 합니다.")
        if not (1000 <= self.clean_out2_ms <= 30000):
            errs.append("세척 추출 1 시간은 1,000 ~ 30,000 ms 범위여야 합니다.")
        if not (1000 <= self.clean_out5_extra_ms <= 30000):
            errs.append("세척 추출 2 추가 시간은 1,000 ~ 30,000 ms 범위여야 합니다.")
        if not (10 <= self.beep_click_ms <= 250):
            errs.append("버튼 클릭음 길이는 10 ~ 250 ms 범위여야 합니다.")
        if not (20 <= self.beep_start_ms <= 250):
            errs.append("추출 시작음 길이는 20 ~ 250 ms 범위여야 합니다.")
        if not (1 <= self.beep_done_count <= 10):
            errs.append("완료음 반복 횟수는 1 ~ 10 회 범위여야 합니다.")
        if not (30 <= self.menu3_min_temp_c < self.menu3_max_temp_c <= 99):
            errs.append("메뉴 온도 하한/상한은 30 ≤ 하한 < 상한 ≤ 99 °C 범위여야 합니다.")
        if not (1 <= self.menu2_min_ds <= 50):
            errs.append("메뉴 2 최소 시간은 1 ~ 50 (0.1초 ~ 5.0초) 범위여야 합니다.")
        if not (2.5 <= self.ntc_vref_v <= 5.5):
            errs.append("기준 전압(Vref)은 2.5 ~ 5.5 V 범위여야 합니다.")
        if not (1000.0 <= self.ntc_r25_ohm <= 200000.0):
            errs.append("NTC 기준/분압 저항은 1,000 ~ 200,000 Ω 범위여야 합니다.")
        if not (2000.0 <= self.ntc_b_constant <= 6000.0):
            errs.append("NTC B-상수는 2,000 ~ 6,000 K 범위여야 합니다.")
        if not (0.0 <= self.ntc_t25_c <= 50.0):
            errs.append("NTC 기준 온도는 0 ~ 50 °C 범위여야 합니다.")
        if not (1 <= self.adc_sample_count <= 64):
            errs.append("ADC 평균 샘플 횟수는 1 ~ 64 회 범위여야 합니다.")
        return errs

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "MisoConfig":
        defaults = asdict(cls())
        merged = {k: data.get(k, v) for k, v in defaults.items()}
        return cls(**merged)


@dataclass
class PatchEntry:
    name: str
    address: int
    expected_orig: bytes
    new_bytes: bytes
    description: str


class IntelHexImage:
    """Intel HEX 파싱 · 검증 · 패치 · 직렬화 클래스"""

    def __init__(self) -> None:
        self.memory: Dict[int, int] = {}
        self.start_linear_addr: int | None = None
        self.record_layout: List[Tuple[int, int]] = []  # (addr, length) 원본 레코드 구조 보존

    @classmethod
    def load(cls, path: str | Path) -> "IntelHexImage":
        img = cls()
        upper_addr = 0
        with open(path, "r", encoding="ascii") as f:
            for lineno, raw_line in enumerate(f, 1):
                line = raw_line.strip()
                if not line:
                    continue
                if not line.startswith(":"):
                    raise ValueError(f"{lineno}행: Intel HEX 시작 문자(':')가 없습니다.")
                raw = bytes.fromhex(line[1:])
                byte_count = raw[0]
                addr = (raw[1] << 8) | raw[2]
                rec_type = raw[3]
                data = raw[4 : 4 + byte_count]
                checksum = raw[4 + byte_count]
                calc = (-sum(raw[:-1])) & 0xFF
                if calc != checksum:
                    raise ValueError(
                        f"{lineno}행: 체크섬 불일치 (파일=0x{checksum:02X}, 계산=0x{calc:02X})"
                    )
                if rec_type == 0x00:
                    full_addr = upper_addr + addr
                    img.record_layout.append((full_addr, byte_count))
                    for i, b in enumerate(data):
                        img.memory[full_addr + i] = b
                elif rec_type == 0x04:
                    upper_addr = struct.unpack(">H", data)[0] << 16
                elif rec_type == 0x05:
                    img.start_linear_addr = struct.unpack(">I", data)[0]
                elif rec_type == 0x01:
                    break
        return img

    def read_bytes(self, addr: int, length: int) -> bytes:
        return bytes(self.memory[addr + i] for i in range(length))

    def write_bytes(self, addr: int, data: bytes) -> None:
        for i, b in enumerate(data):
            self.memory[addr + i] = b

    @staticmethod
    def _format_record(addr16: int, rec_type: int, data: bytes) -> str:
        header = bytes([len(data), (addr16 >> 8) & 0xFF, addr16 & 0xFF, rec_type]) + data
        cs = (-sum(header)) & 0xFF
        return ":" + header.hex().upper() + f"{cs:02X}"

    def to_hex_string(self, extra_regions: List[Tuple[int, bytes]] | None = None) -> str:
        lines: List[str] = []
        current_upper: int | None = None

        def emit_chunk(full_addr: int, data: bytes) -> None:
            nonlocal current_upper
            upper = (full_addr >> 16) & 0xFFFF
            if upper != current_upper:
                lines.append(self._format_record(0x0000, 0x04, struct.pack(">H", upper)))
                current_upper = upper
            lines.append(self._format_record(full_addr & 0xFFFF, 0x00, data))

        # 1. 원본 레코드 레이아웃을 그대로 유지하며 패치된 바이트 출력
        for addr, length in self.record_layout:
            emit_chunk(addr, self.read_bytes(addr, length))

        # 2. 추가 영역 (예: 0x0800F000 Flash 설정 페이지) 출력
        if extra_regions:
            for base_addr, payload in extra_regions:
                for off in range(0, len(payload), 16):
                    emit_chunk(base_addr + off, payload[off : off + 16])

        # 3. Start Linear Address & EOF
        if self.start_linear_addr is not None:
            lines.append(
                self._format_record(0x0000, 0x05, struct.pack(">I", self.start_linear_addr))
            )
        lines.append(":00000001FF")
        return "\n".join(lines) + "\n"


def build_patch_list(cfg: MisoConfig) -> List[PatchEntry]:
    """MisoConfig 설정을 기반으로 모든 바이너리 패치 항목 생성"""
    inv_b = 1.0 / cfg.ntc_b_constant
    inv_t0 = 1.0 / (cfg.ntc_t25_c + 273.15)

    patches: List[PatchEntry] = [
        PatchEntry("Flash 시그니처 비교", 0x080007FA, bytes.fromhex("312A"), encode_cmp_imm8(2, cfg.flash_magic_byte), f"초기화 시그니처 = 0x{cfg.flash_magic_byte:02X}"),
        PatchEntry("추출 1 시간(b) 초기값", 0x080007FE, bytes.fromhex("5022"), encode_movs_imm8(2, cfg.param1_dispense1_ds), f"{cfg.param1_dispense1_ds/10:.1f}초 ({cfg.param1_dispense1_ds})"),
        PatchEntry("추출 2 시간(n) 초기값", 0x08000802, bytes.fromhex("5A22"), encode_movs_imm8(2, cfg.param2_dispense2_ds), f"{cfg.param2_dispense2_ds/10:.1f}초 ({cfg.param2_dispense2_ds})"),
        PatchEntry("히터 정지 온도(h) 초기값", 0x08000806, bytes.fromhex("5F22"), encode_movs_imm8(2, cfg.param3_heat_off_c), f"{cfg.param3_heat_off_c} °C"),
        PatchEntry("히터 재가동 온도 초기값", 0x0800080A, bytes.fromhex("5C22"), encode_movs_imm8(2, cfg.param4_heat_on_c), f"{cfg.param4_heat_on_c} °C"),
        PatchEntry("출수 허용 온도 초기값", 0x0800080E, bytes.fromhex("4B22"), encode_movs_imm8(2, cfg.param5_ready_init_c), f"{cfg.param5_ready_init_c} °C"),
        PatchEntry("예비 플래그(Param6)", 0x08000812, bytes.fromhex("0122"), encode_movs_imm8(2, cfg.param6_flag), f"{cfg.param6_flag}"),
        PatchEntry("Flash 시그니처 기록", 0x08000816, bytes.fromhex("3122"), encode_movs_imm8(2, cfg.flash_magic_byte), f"시그니처 기록 = 0x{cfg.flash_magic_byte:02X}"),
        PatchEntry("메뉴 저장 시 온도차", 0x080010A2, bytes.fromhex("033B"), encode_subs_imm8(3, cfg.heater_hysteresis_c), f"Param4 = Param3 - {cfg.heater_hysteresis_c} °C"),
        PatchEntry("메뉴 저장 시 출수허용온도", 0x080010A6, bytes.fromhex("4623"), encode_movs_imm8(3, cfg.param5_ready_save_c), f"{cfg.param5_ready_save_c} °C"),
        PatchEntry("자동 급수 타임아웃", 0x08001194, bytes.fromhex("44F62062"), encode_movw_imm16(2, cfg.autofill_timeout_ms), f"{cfg.autofill_timeout_ms} ms ({cfg.autofill_timeout_ms/1000:.1f}초)"),
        PatchEntry("세척 추출 1(OUT2) 시간", 0x080013BE, bytes.fromhex("41F28832"), encode_movw_imm16(2, cfg.clean_out2_ms), f"{cfg.clean_out2_ms} ms ({cfg.clean_out2_ms/1000:.1f}초)"),
        PatchEntry("세척 추출 2(OUT5) 추가", 0x080013CA, bytes.fromhex("41F27072"), encode_movw_imm16(2, cfg.clean_out5_extra_ms), f"{cfg.clean_out5_extra_ms} ms (선행 1초 포함 총 {(cfg.clean_out5_extra_ms+1000)/1000:.1f}초)"),
        PatchEntry("버튼 클릭 부저 #1", 0x08000F42, bytes.fromhex("3222"), encode_movs_imm8(2, cfg.beep_click_ms), f"{cfg.beep_click_ms} ms"),
        PatchEntry("버튼 클릭 부저 #2", 0x08000F98, bytes.fromhex("3222"), encode_movs_imm8(2, cfg.beep_click_ms), f"{cfg.beep_click_ms} ms"),
        PatchEntry("버튼 클릭 부저 #3", 0x08000FD8, bytes.fromhex("3222"), encode_movs_imm8(2, cfg.beep_click_ms), f"{cfg.beep_click_ms} ms"),
        PatchEntry("버튼 클릭 부저 #4", 0x08001048, bytes.fromhex("3222"), encode_movs_imm8(2, cfg.beep_click_ms), f"{cfg.beep_click_ms} ms"),
        PatchEntry("버튼 클릭 부저 #5", 0x080010D4, bytes.fromhex("3222"), encode_movs_imm8(2, cfg.beep_click_ms), f"{cfg.beep_click_ms} ms"),
        PatchEntry("추출 시작 부저 길이", 0x080014AE, bytes.fromhex("9620"), encode_movs_imm8(0, cfg.beep_start_ms), f"{cfg.beep_start_ms} ms"),
        PatchEntry("완료 부저 반복 횟수", 0x0800151C, bytes.fromhex("022B"), encode_cmp_imm8(3, cfg.beep_done_count - 1), f"{cfg.beep_done_count} 회 (cmp #{cfg.beep_done_count - 1})"),
        PatchEntry("h 메뉴 최고 온도 제한", 0x08000FF8, bytes.fromhex("5E2B"), encode_cmp_imm8(3, cfg.menu3_max_temp_c - 1), f"최대 {cfg.menu3_max_temp_c} °C"),
        PatchEntry("h 메뉴 최저 온도 제한", 0x0800106A, bytes.fromhex("3C2B"), encode_cmp_imm8(3, cfg.menu3_min_temp_c), f"최소 {cfg.menu3_min_temp_c} °C"),
        PatchEntry("n 메뉴 최소 시간 제한", 0x08001064, bytes.fromhex("0A2B"), encode_cmp_imm8(3, cfg.menu2_min_ds), f"최소 {cfg.menu2_min_ds/10:.1f}초"),
        PatchEntry("ADC 평균 샘플 횟수", 0x08000A48, bytes.fromhex("1020"), encode_movs_imm8(0, cfg.adc_sample_count), f"{cfg.adc_sample_count} 회"),
        PatchEntry("NTC 기준전압 (Vref)", 0x080009DC, bytes.fromhex("33335340"), encode_f32(cfg.ntc_vref_v), f"{cfg.ntc_vref_v:.4g} V"),
        PatchEntry("NTC 기준/분압 저항 (R25)", 0x080009E0, bytes.fromhex("00401C46"), encode_f32(cfg.ntc_r25_ohm), f"{cfg.ntc_r25_ohm:.1f} Ω"),
        PatchEntry("NTC 1/B 상수", 0x080009E4, bytes.fromhex("2CBB8439"), encode_f32(inv_b), f"B={cfg.ntc_b_constant:.1f} K (1/B={inv_b:.8f})"),
        PatchEntry("NTC 1/T0 상수", 0x080009E8, bytes.fromhex("0FCF5B3B"), encode_f32(inv_t0), f"T25={cfg.ntc_t25_c:.2f} °C (1/T0={inv_t0:.8f})"),
    ]
    return patches


def build_settings_page_bytes(cfg: MisoConfig) -> bytes:
    """0x0800F000 Flash 설정 페이지용 16바이트 구조체 생성"""
    # struct { u8 magic; u8 pad; u16 p1; u16 p2; u16 p3; u16 p4; u16 p5; u8 p6; u8 pad[3]; }
    return struct.pack(
        "<BBHHHHHBBBB",
        cfg.flash_magic_byte,
        0x00,
        cfg.param1_dispense1_ds,
        cfg.param2_dispense2_ds,
        cfg.param3_heat_off_c,
        cfg.param4_heat_on_c,
        cfg.param5_ready_init_c,
        cfg.param6_flag,
        0x00,
        0xFF,
        0xFF,
    )


def calc_ntc_temperature(adc_val: int, cfg: MisoConfig) -> float:
    """펌웨어(0x08000974)와 동일한 NTC 온도 환산 시뮬레이션"""
    v = (float(adc_val) / 4095.0) * cfg.ntc_vref_v
    if v >= cfg.ntc_vref_v or v <= 0.0:
        return -273.15
    r = (v * cfg.ntc_r25_ohm) / (cfg.ntc_vref_v - v)
    inv_t = (1.0 / (cfg.ntc_t25_c + 273.15)) + (1.0 / cfg.ntc_b_constant) * math.log(r / cfg.ntc_r25_ohm)
    return (1.0 / inv_t) - 273.15


def compile_patched_hex(
    base_hex_path: str | Path,
    output_hex_path: str | Path,
    cfg: MisoConfig,
) -> Tuple[List[PatchEntry], int]:
    """
    원본 MISOControl.hex를 검증·패치하고 새 HEX 파일로 출력합니다.
    반환값: (실제 변경된 PatchEntry 목록, 생성된 HEX 총 행 수)
    """
    errors = cfg.validate()
    if errors:
        raise ValueError("\n".join(errors))

    img = IntelHexImage.load(base_hex_path)
    patches = build_patch_list(cfg)
    changed: List[PatchEntry] = []

    # 1. 원본 HEX 시그니처 및 바이트 무결성 검증
    for p in patches:
        actual = img.read_bytes(p.address, len(p.expected_orig))
        if actual != p.expected_orig:
            raise ValueError(
                f"원본 HEX 불일치 [{p.name} @ 0x{p.address:08X}]: "
                f"예상={p.expected_orig.hex().upper()}, 실제={actual.hex().upper()}\n"
                f"올바른 원본 MISOControl.hex 파일인지 확인하십시오."
            )

    # 2. 패치 적용
    for p in patches:
        if p.new_bytes != p.expected_orig:
            img.write_bytes(p.address, p.new_bytes)
            changed.append(p)

    extra_regions = []
    if cfg.include_settings_page:
        extra_regions.append((SETTINGS_PAGE_ADDR, build_settings_page_bytes(cfg)))

    hex_text = img.to_hex_string(extra_regions=extra_regions)
    out_path = Path(output_hex_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(hex_text, encoding="ascii")

    # 3. 생성된 HEX 다시 읽어 체크섬·내용 자체 검증
    verify_img = IntelHexImage.load(out_path)
    for p in patches:
        got = verify_img.read_bytes(p.address, len(p.new_bytes))
        if got != p.new_bytes:
            raise RuntimeError(f"생성된 HEX 검증 실패 @ 0x{p.address:08X}")
    if cfg.include_settings_page:
        got_page = verify_img.read_bytes(SETTINGS_PAGE_ADDR, 16)
        if got_page != build_settings_page_bytes(cfg):
            raise RuntimeError("0x0800F000 설정 페이지 검증 실패")

    return changed, len(hex_text.splitlines())


def save_config_json(path: str | Path, cfg: MisoConfig) -> None:
    Path(path).write_text(
        json.dumps(cfg.to_dict(), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def load_config_json(path: str | Path) -> MisoConfig:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return MisoConfig.from_dict(data)
