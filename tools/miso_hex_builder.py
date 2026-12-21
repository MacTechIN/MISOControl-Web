# -*- coding: utf-8 -*-
"""
MISOControl HEX 파라미터 빌더 (Windows Python 독립 GUI)
- Python 표준 라이브러리(tkinter)만 사용하여 추가 설치 없이 즉시 실행됩니다.
- 펌웨어의 운전/온도/타이밍/세척/부저/NTC 변수를 화면에서 편집하고,
  JSON으로 저장/불러오기 및 즉시 플래싱 가능한 Intel HEX 파일로 빌드합니다.
"""

from __future__ import annotations

import os
import sys
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any, Dict, List, Tuple

# 같은 폴더의 hex_patcher 임포트 지원
SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from hex_patcher import (  # noqa: E402
    SETTINGS_PAGE_ADDR,
    MisoConfig,
    build_patch_list,
    build_settings_page_bytes,
    calc_ntc_temperature,
    compile_patched_hex,
    load_config_json,
    save_config_json,
)


class MisoHexBuilderApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("MISOControl 펌웨어 변수 편집 및 HEX 빌더")
        self.geometry("980x760")
        self.minsize(900, 680)
        self.configure(bg="#f4f7fb")

        self._setup_style()

        default_base = PROJECT_ROOT / "MISOControl.hex"
        self.base_hex_var = tk.StringVar(
            value=str(default_base) if default_base.exists() else ""
        )
        default_out = PROJECT_ROOT / "results" / f"MISOControl_custom_{datetime.now().strftime('%y%m%d')}.hex"
        self.out_hex_var = tk.StringVar(value=str(default_out))

        self.field_vars: Dict[str, tk.Variable] = {}
        self._build_ui()
        self._load_config_to_ui(MisoConfig())
        self._refresh_diff_preview()
        self._update_ntc_preview()

    def _setup_style(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TFrame", background="#f4f7fb")
        style.configure("Card.TFrame", background="#ffffff")
        style.configure("TLabel", background="#f4f7fb", foreground="#1e293b", font=("맑은 고딕", 10))
        style.configure("Card.TLabel", background="#ffffff", foreground="#1e293b", font=("맑은 고딕", 10))
        style.configure("Hint.TLabel", background="#ffffff", foreground="#64748b", font=("맑은 고딕", 9))
        style.configure("Header.TLabel", background="#1e3a8a", foreground="#ffffff", font=("맑은 고딕", 14, "bold"))
        style.configure("SubHeader.TLabel", background="#1e3a8a", foreground="#dbeafe", font=("맑은 고딕", 9))
        style.configure("Primary.TButton", font=("맑은 고딕", 10, "bold"), padding=(14, 8))
        style.configure("TButton", font=("맑은 고딕", 9), padding=(10, 6))
        style.configure("TNotebook.Tab", font=("맑은 고딕", 10, "bold"), padding=(14, 7))
        style.configure("TLabelframe", background="#ffffff")
        style.configure("TLabelframe.Label", background="#ffffff", foreground="#1d4ed8", font=("맑은 고딕", 10, "bold"))

    def _build_ui(self) -> None:
        # 1. 상단 타이틀 배너
        banner = tk.Frame(self, bg="#1e3a8a", padx=18, pady=12)
        banner.pack(fill="x")
        ttk.Label(banner, text="MISOControl 펌웨어 변수 편집 및 HEX 빌더", style="Header.TLabel").pack(anchor="w")
        ttk.Label(
            banner,
            text="STM32F103xB (MISOControl.hex) 제어 변수 수정 · JSON 설정 저장 · 체크섬 자동 계산 HEX 컴파일(바이너리 패치)",
            style="SubHeader.TLabel",
        ).pack(anchor="w", pady=(2, 0))

        # 2. 파일 경로 영역
        path_frame = ttk.LabelFrame(self, text="입출력 HEX 파일 경로", padding=(12, 8))
        path_frame.pack(fill="x", padx=14, pady=(10, 6))

        row0 = ttk.Frame(path_frame, style="Card.TFrame")
        row0.pack(fill="x", pady=2)
        ttk.Label(row0, text="원본 HEX 파일:", width=15, style="Card.TLabel").pack(side="left")
        ttk.Entry(row0, textvariable=self.base_hex_var).pack(side="left", fill="x", expand=True, padx=6)
        ttk.Button(row0, text="찾아보기...", command=self._browse_base_hex).pack(side="left")

        row1 = ttk.Frame(path_frame, style="Card.TFrame")
        row1.pack(fill="x", pady=2)
        ttk.Label(row1, text="출력 HEX 파일:", width=15, style="Card.TLabel").pack(side="left")
        ttk.Entry(row1, textvariable=self.out_hex_var).pack(side="left", fill="x", expand=True, padx=6)
        ttk.Button(row1, text="저장 위치...", command=self._browse_out_hex).pack(side="left")

        # 3. 중앙 탭 영역
        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True, padx=14, pady=6)

        tab1 = ttk.Frame(notebook, style="Card.TFrame", padding=14)
        tab2 = ttk.Frame(notebook, style="Card.TFrame", padding=14)
        tab3 = ttk.Frame(notebook, style="Card.TFrame", padding=14)
        tab4 = ttk.Frame(notebook, style="Card.TFrame", padding=14)

        notebook.add(tab1, text=" 1. 기본 운전 · 온도 설정 ")
        notebook.add(tab2, text=" 2. 타이밍 · 세척 · 부저 · 제한 ")
        notebook.add(tab3, text=" 3. NTC 온도 센서 보정 ")
        notebook.add(tab4, text=" 4. 변경 바이트 미리보기 (Diff) ")

        self._build_tab1(tab1)
        self._build_tab2(tab2)
        self._build_tab3(tab3)
        self._build_tab4(tab4)

        # 4. 하단 실행 버튼바 및 상태 표시줄
        btn_bar = ttk.Frame(self, padding=(14, 6))
        btn_bar.pack(fill="x")

        ttk.Button(btn_bar, text="설정 불러오기 (JSON)", command=self._on_load_json).pack(side="left", padx=(0, 6))
        ttk.Button(btn_bar, text="설정 저장 (JSON)", command=self._on_save_json).pack(side="left", padx=(0, 6))
        ttk.Button(btn_bar, text="공장 초기값 복원", command=self._on_reset_defaults).pack(side="left", padx=(0, 6))
        ttk.Button(btn_bar, text="변경 미리보기 갱신", command=self._refresh_diff_preview).pack(side="left")

        ttk.Button(
            btn_bar,
            text="HEX 파일로 컴파일 (생성)",
            style="Primary.TButton",
            command=self._on_compile_hex,
        ).pack(side="right")

        self.status_var = tk.StringVar(value="준비 완료: 변수를 수정한 뒤 [HEX 파일로 컴파일 (생성)] 버튼을 누르십시오.")
        status_bar = tk.Label(
            self,
            textvariable=self.status_var,
            anchor="w",
            bg="#e2e8f0",
            fg="#0f172a",
            font=("맑은 고딕", 9),
            padx=12,
            pady=5,
        )
        status_bar.pack(fill="x", side="bottom")

    def _add_field_rows(
        self,
        parent: ttk.Frame,
        specs: List[Tuple[str, str, str, str, str]],
    ) -> None:
        """(key, label, unit, range_text, desc) 목록을 표 형태로 배치"""
        header = ttk.Frame(parent, style="Card.TFrame")
        header.pack(fill="x", pady=(0, 6))
        ttk.Label(header, text="항목 이름", width=26, style="Card.TLabel", font=("맑은 고딕", 9, "bold")).pack(side="left")
        ttk.Label(header, text="설정값", width=13, style="Card.TLabel", font=("맑은 고딕", 9, "bold")).pack(side="left")
        ttk.Label(header, text="단위 / 범위", width=18, style="Card.TLabel", font=("맑은 고딕", 9, "bold")).pack(side="left")
        ttk.Label(header, text="쉬운 설명", style="Card.TLabel", font=("맑은 고딕", 9, "bold")).pack(side="left")
        ttk.Separator(parent, orient="horizontal").pack(fill="x", pady=(0, 6))

        for key, label, unit_range, kind, desc in specs:
            row = ttk.Frame(parent, style="Card.TFrame")
            row.pack(fill="x", pady=4)
            ttk.Label(row, text=label, width=26, style="Card.TLabel").pack(side="left")
            var = tk.StringVar()
            self.field_vars[key] = var
            entry = ttk.Entry(row, textvariable=var, width=12, justify="right")
            entry.pack(side="left", padx=(0, 8))
            entry.bind("<FocusOut>", lambda _e: self._on_any_change())
            ttk.Label(row, text=unit_range, width=18, style="Hint.TLabel").pack(side="left")
            ttk.Label(row, text=desc, style="Hint.TLabel").pack(side="left", fill="x", expand=True)

    def _build_tab1(self, parent: ttk.Frame) -> None:
        specs = [
            ("param1_dispense1_ds", "추출 1 시간 (b 메뉴 · 원액)", "0.1초 (1~99)", "int", "PA15(OUT2) 가동 시간. 80 입력 시 8.0초"),
            ("param2_dispense2_ds", "추출 2 총 시간 (n 메뉴 · 온수)", "0.1초 (10~99)", "int", "PB4(OUT5) 총 시간(선행 1초 포함). 90 입력 시 9.0초"),
            ("param3_heat_off_c", "히터 정지 상한 온도 (h 메뉴)", "°C (40~99)", "int", "현재 온도가 이 값 이상이면 히터(PC14) OFF"),
            ("param4_heat_on_c", "히터 재가동 하한 온도", "°C (35~98)", "int", "현재 온도가 이 값 미만이면 히터(PC14) ON"),
            ("param5_ready_init_c", "출수 허용 최소 온도 (초기값)", "°C (30~95)", "int", "이 온도 이상이어야 준비 LED 점등 및 추출 버튼 동작"),
            ("param5_ready_save_c", "출수 허용 온도 (메뉴 저장 시)", "°C (30~95)", "int", "기기 버튼으로 메뉴 저장할 때 자동 기록되는 최소 온도"),
            ("heater_hysteresis_c", "히터 온도차 (히스테리시스)", "°C (1~15)", "int", "메뉴 저장 시 재가동 온도 = 상한 온도 - 온도차"),
            ("param6_flag", "예비 설정 플래그 (Param6)", "0 또는 1", "int", "구조체 오프셋 +12 예비 값 (기본 1)"),
            ("flash_magic_byte", "Flash 초기화 시그니처 (16진수)", "0x01~0xFE", "hex", "기본 0x31. 변경하면 기존 보드 설정을 새 초기값으로 덮어씀"),
        ]
        self._add_field_rows(parent, specs)

        ttk.Separator(parent, orient="horizontal").pack(fill="x", pady=10)
        chk_var = tk.BooleanVar(value=True)
        self.field_vars["include_settings_page"] = chk_var
        chk = ttk.Checkbutton(
            parent,
            text=f"Flash 설정 저장 페이지(0x{SETTINGS_PAGE_ADDR:08X})도 HEX 파일에 함께 기록 (추천: 기존 보드 설정을 플래싱 즉시 교체)",
            variable=chk_var,
            command=self._refresh_diff_preview,
        )
        chk.pack(anchor="w", pady=(2, 4))
        ttk.Label(
            parent,
            text="※ 안내: 이 옵션을 켜면 펌웨어 코드의 기본값과 함께 0x0800F000 페이지에도 새 설정이 직접 기록되어, 이미 사용 중이던 보드에도 즉시 반영됩니다.",
            style="Hint.TLabel",
        ).pack(anchor="w")

    def _build_tab2(self, parent: ttk.Frame) -> None:
        specs = [
            ("autofill_timeout_ms", "자동 급수 최대 보호 시간", "ms (1000~60000)", "int", "PB6(OUT6) 급수 밸브 안전 타임아웃 (기본 20000 = 20초)"),
            ("clean_out2_ms", "세척 모드 추출 1(OUT2) 시간", "ms (1000~30000)", "int", "세척(CL) 실행 시 원액 밸브 가동 시간 (기본 5000 = 5초)"),
            ("clean_out5_extra_ms", "세척 모드 추출 2(OUT5) 추가", "ms (1000~30000)", "int", "세척 시 선행 1초 이후 추가 가동 시간 (기본 6000 → 총 7초)"),
            ("beep_click_ms", "버튼 클릭 부저 길이", "ms (10~250)", "int", "메뉴 진입/증가/감소/저장 클릭 시 울림 시간 (기본 50 ms)"),
            ("beep_start_ms", "추출 시작 부저 길이", "ms (20~250)", "int", "추출 버튼 누름 시 울리는 시작음 길이 (기본 150 ms)"),
            ("beep_done_count", "완료 부저 반복 횟수", "회 (1~10)", "int", "추출/세척 완료 시 300ms 알림음 반복 횟수 (기본 3회)"),
            ("menu3_min_temp_c", "h 메뉴 설정 최저 온도", "°C (30~90)", "int", "기기 버튼으로 설정할 수 있는 최저 목표 온도 (기본 60°C)"),
            ("menu3_max_temp_c", "h 메뉴 설정 최고 온도", "°C (65~99)", "int", "기기 버튼으로 설정할 수 있는 최고 목표 온도 (기본 95°C)"),
            ("menu2_min_ds", "n 메뉴 설정 최소 시간", "0.1초 (1~50)", "int", "기기 버튼으로 설정할 수 있는 최소 온수 시간 (기본 10 = 1.0초)"),
        ]
        self._add_field_rows(parent, specs)

    def _build_tab3(self, parent: ttk.Frame) -> None:
        specs = [
            ("ntc_vref_v", "ADC 기준 전압 (Vref)", "V (2.5~5.5)", "float", "STM32 아날로그 기준 전압 (기본 3.3 V)"),
            ("ntc_r25_ohm", "기준/분압 저항 (R25)", "Ω (1000~200000)", "float", "회로 분압 저항 및 25°C NTC 저항값 (기본 10000 Ω)"),
            ("ntc_b_constant", "NTC B-상수 (Beta)", "K (2000~6000)", "float", "서미스터 B-상수. HEX에 1/B(float32)로 자동 환산 (기본 3950)"),
            ("ntc_t25_c", "NTC 기준 온도 (T25)", "°C (0~50)", "float", "기준 저항 측정 온도. HEX에 1/(T+273.15)로 환산 (기본 25.0)"),
            ("adc_sample_count", "ADC 평균 샘플 횟수", "회 (1~64)", "int", "5ms 간격으로 ADC를 읽어 평균내는 횟수 (기본 16회)"),
        ]
        self._add_field_rows(parent, specs)

        # 실시간 NTC 온도 시뮬레이터
        sim_box = ttk.LabelFrame(parent, text="NTC 온도 환산 미리보기 (펌웨어 수식 동일 적용)", padding=10)
        sim_box.pack(fill="x", pady=(16, 4))

        sim_row = ttk.Frame(sim_box, style="Card.TFrame")
        sim_row.pack(fill="x")
        ttk.Label(sim_row, text="테스트 ADC 입력값 (0 ~ 4094):", style="Card.TLabel").pack(side="left")
        self.sim_adc_var = tk.StringVar(value="2048")
        adc_entry = ttk.Entry(sim_row, textvariable=self.sim_adc_var, width=10, justify="right")
        adc_entry.pack(side="left", padx=8)
        ttk.Button(sim_row, text="온도 계산", command=self._update_ntc_preview).pack(side="left", padx=(0, 12))
        self.sim_result_var = tk.StringVar(value="")
        ttk.Label(sim_row, textvariable=self.sim_result_var, style="Card.TLabel", font=("맑은 고딕", 10, "bold")).pack(side="left")

    def _build_tab4(self, parent: ttk.Frame) -> None:
        ttk.Label(
            parent,
            text="아래 표는 원본 MISOControl.hex 대비 변경되는 Flash 주소와 기계어/상수 바이트를 실시간으로 보여줍니다.",
            style="Hint.TLabel",
        ).pack(anchor="w", pady=(0, 8))

        cols = ("status", "name", "addr", "orig", "new", "desc")
        self.diff_tree = ttk.Treeview(parent, columns=cols, show="headings", height=16)
        self.diff_tree.heading("status", text="상태")
        self.diff_tree.heading("name", text="패치 항목")
        self.diff_tree.heading("addr", text="Flash 주소")
        self.diff_tree.heading("orig", text="원본 바이트")
        self.diff_tree.heading("new", text="새 바이트")
        self.diff_tree.heading("desc", text="적용 값 설명")

        self.diff_tree.column("status", width=65, anchor="center")
        self.diff_tree.column("name", width=175)
        self.diff_tree.column("addr", width=100, anchor="center")
        self.diff_tree.column("orig", width=95, anchor="center")
        self.diff_tree.column("new", width=95, anchor="center")
        self.diff_tree.column("desc", width=330)

        sb = ttk.Scrollbar(parent, orient="vertical", command=self.diff_tree.yview)
        self.diff_tree.configure(yscrollcommand=sb.set)
        self.diff_tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        self.diff_tree.tag_configure("changed", background="#dbeafe", foreground="#1e3a8a")
        self.diff_tree.tag_configure("same", foreground="#64748b")
        self.diff_tree.tag_configure("extra", background="#dcfce7", foreground="#166534")

    def _load_config_to_ui(self, cfg: MisoConfig) -> None:
        data = cfg.to_dict()
        for k, var in self.field_vars.items():
            val = data[k]
            if k == "flash_magic_byte":
                var.set(f"0x{int(val):02X}")
            elif isinstance(var, tk.BooleanVar):
                var.set(bool(val))
            else:
                var.set(str(val))

    def _read_config_from_ui(self) -> MisoConfig:
        def get_int(k: str) -> int:
            s = str(self.field_vars[k].get()).strip()
            return int(s, 0)

        def get_float(k: str) -> float:
            s = str(self.field_vars[k].get()).strip()
            return float(s)

        return MisoConfig(
            param1_dispense1_ds=get_int("param1_dispense1_ds"),
            param2_dispense2_ds=get_int("param2_dispense2_ds"),
            param3_heat_off_c=get_int("param3_heat_off_c"),
            param4_heat_on_c=get_int("param4_heat_on_c"),
            param5_ready_init_c=get_int("param5_ready_init_c"),
            param5_ready_save_c=get_int("param5_ready_save_c"),
            heater_hysteresis_c=get_int("heater_hysteresis_c"),
            param6_flag=get_int("param6_flag"),
            flash_magic_byte=get_int("flash_magic_byte"),
            include_settings_page=bool(self.field_vars["include_settings_page"].get()),
            autofill_timeout_ms=get_int("autofill_timeout_ms"),
            clean_out2_ms=get_int("clean_out2_ms"),
            clean_out5_extra_ms=get_int("clean_out5_extra_ms"),
            beep_click_ms=get_int("beep_click_ms"),
            beep_start_ms=get_int("beep_start_ms"),
            beep_done_count=get_int("beep_done_count"),
            menu3_min_temp_c=get_int("menu3_min_temp_c"),
            menu3_max_temp_c=get_int("menu3_max_temp_c"),
            menu2_min_ds=get_int("menu2_min_ds"),
            ntc_vref_v=get_float("ntc_vref_v"),
            ntc_r25_ohm=get_float("ntc_r25_ohm"),
            ntc_b_constant=get_float("ntc_b_constant"),
            ntc_t25_c=get_float("ntc_t25_c"),
            adc_sample_count=get_int("adc_sample_count"),
        )

    def _on_any_change(self) -> None:
        self._refresh_diff_preview()
        self._update_ntc_preview()

    def _update_ntc_preview(self) -> None:
        try:
            cfg = self._read_config_from_ui()
            adc = int(self.sim_adc_var.get().strip(), 0)
            if not (0 <= adc <= 4095):
                self.sim_result_var.set("ADC 값은 0~4095 사이여야 합니다.")
                return
            temp = calc_ntc_temperature(adc, cfg)
            v = (adc / 4095.0) * cfg.ntc_vref_v
            self.sim_result_var.set(f"→ 전압 {v:.3f} V  |  환산 온도: {temp:.2f} °C")
        except Exception as e:
            self.sim_result_var.set(f"입력값 확인 필요 ({e})")

    def _refresh_diff_preview(self) -> None:
        for item in self.diff_tree.get_children():
            self.diff_tree.delete(item)
        try:
            cfg = self._read_config_from_ui()
            patches = build_patch_list(cfg)
            changed_cnt = 0
            for p in patches:
                is_changed = p.new_bytes != p.expected_orig
                if is_changed:
                    changed_cnt += 1
                self.diff_tree.insert(
                    "",
                    "end",
                    values=(
                        "변경됨" if is_changed else "동일",
                        p.name,
                        f"0x{p.address:08X}",
                        p.expected_orig.hex().upper(),
                        p.new_bytes.hex().upper(),
                        p.description,
                    ),
                    tags=("changed" if is_changed else "same",),
                )
            if cfg.include_settings_page:
                page_bytes = build_settings_page_bytes(cfg)
                self.diff_tree.insert(
                    "",
                    "end",
                    values=(
                        "추가",
                        "Flash 설정 페이지",
                        f"0x{SETTINGS_PAGE_ADDR:08X}",
                        "(미포함)",
                        page_bytes[:8].hex().upper() + "...",
                        f"16B 전체: {page_bytes.hex().upper()}",
                    ),
                    tags=("extra",),
                )
            self.status_var.set(
                f"미리보기 갱신 완료: 코드/상수 변경 {changed_cnt}건"
                + (" + Flash 설정 페이지(0x0800F000) 포함" if cfg.include_settings_page else "")
            )
        except Exception as e:
            self.status_var.set(f"입력값 형식 오류: {e}")

    def _browse_base_hex(self) -> None:
        p = filedialog.askopenfilename(
            title="원본 MISOControl.hex 선택",
            filetypes=[("Intel HEX files", "*.hex"), ("All files", "*.*")],
        )
        if p:
            self.base_hex_var.set(p)

    def _browse_out_hex(self) -> None:
        p = filedialog.asksaveasfilename(
            title="생성할 HEX 파일 저장 위치",
            defaultextension=".hex",
            filetypes=[("Intel HEX files", "*.hex"), ("All files", "*.*")],
        )
        if p:
            self.out_hex_var.set(p)

    def _on_save_json(self) -> None:
        try:
            cfg = self._read_config_from_ui()
        except Exception as e:
            messagebox.showerror("입력 오류", f"숫자 형식을 확인해 주십시오:\n{e}")
            return
        p = filedialog.asksaveasfilename(
            title="설정 JSON 저장",
            defaultextension=".json",
            initialdir=str(PROJECT_ROOT),
            initialfile="miso_config.json",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
        )
        if not p:
            return
        save_config_json(p, cfg)
        self.status_var.set(f"설정 저장 완료: {p}")
        messagebox.showinfo("저장 완료", f"설정 파일이 저장되었습니다.\n{p}")

    def _on_load_json(self) -> None:
        p = filedialog.askopenfilename(
            title="설정 JSON 불러오기",
            initialdir=str(PROJECT_ROOT),
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
        )
        if not p:
            return
        try:
            cfg = load_config_json(p)
            self._load_config_to_ui(cfg)
            self._refresh_diff_preview()
            self._update_ntc_preview()
            self.status_var.set(f"설정 불러오기 완료: {p}")
        except Exception as e:
            messagebox.showerror("불러오기 오류", f"JSON 파일을 읽을 수 없습니다:\n{e}")

    def _on_reset_defaults(self) -> None:
        self._load_config_to_ui(MisoConfig())
        self._refresh_diff_preview()
        self._update_ntc_preview()
        self.status_var.set("원본 MISOControl.hex 공장 초기값으로 복원하였습니다.")

    def _on_compile_hex(self) -> None:
        base_hex = self.base_hex_var.get().strip()
        out_hex = self.out_hex_var.get().strip()
        if not base_hex or not os.path.isfile(base_hex):
            messagebox.showerror("원본 HEX 없음", "원본 MISOControl.hex 파일 경로를 올바르게 지정해 주십시오.")
            return
        if not out_hex:
            messagebox.showerror("출력 경로 없음", "생성할 HEX 파일 저장 경로를 지정해 주십시오.")
            return
        if os.path.abspath(base_hex) == os.path.abspath(out_hex):
            messagebox.showerror("경로 중복", "원본 HEX 파일을 덮어쓸 수 없습니다. 다른 출력 파일명을 지정해 주십시오.")
            return

        try:
            cfg = self._read_config_from_ui()
        except Exception as e:
            messagebox.showerror("입력값 오류", f"입력 형식을 확인해 주십시오:\n{e}")
            return

        errs = cfg.validate()
        if errs:
            messagebox.showwarning("설정값 범위 확인", "아래 항목을 수정해 주십시오:\n\n- " + "\n- ".join(errs))
            return

        try:
            changed, total_lines = compile_patched_hex(base_hex, out_hex, cfg)
            self._refresh_diff_preview()
            summary = [
                f"출력 파일: {out_hex}",
                f"총 HEX 레코드 수: {total_lines}행 (체크섬 100% 검증 통과)",
                f"코드/상수 패치 항목: {len(changed)}건",
                f"Flash 설정 페이지(0x0800F000): {'포함됨 (16바이트)' if cfg.include_settings_page else '미포함'}",
            ]
            if changed:
                summary.append("\n[변경된 항목]")
                for c in changed[:12]:
                    summary.append(f"• {c.name}: {c.description}")
                if len(changed) > 12:
                    summary.append(f"... 외 {len(changed) - 12}건")
            self.status_var.set(f"HEX 생성 및 검증 성공: {out_hex}")
            messagebox.showinfo("HEX 컴파일(생성) 완료", "\n".join(summary))
        except Exception as e:
            self.status_var.set(f"HEX 생성 실패: {e}")
            messagebox.showerror("HEX 생성 실패", str(e))


if __name__ == "__main__":
    app = MisoHexBuilderApp()
    app.mainloop()
