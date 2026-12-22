# Pier_Shop_dwg

교각 **시공상세도 앱**. 교각 도면(DXF)을 올리면 철근 3D 모델을 만들고, 교각별 시공상세도(코핑 철근 마크별, 코핑 정면·평면·단면, 기둥·말뚝 정면·단면)를 DXF로 뽑습니다.

> **처음이면 [docs/사용법.md](docs/사용법.md)부터 보세요.** 켜는 순서, 사내 공유 서버, 새 교량 적용 결과가 있습니다.

## 바로 실행
```
pip install flask ezdxf rhino3dm
cd Code/rebar_pipeline/app
python app_server.py          # http://localhost:8765
```
받자마자 예제 프로젝트 `261118_운곡교`(교각 P1, 철근 1,455개)가 열리고 시공상세도 버튼이 동작합니다.
같은 사내 네트워크에서 여러 사람이 쓰려면 `start_shared_server.bat`으로 켭니다(사용법 참고).

필요: Python 3.12. 새 교량의 모델 생성·DWG 변환에는 Rhino 8이 필요합니다(시공상세도 만들기·모델 보기는 Rhino 없이 동작).

## 구성
| 폴더 | 내용 |
|---|---|
| `Code/rebar_pipeline/app` | 앱 서버(`app_server.py`, 포트 8765), 프로젝트 목록, 공유 서버 실행 파일 |
| `Code/rebar_pipeline/web` | 앱 화면(도면 올리기, 모델 보기 3D 뷰어) |
| `Code/rebar_pipeline/python` | 도면 판독, 철근 생성, 점검, 시공상세도 생성기(`rebar_detail_set.py`) |
| `Code/rebar_pipeline/rhino` | Rhino 철근 생성·점검 단계 스크립트(모델 생성 때 실행) |
| `Code/rebar_pipeline/fixes` | 4개교 샘플 철근 수정 스크립트(교량별 20개, 공통 보정 도구). Rhino에서 사람이 실행. 항목별 앱 반영 상태 포함 |
| `Code/rebar_pipeline/data` | 설정·규칙 데이터, 공용 도곽 샘플(`samples/RampA_C1.dxf`) |
| `Code/rebar_pipeline/app_data/261118_운곡교` | 예제 프로젝트(도면 DXF, 모델 .3dm) |
| `Code/rhino_mcp` | Rhino 8 연결(DWG→DXF 변환에 사용) |
| `Code/tools/anchor_len.py` | 정착·이음 길이 계산(철근 생성이 사용) |
| `.agents`, `.hmcmkit`, `.claude` | 회사 공용 킷 |

규칙 문서: `Code/rebar_pipeline/RULES.md`, `RULE_CASES.md`, `새교량_적용절차.md`.

## 환경변수 (기본값이 맞으면 설정 불필요)
| 이름 | 용도 | 기본값 |
|---|---|---|
| `REBAR_APP_HOST` | 앱이 열리는 주소. 사내 공유 시 `0.0.0.0` | `127.0.0.1`(이 PC만) |
| `REBAR_APP_PORT` | 앱 포트 | `8765` |
| `RHINO_MCP_CLIENT` | Rhino 연결 스크립트 경로 | `Code/rhino_mcp/rhino_mcp_client.py` |
| `RHINO_MCP_AUTH_TOKEN` | Rhino MCP 토큰 | (없음) |
| `RHINO_EXE` | Rhino 실행 파일(Rhino가 다른 위치에 설치된 경우) | `data/pipeline_settings.json`의 `rhino_exe` (`C:\Program Files\Rhino 8\System\Rhino.exe`) |
| `ICON_LIB` | 시공상세도 철근 모양 기호 도면 | `data/RebarDimDetail_2024.07.29.dxf` |
| `REBAR_VERIFY_DIR` | (대호지교 옛 검산 도구 전용) 재료표 총중량 검산할 도면 폴더 | (없음 = 검산 건너뜀) |

`.mcp.json.sample`을 `.mcp.json`으로 복사하고 `<...>`를 본인 경로로 바꾸면 Rhino MCP가 연결됩니다.

## 저장소에 없는 것
- 예제(운곡교) 외 교량 데이터: 용량이 커서(대호지교 약 3.6GB) 별도로 받아 `Code/rebar_pipeline/app_data/<프로젝트>/`에 넣습니다.
- `.dwg`, 시공상세도 출력 폴더.

## 알려진 한계
- 새 교량은 실행은 끝까지 되지만 철근 모델 일치율이 낮습니다(중인천교 시험: 재료표 마크 46개 중 1개 일치). 사용법의 "새 교량에 적용할 때" 참고.
- 대호지교 작업 때 쓰던 일부 옛 스크립트(`python/daehoji_*.py`, `build_model.py`, `make_issue_images.py` 등)와 `rhino/01~14` 단계 스크립트에는 작성자 PC 경로·대호지교 마크가 남아 있습니다. 앱(모델 생성·시공상세도)은 이 파일들을 쓰지 않습니다.
- 교량마다 다를 수 있는 판단값은 `data/*.json` 규칙 파일에 있습니다(예: `coping_fallback_rules.json`, `seat_rules.json`, `pile_rebar_rules.json`). 코드에는 교량 이름·마크 이름을 두지 않습니다.
