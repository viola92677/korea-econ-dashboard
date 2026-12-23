# 한국 경제 대시보드

ECOS(한국은행)와 KOSIS(국가데이터처) 자료로 만든 24개 지표 대시보드입니다.

## 1. API 키 발급 (무료)
- ECOS: https://ecos.bok.or.kr/api/ → 회원가입 → 인증키 신청
- KOSIS: https://kosis.kr/openapi/ → 회원가입 → 활용신청

키는 코드나 저장소 파일에 적지 마세요.

## 2. GitHub에 올려 자동 갱신하기
1. 새 저장소를 만들고 `index.html`, `fetch_data.py`, `README.md` 를 올립니다.
2. `.github/workflows/update.yml` 은 숨김 폴더라 끌어다 놓기에서 빠질 수 있습니다.
   "Add file → Create new file" 에서 파일 이름에 `.github/workflows/update.yml` 을 입력하고 내용을 붙여 넣으세요.
3. Settings → Secrets and variables → Actions 에 `ECOS_API_KEY`, `KOSIS_API_KEY` 를 등록합니다.
4. Settings → Pages → Source 를 **GitHub Actions** 로 바꿉니다.
5. Actions 탭 → update-dashboard → **Run workflow**. 이후 평일 아침마다 자동 갱신됩니다.

## HTML 파일 하나로 만들기 (GitHub 없이)
Python 3.9 이상이 필요합니다. 압축을 푼 폴더에서 실행하세요.

Windows PowerShell:

    $env:ECOS_API_KEY="발급키"
    $env:KOSIS_API_KEY="발급키"
    python fetch_data.py

Mac 터미널:

    export ECOS_API_KEY="발급키" KOSIS_API_KEY="발급키"
    python3 fetch_data.py

같은 폴더에 생기는 `korea-dashboard.html` 을 더블클릭하면 열립니다. API 키는 이 파일에 들어가지 않습니다.
수치를 새로 받으려면 스크립트를 다시 실행하세요. 그래프를 그리려면 인터넷 연결이 필요합니다.

## 지표와 통계표
| 지표 | 출처 | 통계표 |
|---|---|---|
| 실질 GDP | ECOS | 200Y102 |
| 실업률, 취업자 | ECOS | 901Y027 |
| 청년실업률 | KOSIS | DT_1DA7102S |
| 소비자물가, 근원물가 | ECOS | 901Y009, 901Y010 |
| 생산자물가 | ECOS | 404Y014 |
| 기준금리, 국고채, 환율 | ECOS | 722Y001, 817Y002, 731Y001 |
| 전산업생산, 소매판매, 설비투자 | ECOS | 901Y033, 901Y100, 901Y066 |
| 선행지수 | ECOS | 901Y067 |
| 수출, 무역수지, 경상수지 | ECOS | 901Y118, 301Y013 |
| 주택 착공 | KOSIS | DT_MLTM_5386 |
| 가계신용 | ECOS | 151Y001 |
| 소비자심리, 기업심리 | ECOS | 511Y002, 512Y013 |
| 코스피, 코스닥 | ECOS | 802Y001 |

## 문제가 생기면
Actions 실행 로그에 `!` 로 시작하는 줄이 실패한 지표와 이유입니다. 실패한 지표는 직전 값을 유지하고 화면에 표시됩니다.
