# MISOControl Web HEX Builder & Firmware Visualizer
STM32F103xB 기반 `MISOControl.hex` 펌웨어의 구조 분석 시각화 가이드와, 브라우저 및 Windows 데스크톱에서 제어 변수를 수정하여 즉시 플래싱 가능한 Intel HEX 파일을 생성하는 도구입니다.

## 웹앱 바로가기 (GitHub Pages)
- **웹 HEX 변수 빌더**: https://mactechin.github.io/MISOControl-Web/
- **상세 로직 시각화 가이드 (상태 머신 · GPIO 핀 매핑 · 버튼/출력 로직)**: https://mactechin.github.io/MISOControl-Web/visualizer.html

## 주요 구성
- `docs/`: GitHub Pages 배포용 정적 웹앱 (`index.html`, `visualizer.html`, `js/hex_patcher.js`, `js/app.js`, `js/base_hex_data.js`)
- `tools/`: Windows Python 독립 GUI 앱 (`miso_hex_builder.py`, `hex_patcher.py`)
- `MISOControl_HEX_Builder.bat`: Windows 데스크톱 앱 실행 런처
- `results/`: 펌웨어 구조 분석 보고서 및 상세 로직 시각화 HTML
- `MISOControl.hex`: 원본 STM32F103xB 펌웨어 Intel HEX 파일
