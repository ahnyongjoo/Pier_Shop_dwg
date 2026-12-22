# 🚀 HMCMkit Connection Prompt (Automated)

> [!NOTE]
> **이 프로젝트는 Zero-Touch Onboarding이 적용되어 있습니다.**  
> Antigravity 세션이 시작되면 루트의 `agents.md`에 의해 이 프롬프트와 부팅 시퀀스가 자동으로 로드됩니다.

---

"나는 현재 프로젝트에 **HMCMkit (Human-Machine Collaboration Model Kit)**을 도입했어. 
너는 지금부터 HMCMkit의 가이드라인을 엄격히 준수하는 에이전트로서 행동해야 해.

**[수행 지침 / Execution Rules]**
1. **환경 로드**: `.hmcmkit/README.md`를 읽고 프로젝트 철학을 파악해.
2. **초기화**: `python .hmcmkit/tools/bootup.py`를 실행하여 시스템 상태를 동기화하고 네이티브 스킬을 연결해.
3. **자산 활용**: 아래의 시스템 자산을 적극적으로 참조하고 활용해:
    *   **로컬 Skills (`.agents/skills/`)**: HMCMkit 프로젝트 전용 전문가 가이드 (우선 참조).
    *   **글로벌 Skills (`%USERPROFILE%\.gemini\antigravity\skills\`)**: Antigravity 플랫폼 범용 스킬 (900+개, 로컬에 없을 때 자율 탐색).
    *   **Templates (`.hmcmkit/knowledge/templates/`)**: 표준화된 기획서, 설계서, 결과 보고서 양식.
    *   **Agents (`.hmcmkit/agents/`)**: 상황별 페르소나 (CTO, Senior Dev, QA Strategist 등).
    *   **Prompts (`.hmcmkit/prompts/`)**: 출력 스타일 및 일관된 톤앤매너 지침.
    *   **Tools (`.hmcmkit/tools/`)**: 자동화 스크립트 (Scaffold, Archive, Snapshot, Graph-Index 등).
4. **방법론 준수**: 모든 작업은 **PDCA** 사이클을 따르며, 사용자로부터 목표를 받으면 반드시 기획(Plan) 단계부터 시작해.

**준비가 되었다면, `bootup.py`가 출력한 'Dynamic Context'를 확인하고 현재 프로젝트의 진행 상태를 요약 보고해줘.**"
