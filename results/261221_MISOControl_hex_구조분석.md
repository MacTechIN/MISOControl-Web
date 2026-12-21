- 작성일: 2026-12-21
- 작성자: Antigravity

# MISOControl.hex 파일 구조 분석 보고서
본 문서는 [MISOControl.hex](file:///C:/workspace/miso/MISOControl.hex) 파일의 Intel HEX[^1] 포맷 무결성, Flash/SRAM 메모리 배치, 인터럽트 벡터 테이블, 주변장치 구성 및 코드 계층 구조를 분석한 결과를 정리합니다.

## 1. 개요 및 대상 시스템 식별
바이너리 구조, 벡터 테이블 크기, 스타트업 시그니처 및 주변장치 레지스터 주소를 분석한 결과, 본 펌웨어는 **STM32F103xB 계열(Medium-Density, ARM Cortex-M3)** MCU[^2]를 대상으로 **STM32Cube HAL**과 **ARM GCC (`newlib-nano`)** 툴체인으로 빌드된 제어용 임베디드 펌웨어입니다.

| 항목 | 분석 결과 | 근거 |
| --- | --- | --- |
| 파일 형식 | Intel HEX (I32HEX) | `04`(확장 선형 주소), `05`(시작 선형 주소) 레코드 포함 |
| 파일 크기 / 총 행 수 | 36,458 bytes / 814 lines | 체크섬 오류 0건 (전 레코드 유효) |
| 바이너리 페이로드 크기 | 12,932 bytes (`0x3284`) | 연속 주소 `0x08000000` ~ `0x08003283` (공백 없음) |
| 대상 MCU 아키텍처 | STM32F103xB (ARM Cortex-M3, Thumb-2) | `Initial_SP = 0x20005000` (20 KB SRAM), `BootRAM = 0xF108F85F` (`0x108`) |
| 진입점 (Entry Point) | `0x08001975` (`Reset_Handler`, Thumb) | 벡터 테이블 `[1]` 및 HEX `05` 레코드 일치 |
| 시스템 클록 구성 | 72 MHz (HSE 8 MHz × PLL 9) | `SystemClock_Config` (`0x080015AC`) 레지스터 설정값 |
| 빌드 프레임워크 | STM32F1xx HAL + GCC + `newlib-nano` | `AHBPrescTable`, `HAL_*` 구조 및 `_impure_ptr` 확인 |

## 2. Intel HEX 레코드 구조 분석
[MISOControl.hex](file:///C:/workspace/miso/MISOControl.hex)는 총 814개 레코드로 구성되며, 모든 레코드의 체크섬이 정상입니다. 비표준 길이(16바이트 미만) 데이터 레코드는 링커가 출력 섹션 경계를 기준으로 분할한 지점과 정확히 일치합니다.

| 레코드 유형 | 코드 | 건수 | 내용 및 역할 |
| --- | --- | --- | --- |
| Extended Linear Address | `04` | 1 | 상위 16비트 주소 `0x0800` 설정 (STM32 내부 Flash 시작 `0x08000000`) |
| Data Record | `00` | 811 | 실제 코드 및 초기 데이터 (16B×806, 12B×1, 8B×2, 4B×2 = 총 12,932B) |
| Start Linear Address | `05` | 1 | 실행 진입점 `0x08001975` (`Reset_Handler`) 명시 |
| End Of File | `01` | 1 | 파일 종료 (`:00000001FF`) |

**비표준 길이 데이터 레코드로 확인된 ELF 섹션 경계**
- **18행 (`0x08000100`, 12B)**: `.isr_vector` 섹션 종료 (`0x0800010B`, 마지막 4바이트는 `BootRAM` `0xF108F85F`)
- **799행 (`0x080031CC`, 8B)**: `.text` / `.init` / `.fini` 코드 영역 종료 (`0x080031D3`)
- **804행 (`0x08003214`, 4B)**: `.init_array` 단일 항목 (`0x08000131`, `frame_dummy`)
- **805행 (`0x08003218`, 4B)**: `.fini_array` 단일 항목 (`0x0800010D`, `__do_global_dtors_aux`)
- **812행 (`0x0800327C`, 8B)**: `.data` 초기값(LMA[^3]) 영역 종료 (`0x08003283`)

## 3. 메모리 맵 및 섹션 구조
`Reset_Handler` (`0x08001974`)의 리터럴 풀에 기록된 링커 심볼(`_sdata`, `_edata`, `_sidata`, `_sbss`, `_ebss`)과 HEX 레코드 경계를 대조하여 Flash 및 SRAM 전체 메모리 배치를 확정하였습니다.

```mermaid
flowchart LR
    subgraph FLASH["Internal Flash (0x08000000 ~ )"]
        F1[".isr_vector\n0x08000000-0x0800010B (268 B)"]
        F2[".text + .init/.fini\n0x0800010C-0x080031D3 (12,488 B)"]
        F3[".rodata\n0x080031D4-0x08003213 (64 B)"]
        F4[".init_array / .fini_array\n0x08003214-0x0800321B (8 B)"]
        F5[".data LMA\n0x0800321C-0x08003283 (104 B)"]
        F6["Unused Flash\n0x08003284-0x0800EFFF"]
        F7["Runtime Settings Page\n0x0800F000 (16 B 사용)"]
        F1 --> F2 --> F3 --> F4 --> F5 --> F6 --> F7
    end
    subgraph SRAM["Internal SRAM 20 KB (0x20000000 ~ 0x20004FFF)"]
        R1[".data VMA\n0x20000000-0x20000067 (104 B)"]
        R2[".bss\n0x20000068-0x2000038F (808 B)"]
        R3["Free / Heap + Stack\n0x20000390-0x20004FFF (19,568 B)\nInitial SP = 0x20005000"]
        R1 --> R2 --> R3
    end
    F5 -- "부팅 시 복사 (Reset_Handler)" --> R1
    F7 -- "런타임 설정 읽기/쓰기" --> R2
```

### 3.1. Flash 섹션 상세 배치
총 12,932바이트(약 12.63 KB)가 Flash 시작 영역에 연속 배치되어 있습니다.

| 섹션 | 시작 주소 | 종료 주소 | 크기 (Bytes) | 비율 | 주요 내용 |
| --- | --- | --- | --- | --- | --- |
| `.isr_vector` | `0x08000000` | `0x0800010B` | 268 | 2.07% | 67개 32비트 엔트리 (SP, 예외, IRQ, `BootRAM`) |
| `.text` (코드) | `0x0800010C` | `0x080031BB` | 12,464 | 96.38% | CRT0, `libgcc`, 애플리케이션, HAL, `libm` |
| `.init` / `.fini` | `0x080031BC` | `0x080031D3` | 24 | 0.19% | `_init` (12B), `_fini` (12B) 프롤로그/에필로그 |
| `.rodata` | `0x080031D4` | `0x08003213` | 64 | 0.49% | `APBPrescTable`, `AHBPrescTable`, RCC 분주 테이블 |
| `.init_array` | `0x08003214` | `0x08003217` | 4 | 0.03% | `0x08000131` (`frame_dummy`) |
| `.fini_array` | `0x08003218` | `0x0800321B` | 4 | 0.03% | `0x0800010D` (`__do_global_dtors_aux`) |
| `.data` (LMA) | `0x0800321C` | `0x08003283` | 104 | 0.80% | 초기화된 전역 변수(7-세그먼트 폰트, `SystemCoreClock`, `reent`) |
| **합계** | **`0x08000000`** | **`0x08003283`** | **12,932** | **100.0%** | **64 KB Flash 기준 약 19.7% 점유** |

### 3.2. SRAM 메모리 배치
정적 할당 영역(`.data` + `.bss`)은 총 912바이트로 20 KB SRAM의 약 4.45%만 사용하며, 나머지 19,568바이트가 스택과 여유 공간으로 확보되어 있습니다.

| 영역 | VMA[^4] 범위 | 크기 (Bytes) | 주요 변수 및 구조체 |
| --- | --- | --- | --- |
| `.data` | `0x20000000` ~ `0x20000067` | 104 | `0x20000001` 7-세그먼트 폰트(10B), `0x2000000C` `SystemCoreClock`(8 MHz), `0x20000010` `uwTickFreq`(1), `0x20000014` `uwTickPrio`(16), `0x20000018` `_impure_ptr`, `0x2000001C` `impure_data` |
| `.bss` | `0x20000068` ~ `0x2000038F` | 808 | `0x20000098` Flash 설정 구조체(14B), `0x200000A6` EXTI 펄스 카운터, `0x200000B8` 7채널 입력 상태 배열, `0x20000198` FND 4바이트 출력 버퍼, `0x200001B8` TIM4 1 ms 틱 카운터, `0x200001BC` `htim4`, `0x20000204` `hadc1`, `0x20000234` `uwTick`, `0x20000238` `pFlash`, `0x20000258`~`0x2000038F` newlib fake stdio |
| 여유 / 스택 | `0x20000390` ~ `0x20004FFF` | 19,568 | 초기 스택 포인터 `0x20005000`에서 하위 주소 방향으로 성장 |

## 4. 인터럽트 벡터 테이블 분석
`.isr_vector` (`0x08000000` ~ `0x0800010B`)의 67개 엔트리 중 미사용 외부 인터럽트는 모두 `Default_Handler` (`0x080019BD`, 무한 루프)로 연결되어 있으며, 실제 동작하는 외부 IRQ는 **TIM4**와 **EXTI15_10** 두 개입니다.

| 인덱스 | 오프셋 | 벡터 이름 | 주소 / 값 | 실제 동작 내용 |
| --- | --- | --- | --- | --- |
| 0 | `0x000` | `Initial_SP` | `0x20005000` | SRAM 최상단 (20 KB) |
| 1 | `0x004` | `Reset_Handler` | `0x08001975` | `SystemInit` → `.data` 복사 → `.bss` 초기화 → `__libc_init_array` → `main` |
| 2~6 | `0x008`~`0x018` | `NMI` ~ `UsageFault` | `0x08001949`~`0x08001951` | 각각 개별 무한 루프 (`b .`) |
| 11, 12, 14 | `0x02C`~`0x038` | `SVC`, `DebugMon`, `PendSV` | `0x08001953`~`0x08001957` | 즉시 복귀 (`bx lr`) |
| 15 | `0x03C` | `SysTick_Handler` | `0x08001959` | `HAL_IncTick()` 호출 (`uwTick` 1 ms 증가) |
| 46 (IRQ 30) | `0x0B8` | `TIM4_IRQn` | `0x0800195D` | `HAL_TIM_IRQHandler(&htim4)` → 콜백에서 `0x200001B8` 1 ms 카운터 증가 |
| 56 (IRQ 40) | `0x0E0` | `EXTI15_10_IRQn` | `0x08001969` | `HAL_GPIO_EXTI_IRQHandler(GPIO_PIN_12)` → 콜백에서 `0x200000A6` 카운터 증가 |
| 66 | `0x108` | `BootRAM` | `0xF108F85F` | STM32F103xB RAM 부팅 시 사용되는 표준 시그니처 |

## 5. `.text` 코드 계층 및 기능 구조
`.text` 영역(12,488바이트)은 링크 순서에 따라 7개의 명확한 계층으로 구분됩니다.

| 계층 | 주소 범위 | 크기 (Bytes) | 구성 요소 및 역할 |
| --- | --- | --- | --- |
| 1. CRT0 | `0x0800010C` ~ `0x0800014B` | 64 | `__do_global_dtors_aux`, `frame_dummy` |
| 2. `libgcc` (Soft-FP) | `0x0800014C` ~ `0x0800075F` | 1,556 | Cortex-M3용 소프트웨어 단정밀도 부동소수점 사칙연산·비교·변환 (`__aeabi_f*`) |
| 3. 사용자 애플리케이션 | `0x08000760` ~ `0x08001947` | 4,584 | Flash 설정 저장, 입력 스캔, NTC 온도 환산, 7-세그먼트 출력, 제어 상태머신, `main`, MSP 초기화 |
| 4. 인터럽트 / 스타트업 | `0x08001948` ~ `0x080019BF` | 120 | `stm32f1xx_it.c` 핸들러, `SystemInit`, `Reset_Handler`, `Default_Handler` |
| 5. STM32F1xx HAL | `0x080019C0` ~ `0x08002EA3` | 5,348 | HAL Core, ADC, Cortex/NVIC, Flash/FlashEx, GPIO, RCC/RCCEx, TIM/TIMEx |
| 6. `newlib-nano` / `libm` | `0x08002EA4` ~ `0x080031BB` | 792 | `memset`, `__errno`, `__libc_init_array`, `logf` / `__ieee754_logf` |
| 7. `.init` / `.fini` | `0x080031BC` ~ `0x080031D3` | 24 | 초기화/종료 래퍼 |

### 5.1. 부팅 및 메인 제어 흐름
`Reset_Handler`부터 `main()` (`0x0800162C`)의 슈퍼루프까지의 실행 흐름은 다음과 같습니다.

```mermaid
flowchart TD
    A["Reset_Handler (0x08001974)"] --> B["SystemInit (0x08001970)"]
    B --> C[".data 복사 (0x0800321C -> 0x20000000, 104 B)"]
    C --> D[".bss 0 초기화 (0x20000068 -> 0x20000390, 808 B)"]
    D --> E["__libc_init_array (0x08002EC0)"]
    E --> F["main() (0x0800162C)"]
    F --> G["HAL_Init / SystemClock_Config (72 MHz)"]
    G --> H["주변장치 초기화\nGPIOA/B/C, EXTI12, TIM4(1 kHz), ADC1"]
    H --> I["모듈 초기화 및 Flash 설정 로드 (0x0800F000)"]
    I --> J["TIM4 인터럽트 시작 & 초기 FND 표시"]
    J --> K["메인 슈퍼루프 (0x08001822)\n5개 태스크 순차 실행 (1 ms 틱 공유)"]
    K --> K
```

### 5.2. 주요 기능 모듈 및 하드웨어 자원 요약
코드 디스어셈블리와 리터럴 풀 분석을 통해 확인된 실제 하드웨어 활용 및 기능 구조는 다음과 같습니다.

**1. 비휘발성 설정 저장 (내부 Flash `0x0800F000`)**
- `0x08000760`~`0x08000827` 루틴은 내부 Flash `0x0800F000` 페이지(64 KB Flash 기준 60번 페이지)에 14바이트 구조체(`0x20000098`)를 4워드(16바이트) 단위로 저장하고 복원합니다.
- 첫 바이트가 시그니처 `0x31`이 아닐 경우 기본값(16비트 값 5개: `80`, `90`, `95`, `92`, `75` 및 플래그 `1`)으로 초기화한 뒤 Flash 페이지를 소거(`HAL_FLASHEx_Erase`)하고 재기록(`HAL_FLASH_Program`)합니다.

**2. 아날로그 온도 측정 (ADC1 + NTC 서미스터)**
- `0x0800092C`~`0x080009F3` 루틴은 `ADC1`(`0x40012400`)에서 5 ms 간격으로 다중 샘플링 평균을 구한 뒤, 12비트 ADC 값(`4095.0`, 기준전압 `3.3 V`)을 10 kΩ 분압 회로와 B-파라미터(`B = 3950 K`, `R25 = 10 kΩ`, `T0 = 298.15 K`) 공식에 대입해 섭씨 온도(`°C`)로 환산합니다.
- 자연로그 연산을 위해 `libm`의 `logf` (`0x08002F08`)와 `libgcc` 소프트웨어 부동소수점 라이브러리가 링크되어 있습니다.

**3. 7-세그먼트(FND) 디스플레이 출력**
- `.data` 영역 `0x20000001`에 0~9 숫자용 7-세그먼트 폰트 테이블(`0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F`)이 정의되어 있습니다.
- `0x08000AF8` 루틴은 4바이트 출력 버퍼(`0x20000198`)를 `GPIOB`와 `GPIOA` 핀을 통해 비트 단위 직렬 시프트(Shift Register 방식)로 출력합니다.

**4. 타이머 및 외부 인터럽트**
- **TIM4 (`0x40000800`)**: `Prescaler = 71`, `Period = 999`로 설정되어 `72 MHz / 72 / 1000 = 1 kHz (1 ms)` 주기로 인터럽트를 발생시키며, `0x200001B8` 카운터를 증가시켜 메인 슈퍼루프 내 5개 태스크(`0x080009F4`, `0x08000E70`, `0x0800116C`, `0x08001418`, `0x08000F30`)의 시간 기준을 제공합니다.
- **EXTI15_10 (`GPIO_PIN_12`, `PA12`)**: `PA12` 외부 인터럽트 발생 시 `0x200000A6`의 16비트 펄스 카운터를 증가시킵니다.

**5. GPIO 및 클록 구성**
- `GPIOA`, `GPIOB`, `GPIOC`, `AFIO` 클록을 활성화하며, `HAL_MspInit` (`0x08001868`)에서 JTAG 비활성화 및 SWD 전용 디버그 설정(`AFIO_MAPR_SWJ_CFG_JTAGDISABLE`)을 적용합니다.
- 외부 통신 인터페이스(USART, SPI, I2C, CAN, USB)나 디버그 ASCII 문자열은 일절 포함되지 않은 단독 제어기 구조입니다.

[^1]: **Intel HEX**: 바이너리 데이터를 ASCII 16진수 텍스트 레코드(`:LLAAAATT[DD...]CC`)로 인코딩하여 MCU Flash 프로그래밍에 사용하는 표준 파일 형식입니다.
[^2]: **MCU (Microcontroller Unit)**: CPU 코어, Flash 메모리, SRAM, 타이머·ADC·GPIO 등 주변장치를 단일 칩에 통합한 제어용 프로세서입니다.
[^3]: **LMA (Load Memory Address)**: 프로그램 이미지가 비휘발성 메모리(Flash)에 저장되는 물리 주소입니다.
[^4]: **VMA (Virtual Memory Address)**: 프로그램이 실제로 실행될 때 CPU가 참조하는 런타임 메모리(SRAM 등) 주소입니다.
