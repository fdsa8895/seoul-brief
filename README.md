# 서울 10~15억 아파트 일일 브리핑

서울 25개 구 10억~15억 아파트 실거래가를 신축·구축·초구축으로 나눠 보여주는 정적 대시보드(Vercel).

- `index.html` — 대시보드 (data.json 을 읽어 그림)
- `data.json` — 매일 GitHub Actions 가 갱신
- `scripts/pipeline.py` — 국토부 실거래가 + 건축물대장 API 수집·분류
- `hoga.csv` — 호가 수동 입력 (구,단지,전용,호가만원,확인일)
- `.github/workflows/daily.yml` — 매일 08:10 KST 실행 → data.json 커밋 → Vercel 자동 배포

## 분류 조건
- 신축: 2010년 이후 준공, 300세대 이상
- 구축: 2009년 이전, 500세대 이상, 용적률 300% 이하
- 초구축: 1995년 이전, 500세대 이상, 용적률 210% 이하

## 설정
1. data.go.kr 에서 「국토교통부_아파트 매매 실거래가 상세 자료」, 「국토교통부_건축HUB_건축물대장정보 서비스」 활용신청
2. GitHub 저장소 Settings → Secrets and variables → Actions → `DATA_GO_KR_KEY` (디코딩 키)
3. Actions 탭 → daily-data → Run workflow 로 첫 실행
