# FraudOps

카드 결제의 사기 위험을 평가해 추가 인증이나 차단을 적용하고, 관리자가 재학습 결과를 바탕으로 운영 모델을 선택하는 이상거래 탐지 시스템(FDS)입니다.

[검증 근거 모음](docs/evaluation/verification-index.md)

> **팀 프로젝트에 신경호의 리팩토링을 더한 저장소입니다.**
>
> | 구분 | 범위 | 내용 |
> | --- | --- | --- |
> | 팀 프로젝트 | [`fce59f1`](https://github.com/Shinkyeongho/fraudops-mlops/tree/fce59f1)까지 | 4명이 함께 만든 FraudOps. 원본은 [팀 저장소](https://github.com/GitJANG961013/fraudops-mlops) |
> | 신경호의 리팩토링 | [그 뒤의 변경](https://github.com/Shinkyeongho/fraudops-mlops/compare/fce59f1...main) | 맡았던 [재학습·드리프트 코드의 리팩토링과 추가 기능](docs/refactoring.md), 팀원이 만든 [백엔드, 전처리·최초 학습, 화면 코드의 구조 정리](docs/refactoring-repository.md). 구조를 정리하면서 화면과 API 동작은 바꾸지 않음 |

## 목차

1. [프로젝트 소개](#1-프로젝트-소개)
   - [1-1 프로젝트 소개](#1-1-프로젝트-소개)
   - [1-2 팀 구성과 역할](#1-2-팀-구성과-역할)
   - [1-3 저장소 구성](#1-3-저장소-구성)
   - [1-4 사용한 데이터와 출처](#1-4-사용한-데이터와-출처)
2. [시스템 설계 및 구현](#2-시스템-설계-및-구현)
   - [2-1 모델 선정](#2-1-모델-선정)
   - [2-2 아키텍처와 기술 스택](#2-2-아키텍처와-기술-스택)
   - [2-3 관리자 대시보드](#2-3-관리자-대시보드)
3. [배포구조 및 흐름](#3-배포구조-및-흐름)
   - [3-1 배포](#3-1-배포)
   - [3-2 이중화](#3-2-이중화)
   - [3-3 재학습 장애 대응과 알림](#3-3-재학습-장애-대응과-알림)
4. [기대 효과와 향후 과제](#4-기대-효과와-향후-과제)
   - [4-1 프로젝트 기대 효과](#4-1-프로젝트-기대-효과)
   - [4-2 한계와 발전 가능성](#4-2-한계와-발전-가능성)
5. [참조 문서](#5-참조-문서)
   - [5-1 문서 모음](#5-1-문서-모음)
   - [5-2 공용 파일](#5-2-공용-파일)
   - [5-3 예외처리](#5-3-예외처리)

## 1. 프로젝트 소개

### 1-1. 프로젝트 소개

FraudOps는 **사기 거래를 놓치는 경우를 줄이면서, 정상 거래가 잘못 차단되는 부담을 최소화**하기 위한 카드 결제 이상거래 탐지 시스템입니다. 거래마다 위험 점수를 산출하고, 위험 수준에 따라 추가 인증이나 결제 차단을 적용합니다.

모델을 비교할 때는 **실제 사기를 얼마나 찾아냈는지**와 **정상 거래를 얼마나 잘못 차단했는지**를 함께 봅니다. 관리자는 이 결과를 바탕으로 현재 모델을 유지할지, 재학습한 후보 모델로 전환할지 결정합니다.

### 1-2. 팀 구성과 역할

| 팀원 | 담당 역할 |
| --- | --- |
| 장기욱 | 프로젝트 리드, FastAPI 백엔드, MySQL 및 인프라 구성 |
| 서정길 | 데이터 분석, 최초 모델 학습 및 선정 |
| 신경호 | Airflow 재학습 자동화, 후보 모델 비교 및 검증 |
| 백선영 | 프론트엔드 설계·구현, 모의 결제와 모델 승격·복구 화면 설계, 운영 지표, 거래 데이터 재생, 화면·API 연동 시험 ([상세](frontend/README.md)) |

### 1-3. 저장소 구성

```text
fraudops-mlops/
├── frontend/        # 백선영 · 모의 결제, 이메일 인증, 관리자 대시보드
├── backend/         # 장기욱 · FastAPI, 거래 점수 산출, 결제 판정 및 인증
├── database/        # 장기욱 · 거래·예측·확정 라벨 스키마와 데이터 적재 SQL
├── ml/              # 서정길 · 데이터 전처리, 최초 모델 학습·선정, 모델 추론 코드
├── airflow/         # 신경호 · 재학습 DAG, 후보 모델 비교 및 실행 설정
├── infrastructure/  # Docker·Kubernetes 배포 구성용 디렉터리
├── docs/            # 프로젝트 기획서, 운영 정책, 평가 자료 및 회의록
└── tests/           # 결제 정책, 관리자 인증, 재학습 검증 테스트
```

프론트 화면과 연동 결과는 [프론트 검증 자료](frontend/docs/evaluation/)에, 팀 공통 자료는 [평가 자료](docs/evaluation/)와 [회의록](docs/meetings/)에 정리했습니다.

### 1-4. 사용한 데이터와 출처

**Kaggle IEEE-CIS Fraud Detection 데이터셋**을 사용했습니다. 거래 데이터 `train_transaction.csv` 590,540건과 기기·브라우저 등 식별 정보 `train_identity.csv` 144,233건을 `TransactionID`로 연결했습니다. 거래 데이터의 `isFraud` 값을 사기 여부의 정답으로 사용해 모델을 학습하고 평가했습니다. [원본 데이터셋](https://www.kaggle.com/competitions/ieee-fraud-detection/data)

## 2. 시스템 설계 및 구현

### 2-1. 모델 선정

**데이터 가공과 미래 정보 유입 방지**

거래와 신원 정보를 `TransactionID`로 왼쪽 결합해 신원 정보가 없는 거래도 평가에 포함했습니다. 최초 학습은 거래일 기준으로 학습(1–101일), 검증(102–130일), 운영 모의(131–161일), 최종 평가(162–182일)를 나눴습니다. 범주·빈도 등 전처리 통계는 학습 구간에서만 적합한 뒤 이후 구간에 같은 규칙을 적용했습니다. 확정 라벨은 정답 변수로 사용하며, 서비스 재학습은 기준 시각 뒤에 확정된 라벨과 허용 출처 외의 라벨을 제외합니다. [데이터 점검과 시간순 분할](docs/evaluation/seo-data-model.md#1-데이터-점검-실행-완료) · [전처리 코드](ml/preprocessing/gold.py) · [서비스 재학습 입력 검증](airflow/dags/fraudops_pipeline/data/service_rows.py)

**최초 운영 모델 선정**

IEEE-CIS 거래를 시간순으로 나누고, **102–130일차의 같은 검증 데이터**에서 다섯 모델을 PR-AUC로 비교했습니다.

| 모델 | 검증 PR-AUC |
| --- | ---: |
| **LightGBM** | **0.666** |
| PyTorch MLP | 0.557 |
| Random Forest | 0.556 |
| 로지스틱 회귀 | 0.488 |
| 결정 트리 | 0.443 |

실제 사기의 **70%를 잡는 같은 조건**에서도, 사기로 표시한 거래 중 실제 사기 비율은 LightGBM **41.8%**, Random Forest **27.8%**, PyTorch MLP **27.2%**였습니다. 정상 거래를 덜 잘못 표시한 LightGBM을 **최초 운영 모델 v1**로 선정했습니다. 이 실험은 MLflow의 `fraudops-initial-training` Run `298ae926020949f791d59daf51068a9e`와 `fraud-model` v1에 연결됩니다. [최초 학습 결과서](docs/evaluation/01-initial-training-report.md) · [MLflow 실행 기록](docs/evaluation/seo-data-model.md#자료-위치-팀장님-요청-항목별)

**재학습 후보와 평가 결과**

전체 입력값의 **44.2%가 비어 있었고**, 비어 있는 항목 자체도 사기 판단에 도움이 됐습니다. 이런 결측값과 여러 거래 특성의 조합을 다룰 수 있는 **LightGBM과 XGBoost**를 재학습 후보로 선정했습니다. [모델 선정 리포트](docs/evaluation/03-data-characteristics-model-fit.pdf)

동일한 평가 거래 **58,731건**에서 LightGBM은 승인 조건 5개를 충족했고, XGBoost는 71점·81점 구간의 사기 탐지 기준에 미달했습니다. 팀 테스트 Registry에 등록한 적용 검토 후보는 **LightGBM `@challenger` 버전 `2`**입니다. [후보 비교·등록 근거](docs/evaluation/verification-index.md#모델-선정과-후보-등록)

### 2-2. 아키텍처와 기술 스택

#### 결제 흐름에서 FraudOps의 위치

일반 카드 결제에서 PG사는 쇼핑몰의 승인 요청을 카드사에 전달합니다. FraudOps는 이 **승인 요청 전에 거래 위험을 확인하는 단계**를 모의 결제로 구현했습니다. [토스페이먼츠 개발자센터 · PG 결제 흐름](https://docs.tosspayments.com/resources/glossary/pg#pg-결제-흐름)

![쇼핑몰이 FraudOps에 거래 정보를 보내 판정 결과를 받고, 진행 가능한 거래만 PG사를 거쳐 카드사에 승인 요청하는 관계도](docs/evaluation/fraudops-pg-relationship.png)

쇼핑몰이 거래 정보를 보내면 **FraudOps가 쇼핑몰에 `진행`, `이메일 추가 인증`, `차단` 중 하나를 반환**합니다. 실제 결제에 적용할 경우 쇼핑몰은 진행 판정을 받았거나 추가 인증에 성공한 거래만 PG에 승인 요청을 보냅니다. 그림의 점선은 이 실제 승인 경로를 설명하기 위한 참고 흐름입니다.

#### 운영 흐름

![FraudOps 운영 흐름. 모의 결제와 위험 판정, 확정 거래 조회, 재학습 후보 평가와 관리자 검토](docs/evaluation/fraudops-operating-flow.png)

1. **결제 시점** — FastAPI가 운영 모델로 거래의 위험 점수를 계산하고, 결제 판정과 사유를 거래 ID에 연결해 저장합니다.
2. **결제 이후** — Airflow가 확정 거래를 읽어 재학습 조건을 확인합니다. 조건을 충족하면 새 후보를 학습해 운영 모델과 비교합니다. 후보 승인, 운영 반영, 복구는 [재학습 운영모델 교체 기준](#재학습-운영모델-교체-기준)에 정리했습니다.

#### 결제 판정 기준

유사 결제 사기 탐지 서비스의 공개 정책을 검토했습니다. 서비스마다 위험 점수의 산정 방식과 추가 인증·차단 조건이 달라, FraudOps의 PG 승인 요청 전 판정에 그대로 적용할 수 있는 임계값은 확인하지 못했습니다. 그래서 **51·71·81점을 시연용 초기 기준**으로 정하고, 이후 v1 모델의 **평가 거래 58,731건(IEEE-CIS 162~182일차)**으로 각 구간을 검토했습니다. 중간 위험 구간에는 정상 거래도 87건 있어 고객에게 추가 인증 기회를 주고, 가장 높은 구간에서 즉시 차단합니다. [유사 서비스 정책 사례](docs/evaluation/feedback-round-1/threshold-policy.md#다른-서비스와-논문은-어떻게-잡나) · [점수 구간별 평가 결과](docs/evaluation/feedback-round-1/threshold-policy.md#3-4-데이터의-점수-분포)

| 위험 점수 | 결제 처리 | 평가 거래 | 실제 사기 비율 |
| --- | --- | ---: | ---: |
| 51점 미만 | 결제 진행 | 57,200건 | 2.1% |
| 51점 이상 71점 미만 | 결제 진행 및 위험 신호 기록 | 399건 | 33.6% |
| 71점 이상 81점 미만 | 이메일 추가 인증, 성공 시 같은 거래로 진행 | 147건 | 40.8% |
| 81점 이상 | 즉시 차단 | 985건 | 82.7% |

같은 평가 거래에서 한 번에 한 기준만 5점씩 옮겨 비교했습니다. 아래 표에서 미탐 사기는 **추가 인증 없이 진행된 사기 거래**입니다. [인접 임계값 비교 결과](docs/evaluation/feedback-round-1/threshold-policy.md#3-점검-결과)

| 추가 인증 기준 | 즉시 차단 기준 | 미탐 사기 | 정상 차단 | 추가 인증 요청 |
| ---: | ---: | ---: | ---: | ---: |
| 66점 | 81점 | 1,297건 | 170건 | 239건 |
| **71점** | **81점** | **1,334건** | **170건** | **147건** |
| 76점 | 81점 | 1,360건 | 170건 | 71건 |
| 71점 | 76점 | 1,334건 | 207건 | 76건 |
| 71점 | 86점 | 1,334건 | 131건 | 238건 |

예를 들어 인증 기준을 66점으로 낮추면 미탐 사기가 37건 줄고 추가 인증 요청은 92건 늘어납니다. 51점은 결제 결과에 영향을 주지 않는 기록 기준으로, 46·51·56점에서 위험 신호 기록이 각각 524·399·287건이었습니다. 현재는 이 비교 결과를 바탕으로 시연 기준을 유지합니다. 향후 **PG 승인 요청 전이라는 판정 시점과 추가 인증·차단 조건이 유사해 우리 서비스에도 적용할 수 있는 운영 기준**이 확인되면, 우리 거래 데이터에서 미탐·정상 차단·인증 부담을 다시 검증하고 그 기준에 맞춰 임계값을 조정합니다. [51점 기준 비교](docs/evaluation/feedback-round-1/threshold-policy.md#3-3-51점위험-신호-기록을-앞뒤로-옮기면)

백엔드는 관리자 정책 API에서 기준과 변경 이력을 저장합니다. 새 기준은 다음 신규 결제부터 적용되고, 기존 거래와 진행 중인 인증은 처음 적용한 정책을 유지합니다. Airflow 재학습 DAG는 실행을 시작할 때 DB의 현재 정책을 읽고 같은 실행에서 그 기준을 사용합니다. 관리자 정책 화면 연동은 후속 작업입니다. [정책 API와 검증 범위](backend/docs/score-policy.md)

처음 보는 기기나 브라우저 값은 관리자 화면의 **검토 사유**로 표시합니다.

**평가 단위와 운영 비용**은 결제 승인 전 판정을 받은 **거래 1건**을 기준으로 집계합니다. 임계값 점검의 예시 비용은 `미탐 사기 금액 + 추가 인증 구간 사기 금액 × 20% + 정상 차단 건수 × 차단 단가 + 추가 인증 요청 건수 × 인증 단가`입니다. 20%는 추가 인증 구간 사기 금액 중 손실로 남는 비율을 가정한 값입니다. 차단·인증 단가도 비교용 가정이며, 인증 중 결제 포기로 인한 손실은 계산에 포함하지 않았습니다. [비용 가정과 임계값 비교](docs/evaluation/feedback-round-1/threshold-policy.md#2-점검-방법) · [미탐 금액과 혼동행렬 집계](docs/evaluation/kyeongho-frontend-comparison-handoff.md)

**대표 오류 사례**에서는 신원 정보가 없는 고액 사기 거래를 두 모델 모두 통과시켰고, 사기 거래와 유사한 모바일 패턴의 정상 거래를 두 모델 모두 차단했습니다. 신원 정보가 부족한 구간과 정상 차단에 민감한 거래군은 실제 결제 환경에 적용하기 전에 별도로 확인할 필요가 있습니다. [오탐·미탐 사례와 점수](docs/evaluation/seo-data-model.md#3-4-대표-오류-사례-후보-lightgbm-시드-42)

#### 역할별 기술 스택

| 영역 | 역할 | 기술 |
| --- | --- | --- |
| 프론트엔드 | 모의 결제, 이메일 인증, 관리자 대시보드 | `React` `TypeScript` `Vite` |
| 백엔드 | 거래·관리자 API, 위험 점수 산출, 결제 정책, 인증 메일 발송 | `Python` `FastAPI` `SQLAlchemy` `SMTP` |
| 저장 | 거래·예측·결제 판정·확정 라벨 저장 | `MySQL` |
| 모델 학습 | 거래 데이터 전처리, 최초 모델 선정, 후보 학습 및 성능 비교 | `pandas` `scikit-learn` `LightGBM` `XGBoost` |
| 재학습 자동화 | 확정 거래 조회, 재학습 조건 확인, 후보 평가 | `Apache Airflow` |
| 모델 관리 | 실험 지표, 모델 버전, 서빙 파일 관리 | `MLflow` |
| 로컬 실행 | 백엔드 이미지 빌드와 Airflow 실행 | `Docker` `Docker Compose` |

#### 데이터 저장 구조

| 저장소 | 이름 | 내용 |
| --- | --- | --- |
| MySQL | `transactions` | 거래 ID, 금액, 결제 시점의 모델 입력값 |
| MySQL | `predictions` · `decisions` | 적용 모델 버전, 위험 점수, 결제 처리 결과와 사유 |
| MySQL | `transaction_review_signals` | 처음 보는 기기·브라우저 등 관리자 검토 사유 |
| MySQL | `fraud_labels` | 거래 ID로 연결된 사후 정상·사기 여부, 확정 시각, 출처 |
| MLflow | 모델 Registry · `serving/` | 모델 버전, 학습·평가 기록, 전처리·입력 명세·검증 샘플 |

### 2-3 관리자 대시보드

FraudOps 운영 콘솔은 모의 결제에서 발생한 거래를 **하나의 거래 ID**로 추적합니다. 결제 화면에는 진행 여부와 추가 인증 상태가 표시됩니다. 관리자는 대시보드와 알림에서 거래 상세를 열어 판정 사유, 모델·정책 버전, 최근 인증 결과를 조회합니다.

#### 관제 흐름

```mermaid
flowchart LR
    A[모의 결제 요청] --> B[FastAPI 위험 점수 산출 및 거래 저장]
    B --> C[결제 진행]
    B --> D[이메일 추가 인증]
    D -->|인증 성공| C
    D -->|오입력 5회 또는 재발송 후 재만료| E[인증 실패로 차단]
    B -->|81점 이상| F[즉시 차단]
    C --> G[관리자 거래 상세]
    E --> J[고위험 알림]
    F --> J
    J --> G
    G -->|연결된 알림이 있으면| H[읽음 처리 및 미확인 수 갱신]
    G -->|처음 보는 기기·브라우저 값 등| I[새 패턴 검토 사유 및 확정 상태 확인]
```

대시보드는 선택한 날짜의 위험 탐지·고위험 차단·확정 사기 집계와 전체 미확인 알림 수를 표시합니다. **고위험 차단 수**는 81점 이상 즉시 차단을 집계합니다. **미확인 알림 수**에는 이메일 인증에 최종 실패해 차단된 거래도 포함됩니다. 고위험 알림에서 같은 거래의 상세로 이동하며, 새 패턴 검토 화면에는 결제 판정과 사후 확정 상태가 함께 표시됩니다.

결제 금액 형식이 잘못되면 HTTP `422`를 반환하고, 모델 응답이 제한 시간을 넘기면 거래를 `HELD`로 보류합니다. [결제 API·관리자 콘솔 검증 근거](docs/evaluation/verification-index.md#결제-api와-관리자-콘솔)

#### 화면

아래는 **샘플 모드와 팀 테스트 환경**의 시연 화면입니다. 모델 관리에는 고정 백테스트가, 이메일 인증 실패 화면에는 테스트 거래의 차단과 알림이 표시됩니다. [화면과 API 응답 기록](docs/evaluation/verification-index.md#결제-api와-관리자-콘솔)

각 미리보기를 누르면 원본 화면을 볼 수 있습니다.

<table>
  <tr>
    <td align="center" valign="top"><strong>모의 결제</strong><br><a href="frontend/docs/guides/readme-demo/payment.png"><img src="frontend/docs/guides/readme-demo/previews/payment.jpg" width="400" alt="금액을 입력하고 결제 판정을 요청하는 모의 결제 화면"></a></td>
    <td align="center" valign="top"><strong>이메일 인증번호 5회 오입력으로 차단</strong><br><a href="frontend/docs/guides/readme-demo/email-otp-failed.png"><img src="frontend/docs/guides/readme-demo/previews/email-otp-failed.jpg" width="400" alt="인증번호를 다섯 번 잘못 입력해 결제가 차단된 화면"></a></td>
  </tr>
  <tr>
    <td align="center" valign="top"><strong>관리자 로그인</strong><br><a href="frontend/docs/guides/readme-demo/admin-login.jpg"><img src="frontend/docs/guides/readme-demo/previews/admin-login.jpg" width="400" alt="운영 콘솔 관리자 로그인 화면"></a></td>
    <td align="center" valign="top"><strong>운영 대시보드</strong><br><a href="frontend/docs/guides/readme-demo/dashboard.png"><img src="frontend/docs/guides/readme-demo/previews/dashboard.jpg" width="400" alt="샘플 집계와 모델 운영 단계를 보여 주는 운영 대시보드"></a></td>
  </tr>
  <tr>
    <td align="center" valign="top"><strong>고위험 알림 · 즉시 차단과 인증 실패</strong><br><a href="frontend/docs/evaluation/20-alerts-unread-3-otp-yellow.png"><img src="frontend/docs/guides/readme-demo/previews/alerts.jpg" width="400" alt="81점 즉시 차단과 이메일 인증 실패가 함께 표시된 알림 목록"></a></td>
    <td align="center" valign="top"><strong>거래 상세</strong><br><a href="frontend/docs/guides/readme-demo/transaction-detail.png"><img src="frontend/docs/guides/readme-demo/previews/transaction-detail.jpg" width="400" alt="샘플 거래의 위험 점수와 차단 사유를 보여 주는 거래 상세"></a></td>
  </tr>
  <tr>
    <td align="center" valign="top"><strong>새 패턴 검토 대상</strong><br><a href="frontend/docs/guides/readme-demo/retraining-review.png"><img src="frontend/docs/guides/readme-demo/previews/retraining-review.jpg" width="400" alt="샘플 거래 목록과 실행 이력을 보여 주는 재학습 검토 화면"></a></td>
    <td align="center" valign="top"><strong>모델 관리 · 백테스트 예시</strong><br><a href="frontend/docs/guides/readme-demo/models.png"><img src="frontend/docs/guides/readme-demo/previews/models.jpg" width="400" alt="기준 모델과 재학습 후보를 비교하는 모델 관리 화면"></a></td>
  </tr>
  <tr>
    <td align="center" valign="top"><strong>이전 운영 버전으로 복구</strong><br><a href="frontend/docs/guides/readme-demo/rollback.jpg"><img src="frontend/docs/guides/readme-demo/previews/rollback.jpg" width="400" alt="직전 운영 버전으로 복구하는 확인 화면과 전환·복구 예시 이력"></a></td>
    <td align="center" valign="top"><strong>드리프트 감시 · 7일 비교</strong><br><a href="frontend/docs/guides/readme-demo/drift-7day.png"><img src="frontend/docs/guides/readme-demo/previews/drift-7day.jpg" width="400" alt="Run ID manual__seven-day-drift-20261224, 비교 기간 12월 17일부터 24일까지 7일, 거래 금액 0.5902·위험 점수 2.0159·결제 단계 0.7524가 모두 판정 보류로 표시된 드리프트 화면"></a><br><sub>기준(7일·5건)·비교(7일·121건) 구간에 같은 모델 거래가 각각 1,000건 이상이 되지 않아 PSI가 높아도 <strong>판정 보류</strong> (<a href="docs/evaluation/feedback-round-1/drift-monitor/README.md">판정 기준</a> · <a href="frontend/docs/evaluation/feedback-round-1/drift-7day-20261224-api.json">7일 Run 결과</a>)</sub></td>
  </tr>
  <tr>
    <td colspan="2" align="center"><strong>실제 모델 추가 인증 흐름 · 거래 #131</strong> — 실제 LightGBM v1에 0 USD 재현 입력을 보내 78점을 받아 이메일 추가 인증 후 같은 거래로 진행 (①→④ 순서)</td>
  </tr>
  <tr>
    <td align="center" valign="top"><strong>① 실제 모델 판정 · 추가 본인 확인 요청</strong><br><a href="frontend/docs/guides/readme-demo/real-model-otp-1-request.png"><img src="frontend/docs/guides/readme-demo/previews/real-model-otp-1-request.jpg" width="400" alt="실제 LightGBM v1 판정으로 거래 131이 78점을 받아 추가 본인 확인 필요가 표시된 결제 화면"></a><br><sub>실제 LightGBM v1 판정 · 거래 #131 78점 → 추가 본인 확인 필요 (71~80점)</sub></td>
    <td align="center" valign="top"><strong>② 테스트 메일함 · 인증번호 메일</strong><br><a href="frontend/docs/guides/readme-demo/real-model-otp-2-mail.png"><img src="frontend/docs/guides/readme-demo/previews/real-model-otp-2-mail.jpg" width="400" alt="테스트 메일함 Mailpit에 수신된 거래 131 결제 인증번호 메일 화면"></a><br><sub>테스트 메일함 · 거래 131 인증번호 메일 (16:00)</sub></td>
  </tr>
  <tr>
    <td align="center" valign="top"><strong>③ 인증 후 같은 거래 #131 진행</strong><br><a href="frontend/docs/guides/readme-demo/real-model-otp-3-proceed.png"><img src="frontend/docs/guides/readme-demo/previews/real-model-otp-3-proceed.jpg" width="400" alt="이메일 인증 성공 후 같은 거래 131로 정상 진행된 결제 화면"></a><br><sub>인증 성공 후 같은 거래 #131로 정상 진행</sub></td>
    <td align="center" valign="top"><strong>④ 관리자 거래 상세 · #131</strong><br><a href="frontend/docs/guides/readme-demo/real-model-otp-4-admin-131.png"><img src="frontend/docs/guides/readme-demo/previews/real-model-otp-4-admin-131.jpg" width="400" alt="관리자 거래 상세에서 거래 131의 위험 점수 78, 모델 버전 1, 이메일 인증 VERIFIED가 표시된 화면"></a><br><sub>관리자 화면: 위험 점수 78 · 모델 버전 1 · 인증 VERIFIED<br><a href="infrastructure/kubernetes/evidence/backend-real-model-otp-request-2026-12-22.json">재현 입력(0 USD)</a> · <a href="infrastructure/kubernetes/evidence/backend-real-model-otp-2026-12-22.md">실제 모델 기록</a></sub></td>
  </tr>
</table>

고위험 알림 목록에서는 **81점 이상 즉시 차단**을 빨간색으로, **이메일 인증 실패로 인한 차단**을 노란색으로 구분합니다. 이메일 인증 실패 알림에는 `인증번호 5회 틀림`이나 `인증 시간 만료`처럼 구체적인 사유가 표시됩니다. [인증번호 5회 오입력 알림 확대 화면](frontend/docs/guides/readme-demo/email-otp-failed-alert.png)

위 **이전 운영 버전으로 복구** 캡처는 예시 이력입니다. 팀 테스트 환경에서는 전환 작업자를 활성화하고 관리자 API로 실제 LightGBM v2를 승격한 뒤 v1으로 복구했습니다. 관리자 화면에도 두 전환이 모두 적용 완료로 표시됐습니다. [실제 관리자 화면](frontend/docs/evaluation/feedback-round-1/captures/model-v2-promotion-v1-rollback.png) · [두 파드·결제 응답 검증](infrastructure/kubernetes/evidence/backend-team-model-rollout-2026-12-21.md)

#### 시연 순서

1. **모의 결제**에서 정상 진행, 75점 이메일 추가 인증, 81점 즉시 차단을 시연합니다. 모의 점수 환경은 입력 금액을 점수로 사용합니다. 검증에서 75점 거래 `#3`은 이메일 인증 후 같은 ID로 진행됐고, 개별 요청은 판정 18ms, 인증번호 발송 115ms, 인증 확인 65ms였습니다. [인증 성공 및 응답 시간 화면](frontend/docs/evaluation/22-email-otp-latency-20261221.png) · [실제 모델 결제 재생의 판정과 p95](infrastructure/kubernetes/evidence/backend-replay-2026-12-21.md)
2. **관리자 로그인 → 운영 대시보드 → 고위험 알림 → 거래 상세**로 이동합니다. 노란색 인증 실패 배지에서 거래 상세를 열고, 알림을 읽음 처리합니다.
3. **새 패턴 검토 → 재학습 실행 이력 → 모델 관리**로 이동합니다. 검토 사유와 확정 상태를 조회한 뒤, 완료된 후보 비교 결과를 엽니다. 비교 결과가 없으면 고정 백테스트 자료가 표시됩니다.

**실제 모델 판정과 이메일 추가 인증** — 팀 테스트에서 LightGBM v1이 거래 `#130`에 **78.2081605점**을 반환해 이메일 추가 인증을 요청했습니다. 테스트 메일함의 인증번호를 확인한 뒤 같은 거래 ID가 `AUTH_REQUIRED`에서 `PROCEED`로 전환됐습니다. [재현 입력·API 응답·응답 시간](infrastructure/kubernetes/evidence/backend-real-model-otp-2026-12-22.md)

[시연 단계별 근거](docs/evaluation/verification-index.md#결제-api와-관리자-콘솔) · [Airflow 재학습·복구 근거](docs/evaluation/verification-index.md#재학습과-운영-감시)

#### 화면 구성

| 화면 | 경로 | 확인하는 내용 |
| --- | --- | --- |
| 모의 결제 | `/payment` | 결제 판정, 이메일 인증 요청·결과, 인증 전후 거래 ID |
| 관리자 로그인 | `/admin/login` | 관리자 세션으로 운영 화면에 접속 |
| 운영 대시보드 | `/admin` | 위험 탐지·고위험 차단·확정 사기·미확인 알림 집계, 최근 거래 |
| 거래 내역·상세 | `/admin/transactions`, `/admin/transactions/:id` | 거래별 점수, 판정 사유, 모델·정책 버전, 최근 인증 결과 |
| 고위험 알림 | `/admin/alerts` | 81점 이상 즉시 차단과 이메일 인증 실패 차단 알림, 거래 상세 이동, 읽음 처리 |
| 새 패턴·재학습 검토 | `/admin/review` | 검토 사유와 확정 상태 조회, 확정 거래 선택, Airflow 재학습 요청 및 실행 결과 확인 |
| 성능·비용 분석 | `/admin/errors` | v1과 재학습 후보의 정밀도·재현율·혼동행렬, 51·71·81 기준별 오탐·미탐 비용 비교 |
| 드리프트 | `/admin/drift` | 최신 감시 Run ID, 거래 금액·위험 점수 분포 변화(PSI), 확정 라벨 기반 재현율, 고정 백테스트 |
| 시스템 상태 | `/admin/connections` | 결제 요청부터 관리자 화면까지 각 단계와 화면별 API 연결 상태 |
| 모델 관리 | `/admin/models` | 완료된 재학습 실행의 후보 비교, Registry `champion`과 실제 서빙 버전, 전환·복구 요청과 이력. 전환 실행에는 작업자 활성화가 필요합니다. |
| 과거 거래 재생 | `/replay` | 원본 CSV가 준비된 환경에서 IEEE-CIS 운영 시뮬레이션 구간의 거래를 시간순으로 결제 API에 전송 |

#### 드리프트 감시

관리자 화면은 `GET /admin/monitoring/drift`에서 최신 성공 결과를 조회합니다. 팀 테스트 Airflow에서 `fraudops_drift_monitor`를 수동 실행했고 `manual__runtime-9255239-20261221T092629Z`의 API 응답과 Airflow 결과가 일치했습니다. 거래 금액 PSI는 **0.871158**, 위험 점수 PSI는 **3.366078**입니다. 기준·비교 구간은 각각 16건과 107건으로 두 지표 모두 판정 보류였고, 확정 라벨이 없어 재현율은 라벨 대기였습니다. 자동 실행 일정은 구성 대기 중입니다. [팀 테스트 Run의 API 응답과 Airflow 결과](infrastructure/kubernetes/evidence/backend-team-drift-runtime-2026-12-21.json) · [고정 백테스트](docs/evaluation/kyeongho-challenger-monitoring/README.md#5번-고정-백테스트-집계)

7일 비교를 적용한 Run `manual__runtime-8150732-20261221T094916Z`에서는 화면의 거래 금액 PSI **0.8712**, 위험 점수 PSI **3.3661**, 결제 단계 PSI **0.5590**이 같은 Run의 API 응답과 일치했습니다. 세 지표 모두 표본 부족으로 판정 보류였습니다. [프론트 화면 대조 기록](frontend/docs/evaluation/feedback-round-1/README.md#확인-완료) · [7일 Run API 응답과 Airflow 결과](infrastructure/kubernetes/evidence/backend-team-drift-seven-day-2026-12-21.json)

#### 재학습 요청 화면

관리자 메뉴의 **재학습 검토**(`/admin/review`)에서 왼쪽 목록으로 거래의 검토 사유와 사후 확정 상태를 확인합니다. 오른쪽 **재학습 요청** 패널은 확정 거래를 선택하고 요청 사유를 입력해 Airflow 실행을 요청하기 위한 화면입니다.

![공유 데모 사이트의 재학습 검토 전체 화면. 왼쪽에 샘플 거래와 실행 이력, 오른쪽에 비활성화된 요청 패널이 표시됩니다.](frontend/docs/guides/readme-demo/retraining-review.png)

관리자가 로그인한 뒤 **확정 거래 선택 → 요청 사유 입력 → 재학습 요청** 순서로 실행합니다. 아래쪽 이력에서 요청 ID, Airflow Run ID, 진행 상태와 완료·실패한 실행의 결과를 확인할 수 있습니다.

#### 재학습 운영모델 교체 기준

기존 운영 모델이 충분히 학습하지 못한 사기 패턴을 반영하기 위해, 기존 확정 거래에 새로 확정된 거래를 더해 후보 모델을 학습합니다.

1. **확정 결과 수집** — 기존 학습 데이터의 확정 라벨과 새로 들어온 확정 라벨을 거래 ID 기준으로 합칩니다. 카드사 연동이 완료되면 카드사가 사기로 최종 확정한 결과도 원래 거래와 연결해 신규 사기 라벨로 사용합니다. 미확정 거래와 중복 거래는 학습 집계에서 제외합니다.
2. **재학습 시작** — 정상과 사기를 합한 **신규 확정 거래가 10,000건 이상**이고, 이번 학습셋에서 **기존 확정 사기와 신규 확정 사기를 합해 300건 이상**이면 Airflow가 후보 모델을 학습합니다.
3. **운영 모델 교체 판단** — 후보는 선택 구간 AP 순으로 검토하고, 별도 평가 구간에서 운영 모델과 같은 거래로 비교합니다. 승인 기준은 PR-AUC 0.005 이상 개선, 71·81점 이상 재현율 각각 유지, 81점 이상 정밀도 하락 2%p 이내, 전체 거래 중 81점 이상 비율의 상대 변화 30% 이내입니다. 다섯 조건을 모두 통과한 후보만 적용 검토 대상으로 선정하고, 통과 후보가 없으면 기존 모델을 유지합니다. [공용 승인 기준](ml/training/evaluate.py) · [기준 미달·운영 유지 시험](docs/evaluation/kyeongho-final-evidence/two-candidate/verification.md)
4. **관리자 승인과 복구** — 등록된 `@challenger`에 대해 관리자가 사유와 함께 승격을 요청합니다. 작업자가 FastAPI 파드의 실제 로드 버전을 확인한 뒤 Registry `champion`을 변경합니다. 복구는 직전 모델과 해당 전처리 묶음을 적용하며, 담당자·시각·사유·이전/목표 버전·처리 상태를 기록합니다. [승격·복구 활성화 안내](infrastructure/kubernetes/README.md#관리자-승격복구-활성화)

**팀 테스트 Registry에서 실제 후보 검증**

| 단계 | 확인 결과 |
| --- | --- |
| 후보 평가와 등록 | 평가 거래 58,731건에서 승인 조건 5개를 충족한 LightGBM을 팀 Registry의 `@challenger` v2로 등록했습니다. [후보 비교와 등록 근거](docs/evaluation/verification-index.md#모델-선정과-후보-등록) |
| 관리자 승인 후 v2 승격 | 로그인한 관리자의 API 요청이 완료됐고, Registry `champion`과 두 FastAPI 파드가 모두 v2를 반환했습니다. 결제 거래 `#125`도 응답 버전이 v2였습니다. |
| v1 복구 | 관리자 복구 요청이 완료됐고, Registry `champion`과 두 파드, 결제 거래 `#126`이 모두 v1로 돌아왔습니다. |

후보 평가 Airflow Run ID, 등록 MLflow Run ID, 두 전환 요청 ID와 각 파드·결제 응답을 실행 기록에 함께 남겼습니다. [승격·복구 실행 기록과 응답 JSON](infrastructure/kubernetes/evidence/backend-team-model-rollout-2026-12-21.md)

[Airflow 재학습 기준](airflow/README-service-retraining.md) · [새 패턴 비교 기준](docs/evaluation/kyeongho-training-fraud-gate.md#신규-패턴-비교-리포트)

#### 사용 기술

| 기술 | 적용 |
| --- | --- |
| React · TypeScript | 운영 화면 구성과 거래·알림·인증 응답 타입 정의 |
| React Router | 관리자 화면과 거래 ID별 상세 화면 연결 |
| Vite 개발 프록시 | `/api`를 관리자 API로, `/pay/`를 결제 API로 전달 |
| FastAPI · 세션 쿠키 | 관리자 로그인·세션 확인, 거래·알림 조회 및 읽음 처리 |
| HTTP 주기 조회 | 대시보드와 알림 자동 갱신. 알림을 읽으면 서버에서 목록을 다시 조회 |

## 3. 배포구조 및 흐름

### 3-1 배포

처음 설치한다면 [구축 매뉴얼](docs/FraudOps_구축_매뉴얼.md)을 따라 진행합니다. 로컬 실행부터 모델 학습, MySQL, Kubernetes 배포, Airflow 재학습까지 단계별 명령과 정상 결과를 정리했습니다.

Docker Desktop의 단일 노드 Kubernetes에서 프론트엔드, FastAPI, Redis, Airflow를 배포했습니다. 프론트엔드의 관리자·결제 API 요청은 Kubernetes Service를 거쳐 준비 상태인 FastAPI 파드로 전달됩니다. FastAPI Deployment는 복제본을 **2개** 유지합니다.

```mermaid
flowchart LR
    browser["관리자 웹 · 모의 결제"] --> front
    subgraph k8s["Docker Desktop Kubernetes · 단일 노드"]
        front["프론트엔드"] -->|관리자·결제 API| svc["FastAPI Service"]
        svc --> a["FastAPI 파드 A"]
        svc --> b["FastAPI 파드 B"]
        a --> redis["Redis · 관리자 세션"]
        b --> redis
        airflow["Airflow · 재학습"]
    end
    a --> mysql["호스트 MySQL · 거래·판정·인증 상태"]
    b --> mysql
    replay["IEEE-CIS 재생 CSV · PVC"] --> front
    mlflow["MLflow 테스트 Registry · 모델·전처리"] -->|기동 시 같은 버전 로드| a
    mlflow --> b
    airflow -->|확정 라벨 조회| mysql
    airflow -->|기준 모델 조회·후보 등록| mlflow
```

각 FastAPI 파드는 MLflow에서 같은 숫자 버전의 모델과 전처리 묶음을 로드하고, 샘플 점수를 검증한 뒤 서비스를 시작합니다. 배포 구성과 설정은 [Kubernetes 배포 문서](infrastructure/kubernetes/README.md)에 정리했습니다.

배포 스크립트는 `database/train_transaction.csv`를 거래 재생용 PVC에 적재합니다. 재생 요청은 프론트의 `/pay/transactions`를 통해 FastAPI에 전달되며, 관리자 화면에서 거래 ID·모델 버전·판정을 조회할 수 있습니다. [거래 재생·p95 측정 근거](docs/evaluation/verification-index.md#거래-재생과-응답-시간)

### 3-2 이중화

1. **정상 상태**에서는 두 파드가 모두 요청을 처리합니다. 관리자 세션은 Redis에서, 거래와 이메일 인증 상태는 MySQL에서 공유하므로 연속된 요청이 서로 다른 파드에 도착해도 이어서 처리할 수 있습니다.
2. **파드 한 개가 중단되면** Kubernetes Service가 준비 상태인 파드로 요청을 전달합니다. 다른 파드에서도 기존 세션으로 조회하고, 같은 거래의 결제 재요청과 이메일 인증을 이어갈 수 있습니다.
3. **자동 복구 시** Deployment가 새 파드를 시작합니다. 새 파드는 모델 로드·샘플 검증과 준비 상태 검사(`/health/ready`)를 마친 뒤 요청을 받습니다.

이 구성의 장애 전환 범위는 **단일 노드 내부의 FastAPI 파드**입니다. [장애 전환·노드 중단·모델 복구 시험 근거](docs/evaluation/verification-index.md#배포와-파드-장애-전환)

### 3-3 재학습 장애 대응과 알림

Airflow는 조회·검사·학습 단계에 시간 제한을 두고, DB 연결이나 시간 초과처럼 일시적일 수 있는 오류를 한 번 재시도합니다. 입력·계약 오류는 원인 코드를 남기고 즉시 실패로 처리합니다.

태스크가 마지막 시도에서 실패하면 설정된 운영 수신자에게 실행당 한 통의 알림을 보냅니다. 메일에는 DAG·Run ID, 실패 작업, 오류 종류와 원인 코드, 발생 시각, 로그 링크를 담습니다. SMTP 오류는 로그에 기록하고 DAG의 실패 상태를 유지합니다. [재학습 예외처리](docs/exception-handling/retraining.md) · [최종 실패 메일 수신 근거](docs/evaluation/retraining-failure-mail-2026-12-21.md)

결제 API의 예측 타임아웃은 거래 보류와 운영 집계로, Airflow 요청 잠금은 최종 실패 메일 수신으로 각각 검증했습니다. 파드 장애 전환과 실제 모델 승격·복구 기록도 검증 목차에서 확인할 수 있습니다. [장애·복구·알림 검증 범위](docs/evaluation/verification-index.md#장애복구알림-검증-범위)

## 4. 기대 효과와 향후 과제

### 4-1 프로젝트 기대 효과

- **사기 거래로 인한 손실과 정상 거래의 오차단 감소**

  결제 승인 요청 전에 거래 위험을 평가합니다. 위험이 높은 거래는 차단하고, 중간 위험 구간의 거래에는 이메일 추가 인증을 요청합니다. 인증에 성공한 고객에게는 같은 거래로 결제를 이어갈 수 있게 해 정상 거래가 차단되는 부담을 줄일 수 있습니다.

- **이상거래 대응과 판정 근거 확인 간소화**

  관리자는 고위험 알림에서 거래 상세로 이동해 위험 점수, 판정 사유, 인증 결과, 적용 모델 버전을 확인할 수 있습니다. 결제 요청부터 판정과 인증까지 같은 거래 ID로 추적할 수 있어 처리 경위를 파악하기 쉽습니다.

- **새로운 사기 패턴에 대응하는 모델 운영**

  사후 확정된 거래를 재학습에 활용하고, 같은 평가 데이터에서 운영 모델과 후보 모델의 사기 탐지 성능과 정상 거래 오차단을 비교합니다. 관리자는 이 결과를 근거로 운영 모델의 유지 또는 교체를 판단할 수 있습니다.

### 4-2 한계와 발전 가능성

![FraudOps AS-IS와 TO-BE. 과거 거래와 모의 결제 검증에서 PG·카드사 테스트 환경 검증으로, 전체 평가 거래의 모델 비교에서 새 사기 패턴별 재학습 검증으로 확장하는 계획](docs/evaluation/fraudops-as-is-to-be.png)

## 5. 참조 문서

### 5-1 문서 모음

| 담당 | 먼저 볼 문서 | 확인할 내용 |
| --- | --- | --- |
| 장기욱 · 백엔드·DB·인프라 | [MySQL 구성](database/README.md) · [Kubernetes 배포](infrastructure/kubernetes/README.md) | 거래·예측·판정·확정 라벨의 저장 구조와 FastAPI 배포 및 이중화 설정 |
| 서정길 · 데이터 분석·최초 학습 | [최초 학습 실행](ml/README.md) · [v1 모델 선정과 평가](docs/evaluation/seo-data-model.md) | 데이터 분할과 전처리, LightGBM v1 선정 근거, 검증 AP와 정책 임계값 |
| 신경호 · 재학습·후보 비교 | [Airflow 재학습 인수인계](airflow/README-service-retraining.md) · [후보 비교 결과 인계](docs/evaluation/kyeongho-frontend-comparison-handoff.md) · [드리프트 감시 인수인계](docs/drift-monitoring-handoff.md) | 관리자 재학습 요청과 결과 조회, 미탐 금액·혼동행렬, 운영 감시 결과 연동 규격 |
| 백선영 · 프론트엔드 | [운영 콘솔 안내](frontend/README.md) · [프론트 검증 증빙](frontend/docs/evaluation/README.md) | 관리자 화면과 모의 결제의 API 연동, 화면 캡처와 테스트 응답 |

### 5-2 공용 파일

| 목적 | 참조 파일 | 확인할 내용 |
| --- | --- | --- |
| 처음부터 설치하고 실행 | [구축 매뉴얼](docs/FraudOps_구축_매뉴얼.md) | 단계별 설치 명령, 정상 결과, 문제 해결 |
| 결제 판정과 데이터 구조 확인 | [FastAPI 진입점](backend/main.py) · [결제 판정](backend/checkout/decision.py) · [서비스 DB 스키마](database/003_service_schema_draft.sql) | 위험 점수별 판정 정책, 거래·예측·판정·확정 라벨 테이블 |
| 모델 서빙 입력 확인 | [모델 입력 계약](ml/docs/input-contract.md) · [서빙 예측기](ml/serving/predictor.py) | 거래 입력의 필수 필드, 전처리와 샘플 점수 검증 방식 |
| 저장소 코드 구조 확인 | [저장소 전체 리팩토링 기록](docs/refactoring-repository.md) | 백엔드, 전처리·최초 학습, 화면의 폴더와 부르는 방향, 옛 파일 위치, 원본과 같은 동작인지 확인한 결과 |
| 재학습 코드 구조 확인 | [재학습·드리프트 코드 리팩토링 기록](docs/refactoring.md) | 역할별 폴더와 부르는 방향, 바꾼 이유, 리팩토링 전과 같은 동작인지 확인한 결과 |
| 재학습 요청과 비교 수치 확인 | [재학습 DAG](airflow/dags/fraudops_retraining.py) · [비교 수치 JSON](docs/evaluation/kyeongho-policy-amount-results.json) | 학습·생략·결과 확정 태스크와 기존 평가 데이터에서 재집계한 미탐 금액·혼동행렬 |
| 화면과 API 응답 대조 | [관리자 API 연결 코드](frontend/src/api/client.ts) · [프론트 기능별 연동 상태](frontend/docs/evaluation/frontend-requirements-status.md) | 공통 요청 처리와 거래·대시보드 응답 타입, 화면별 기존 검증 범위 |
| 이중화 시험 확인 | [배포 매니페스트](infrastructure/kubernetes/local-stack.yaml) · [파드 장애 전환 검증](infrastructure/kubernetes/evidence/backend-failover.md) | 파드 2개와 공유 세션 구성, 장애 시 결제·인증 응답과 복구 결과 |

### 5-3 예외처리

| 담당 | 주요 상황과 처리 | 근거 문서 |
| --- | --- | --- |
| 서정길 · 최초 학습 | 원본 파일이 없거나 거래 ID가 중복되면 중단합니다. 실패한 후보는 기록하고 나머지 후보를 학습합니다. 검증을 통과한 서빙 묶음만 적용하며, 기존 `champion`을 바꾸려면 명시 옵션이 필요합니다. | [최초 학습 예외처리](docs/exception-handling/initial-training.md) |
| 신경호 · 재학습 | 학습·평가 라벨이 부족하면 생략합니다. 입력·계약 오류는 즉시 실패로 처리하고, 일시적 오류는 한 번 재시도합니다. 작업별·전체 시간 제한을 두고 최종 실패 시 원인 코드를 기록해 알림을 보냅니다. | [재학습 예외처리](docs/exception-handling/retraining.md) · [실패 알림 수신 시험](docs/evaluation/retraining-failure-mail-2026-12-21.md) |
| 백선영 · 프론트엔드 | 세션 만료 시 로그인 화면으로 이동하고, 조회·인증·재학습 요청 오류를 안내합니다. Registry `champion`과 서빙 버전이 다르거나 전환이 진행 중이면 승격·복구 제출을 막고 사유를 표시합니다. | [프론트엔드 예외처리](docs/exception-handling/frontend.md) |
| 장기욱 · 백엔드 | 동일 결제 재요청에는 기존 거래를 반환하고, 같은 키에 다른 내용이 오면 HTTP `409`로 응답합니다. 샘플 점수 검증을 통과한 모델을 사용하며, 점수를 산출할 수 없으면 거래를 보류합니다. DB 오류와 인증 메일 전송 실패는 HTTP `503`으로 응답합니다. | [백엔드 예외처리](docs/exception-handling/backend.md) |
