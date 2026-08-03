# Codex Archive Manager

한국어 | [English](README.md)

<p align="center">
  <img src="assets/app-icon.png" width="128" alt="Codex Archive Manager 아이콘">
</p>

VS Code Codex에서 보관한 로컬 채팅을 목록으로 확인하고 복구하는 Windows GUI입니다.
Codex 확장에 보관함 UI가 보이지 않을 때 사용할 수 있습니다.

> 비공식 커뮤니티 도구이며 OpenAI가 개발하거나 보증한 제품이 아닙니다.

## 주요 기능

- 보관된 대화의 스레드 이름, 보관 날짜, 세션 ID 표시
- 선택한 대화를 Codex 공식 `unarchive` 명령으로 안전하게 복구
- 복구 완료 후 VS Code `Reload Window` 실행 여부 확인
- 영어와 한국어 UI 지원(기본 언어는 영어)
- Codex SQLite DB를 직접 수정하지 않음
- 외부 Python 패키지 불필요

## 실행

### 요구 사항

- Windows 10/11
- Python 3.10 이상(`pythonw.exe` 포함)
- VS Code용 OpenAI Codex 확장

### 실행 방법

[최신 GitHub Release](https://github.com/yeongwonyu/codex-archive-manager/releases/latest)에서
`CodexArchiveManager.exe`를 내려받아 더블클릭합니다. Release용 실행 파일에는
Python 설치가 필요하지 않습니다.

소스에서 직접 실행하려면 다음 명령을 사용하세요.

```powershell
python app.py
```

### Windows 실행 파일 빌드

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install pyinstaller==6.16.0
.\build.ps1
```

실행 파일은 `dist\CodexArchiveManager.exe`에 생성됩니다.

## 동작

- `%USERPROFILE%\.codex\archived_sessions`의 JSONL 파일을 검색합니다.
- JSONL의 세션 ID를 기준으로 `session_index.jsonl` 및 최신 `state_*.sqlite`에서 스레드 이름을 찾습니다.
- 파일의 마지막 수정 시각을 보관 날짜로 표시합니다.
- **선택한 채팅 불러오기**는 Codex가 제공하는 `codex unarchive <세션 ID>`를 실행합니다.
- 복구가 끝나면 VS Code 창을 다시 불러올지 확인합니다.
- Portable VS Code처럼 `vscode://` URL 연결이 등록되지 않은 환경에서는
  `Ctrl+Shift+P` → `Developer: Reload Window`를 직접 실행해야 할 수 있습니다.

프로그램은 Codex DB를 직접 수정하지 않습니다.

## 테스트

```powershell
python -m unittest discover -s tests -v
```

## 개인정보 및 보안

프로그램은 로컬 `.codex` 폴더만 읽고 Codex CLI를 실행합니다. 채팅 내용을
네트워크로 전송하지 않습니다. 실제 `.jsonl` 채팅 로그나 `.sqlite` 파일은
GitHub 저장소에 올리지 마세요. 이 프로젝트의 `.gitignore`가 해당 확장자를
기본적으로 제외합니다.

## 라이선스

[MIT License](LICENSE)
