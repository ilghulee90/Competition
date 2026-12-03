# 설계공모 모아보기
1. 이 폴더 전체를 GitHub 저장소(public)에 올립니다.
2. Settings > Secrets and variables > Actions > New repository secret: 이름 `G2B_KEY`, 값은 공공데이터포털 Decoding 인증키.
3. Settings > Pages > Source: Deploy from a branch > main / (root).
4. Actions 탭 > "설계공모 매일 업데이트" > Run workflow 로 첫 실행. 이후 매일 오전 6시(한국시간) 자동 실행.
5. 주소: https://<아이디>.github.io/<저장소이름>/
