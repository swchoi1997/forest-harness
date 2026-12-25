# forest-harness

여러 프로젝트에서 함께 쓰는 Claude Code 하네스 모음입니다. 프로젝트마다 필요한 플러그인만 골라 설치합니다.

| 플러그인 | 하는 일 |
|---|---|
| [todo-flow](plugins/todo-flow) | TODO 등록, 한·영 계획, 승인, TODO별 브랜치와 작업 폴더, PR, 정리까지의 흐름. 기준 브랜치 보호 훅 포함 |

## 설치

맥에서 한 번만 등록합니다.

```bash
claude plugin marketplace add <이 저장소의 로컬 경로 또는 GitHub 주소>
```

쓰고 싶은 프로젝트 폴더에서 설치합니다.

```bash
claude plugin install todo-flow@forest-harness --scope project
```

로컬 경로로 등록하면 이 폴더의 파일을 그대로 읽으므로, 수정한 내용이 다음 세션부터 반영됩니다. GitHub 주소로 등록했다면 `claude plugin update todo-flow@forest-harness --scope project`로 받습니다.

## todo-flow 쓰기

필요한 것: git, Python 3.9 이상. PR을 자동으로 만들려면 `gh`도 필요합니다.

| 이렇게 말하면 | 하는 일 |
|---|---|
| "TODO 초기 설정해줘" | `TODO/` 폴더와 설정 만들기 |
| "이거 TODO로 등록해줘" | 번호를 매기고 목록에 추가 |
| "3번 계획 세우자" | 한·영 계획 문서 작성, 승인 요청 |
| "3번 진행해" | 브랜치와 작업 폴더를 만들고 에이전트가 구현 |
| "3번 확인했어" | 푸시하고 PR 생성 |
| "3번 마무리해" | 합쳐졌는지 확인하고 보관, 작업 폴더 정리 |

`/todo-flow:todo 3`처럼 직접 부를 수도 있습니다.

**기준 브랜치 보호:** Claude가 `main` 같은 기준 브랜치에서 커밋하거나 그 브랜치로 푸시하려 하면 막습니다. 실수 방지용이며, 직접 터미널에서 치는 명령이나 우회한 명령까지 막지는 못합니다. 확실히 막으려면 GitHub 브랜치 보호를 함께 켜세요.

**정리할 때 주의:** 마무리나 취소를 하면 작업 폴더만 지웁니다. 브랜치, 계획 문서, `HISTORY.md` 기록은 남습니다. 커밋하지 않은 변경이 있으면 멈춥니다. `.env`나 로컬 DB처럼 git이 무시하는 파일이 있어도 멈추고, 목록을 보여준 뒤 지울지 물어봅니다. 묻지 않고 지우는 것은 다시 만들 수 있는 `node_modules`, `.venv`, 캐시 폴더뿐입니다.

새 스킬을 추가하는 방법은 [CLAUDE.md](CLAUDE.md)에 있습니다.
