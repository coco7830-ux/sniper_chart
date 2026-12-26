# 🎯 스나이퍼 차트 판독기 (GitHub + Vercel 모바일 v2)

Vercel의 `PYTHON_ENTRYPOINT_NOT_FOUND` 오류를 해결하기 위해 모든 API를 단일 기본 엔트리포인트(`api/index.py`)로 통합하고 정적 파일은 `public/` 폴더에 정리한 배포 패키지입니다.

## 배포 방법
1. GitHub 저장소 최상단에 `api/`, `public/`, `vercel.json`이 보이도록 업로드합니다.
2. Vercel에서 해당 저장소를 Import 후 바로 Deploy합니다. (별도 설정 변경 불필요)
3. 완성된 주소를 Safari에서 열어 **공유 → 홈 화면에 추가**하면 앱처럼 사용할 수 있습니다.
