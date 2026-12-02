---
title: "이더리움 EIP 5개 읽기: 토큰 표준부터 거래 수수료까지"
description: "ERC-20, ERC-721, ERC-1155, EIP-1559, ERC-2612가 등장한 배경과 핵심 동작, 이더리움에서의 사용 사례를 한 글에 정리한다."
pubDate: 2026-12-02T21:32
category: 블로그/기술문서
tags: [Ethereum, EIP, ERC, 스마트컨트랙트, 블록체인]
draft: false
---

## 들어가며

이더리움에서 토큰을 보유하거나 디앱을 사용할 때 `transfer`, `approve`, NFT, 가스비 같은 표현을 자주 만난다. 이 기능들은 각 서비스가 제각각 만든 것이 아니라, 여러 프로젝트가 공통으로 구현할 수 있도록 정리한 제안과 표준을 바탕으로 한다.

EIP는 **Ethereum Improvement Proposal**의 약자로 이더리움의 변경 사항과 표준을 제안하는 문서 체계다. 그중 애플리케이션이 구현하는 인터페이스 표준은 ERC(Ethereum Request for Comment)로 분류된다. 그래서 토큰 표준은 문서 번호로는 EIP-20이라고 불리지만, 통상 ERC-20이라는 이름으로 더 많이 알려져 있다. 모든 EIP가 ERC인 것은 아니며, EIP-1559처럼 네트워크 프로토콜을 바꾸는 제안도 있다.

이번 글에서는 공식 EIP 사이트에서 **EIP-20(ERC-20), EIP-721(ERC-721), EIP-1155(ERC-1155), EIP-1559, EIP-2612(ERC-2612)** 를 골랐다. 앞의 세 표준은 토큰을 표현하고 옮기는 방법을, ERC-2612는 토큰 사용 승인을 개선하는 방법을, EIP-1559는 이더리움 거래 수수료를 정하는 방법을 다룬다.

## 1. EIP-20: 서로 다른 앱이 같은 토큰을 다루게 하는 인터페이스

### 왜 나왔나

토큰마다 잔액 조회나 전송 방식이 다르면 지갑, 거래소, 디앱은 토큰별로 별도 코드를 작성해야 한다. EIP-20은 토큰 컨트랙트가 공통 함수와 이벤트를 제공하도록 정해, 지갑이나 탈중앙화 거래소 같은 다른 애플리케이션이 여러 토큰을 같은 방식으로 다루게 하려는 표준이다. EIP 문서는 이 표준이 토큰을 다른 애플리케이션에서 재사용할 수 있게 한다고 설명한다. [EIP-20 명세](https://eips.ethereum.org/EIPS/eip-20)

### 핵심 동작

- `balanceOf(account)`: 주소가 가진 토큰 수량을 조회한다.
- `transfer(to, amount)`: 보유자가 자기 토큰을 직접 전송한다.
- `approve(spender, amount)`와 `allowance(owner, spender)`: 다른 컨트랙트가 사용할 수량을 설정하고 조회한다.
- `transferFrom(from, to, amount)`: 승인을 받은 컨트랙트가 정해진 수량을 가져와 전송한다.
- `Transfer`와 `Approval` 이벤트: 잔액 이동과 승인 변경을 외부 서비스가 추적할 수 있게 한다.

`name`, `symbol`, `decimals`는 편의를 위한 선택 항목이다. 따라서 이를 모든 토큰이 반드시 제공한다고 가정하면 안 된다. 또 표준은 `transfer`나 `transferFrom`이 `false`를 반환할 수 있으므로 호출자가 반환값을 확인하도록 명시한다. 토큰 호출이 성공했다고 추정하고 반환값을 무시하는 컨트랙트는 실패한 전송을 성공으로 오인할 수 있다.

### 사용 사례와 주의점

Circle의 이더리움 USDC는 ERC-20 토큰의 실제 사례다. 탈중앙화 거래소에서는 사용자가 먼저 토큰 사용량을 승인하고, 거래소 라우터가 `transferFrom`으로 스왑에 필요한 토큰을 가져오는 흐름을 볼 수 있다. Uniswap V2 메인넷 배포 주소와 Router02 소스는 실제 통합 사례를 확인할 때 참고할 수 있다. [USDC on Ethereum](https://www.circle.com/multi-chain-usdc/ethereum), [Uniswap V2 배포 주소](https://developers.uniswap.org/docs/protocols/v2/deployments), [Router02 소스 코드](https://github.com/Uniswap/v2-periphery/blob/master/contracts/UniswapV2Router02.sol)

`approve`는 기존 허용량을 새 값으로 덮어쓴다. 표준 문서는 허용량을 바꿀 때 기존 값이 0이 된 것을 확인한 뒤 새 값을 설정하는 방식의 주의점도 설명한다. 사용자는 지갑에서 승인 대상과 한도를 확인하고, 쓰지 않는 큰 허용량은 취소하는 편이 안전하다. ERC-20이라고 해서 발행량이나 운영 권한까지 동일한 것은 아니다. 실제 토큰 컨트랙트의 관리자 권한, 업그레이드 가능성, 수수료·동결 기능은 따로 살펴봐야 한다.

## 2. EIP-721: 서로 대체할 수 없는 자산의 소유권 추적

### 왜 나왔나

ERC-20의 수량은 대체로 서로 동등하다. 예를 들어 같은 컨트랙트의 토큰 1개는 다른 토큰 1개와 같은 단위로 취급된다. 하지만 고양이 수집품, 작품, 도메인 이름처럼 각각의 자산이 고유하다면 전체 수량만으로는 어느 자산을 누가 소유하는지 나타낼 수 없다. EIP-721은 자산마다 고유한 `tokenId`를 부여해 개별 소유권을 추적하는 인터페이스를 정의한다. [EIP-721 명세](https://eips.ethereum.org/EIPS/eip-721)

### 핵심 동작

`ownerOf(tokenId)`로 특정 자산의 소유자를 조회하고, `transferFrom` 또는 `safeTransferFrom`으로 소유권을 옮긴다. 소유자는 특정 토큰 하나에 대해 `approve`를 하거나, `setApprovalForAll`로 운영자에게 전체 NFT 관리를 맡길 수 있다. `Transfer` 이벤트는 생성, 이동, 소각을 색인하는 데 사용된다. 이름·심볼·메타데이터 URI는 선택 확장으로 제공된다.

`safeTransferFrom`은 수신 주소가 컨트랙트라면 NFT를 받을 수 있는 인터페이스를 구현했는지 확인한다. 수신 컨트랙트가 ERC-721 수신 훅을 지원하지 않으면 전송이 되돌려져, NFT를 받을 줄 모르는 컨트랙트에 자산을 보내 영구히 꺼내지 못하는 위험을 줄인다. `transferFrom`은 이 수신 확인을 하지 않으므로 수신 측을 모르는 상태에서는 더 주의해야 한다.

### 사용 사례와 주의점

CryptoKitties는 EIP-721 명세의 구현 사례로 소개되며, 이더리움 메인넷 컨트랙트도 확인할 수 있다. 고양이마다 `tokenId`가 다르므로 개별 개체의 소유권을 구별하는 NFT의 전형적인 사례다. [CryptoKitties 메인넷 컨트랙트](https://etherscan.io/address/0x06012c8cf97bead5deae237070f9587f8e7a266d), [EIP-721 구현 사례](https://eips.ethereum.org/EIPS/eip-721#implementations)

다만 NFT 컨트랙트가 온체인에 기록하는 것은 소유권과 식별자일 수 있고, 이미지나 설명은 외부 URI에서 가져올 수도 있다. 토큰을 소유한다는 사실이 연결된 저작물의 저작권이나 외부 서버의 영구 보존을 자동으로 보장하지는 않는다. 또한 `setApprovalForAll`은 해당 컬렉션의 여러 토큰을 운영자가 다루도록 하는 권한이므로, 승인할 컨트랙트 주소를 확인해야 한다.

## 3. EIP-1155: 한 컨트랙트에서 여러 종류의 토큰과 묶음 전송

### 왜 나왔나

게임이나 아이템 플랫폼에서 화폐, 소모품, 한정 아이템을 각각 별도 컨트랙트로 만들면 배포와 연동이 번거롭다. EIP-1155는 하나의 컨트랙트가 여러 `tokenId`를 관리하게 한다. ID마다 공급량과 메타데이터를 따로 둘 수 있고, 구현 방식에 따라 대체 가능한 토큰, 고유 NFT, 그 중간 형태를 함께 표현할 수 있다. 여러 종류를 하나의 배치 전송으로 옮기는 함수도 표준에 포함된다. [EIP-1155 명세](https://eips.ethereum.org/EIPS/eip-1155)

### 핵심 동작

- `balanceOf(account, id)`: 주소가 특정 토큰 ID를 얼마나 보유했는지 조회한다.
- `safeTransferFrom`: 단일 ID를 전송한다.
- `safeBatchTransferFrom`: 여러 ID와 수량을 한 번에 전송한다.
- `setApprovalForAll`: 운영자가 보유자의 여러 토큰을 관리하도록 승인한다.
- `TransferSingle`, `TransferBatch`, `URI` 이벤트: 이동 내역과 메타데이터 정보를 색인하는 데 사용된다.

수신 주소가 컨트랙트라면 `onERC1155Received` 또는 `onERC1155BatchReceived` 훅을 호출해 수신 의사를 확인한다. 이때 표준은 수신 훅을 부르기 전에 잔액 상태와 이벤트를 먼저 반영하도록 요구한다. 덕분에 게임이나 마켓 컨트랙트가 토큰을 받을 때 해당 ID와 수량을 인식할 수 있다.

이 훅은 수신 컨트랙트 코드를 외부 호출한다. 따라서 토큰을 구현할 때 상태 변경 순서와 재진입 가능성을 함께 검토해야 한다. 표준의 콜백 규칙은 수신자가 토큰을 받았는지 확인하는 장치이지, 모든 재진입 문제가 자동으로 해결된다는 뜻은 아니다.

### 사용 사례와 주의점

ENS의 Name Wrapper는 메인넷에 배포되어 있고, 일반 `.eth` 이름의 ERC-721 소유권을 래핑한 뒤 소유자에게 ERC-1155 토큰을 발급한다. 이름 하나를 고유 ID로 나타내면서, 하위 이름과 권한 설정 등 래퍼의 기능을 같은 토큰 인터페이스에 연결하는 사례다. ENS 문서는 메인넷 배포와 래핑 흐름을 공개하고 있다. [ENS Name Wrapper 컨트랙트 정보](https://docs.ens.domains/wrapper/contracts/), [ENS 배포 주소](https://docs.ens.domains/learn/deployments/)

배치 전송은 여러 트랜잭션을 한 번에 처리해 호출 횟수를 줄일 수 있지만, 무조건 단일 전송보다 싸다고 단정할 수는 없다. 실제 가스는 ID 수, 구현과 저장 상태에 따라 달라진다. 또 `setApprovalForAll`은 한 컨트랙트 안의 여러 ID에 넓은 권한을 줄 수 있다. 게임 아이템을 한 번에 관리하기 편해지는 만큼, 승인 대상 컨트랙트가 신뢰할 수 있는지와 권한을 회수할 수 있는지를 확인해야 한다.

## 4. EIP-1559: 혼잡도에 따라 조정되는 기본 수수료

### 왜 바뀌었나

EIP-1559 이전의 거래 수수료는 사용자가 가스 단가를 제시하고 블록 생성자가 높은 입찰을 우선 선택하는 방식에 가까웠다. 네트워크가 붐비면 사용자는 적정 수수료를 예측하기 어렵고, 블록마다 수요가 달라 대기와 과다 지불이 생기기 쉬웠다. EIP-1559는 블록별 기본 수수료(base fee)를 프로토콜이 정하고, 블록 사용량에 따라 다음 기본 수수료를 조정하도록 바꿨다. [EIP-1559 명세](https://eips.ethereum.org/EIPS/eip-1559)

### 핵심 동작

EIP-1559 트랜잭션(타입 2)은 `maxFeePerGas`와 `maxPriorityFeePerGas`를 지정한다. 전자는 가스 단위당 지불 가능한 최대 총액이고, 후자는 블록에 포함되도록 제안자에게 줄 수 있는 우선 수수료 상한이다. 실제 우선 수수료는 `min(maxPriorityFeePerGas, maxFeePerGas - baseFeePerGas)`로 제한되며, 실제 가스 단가는 기본 수수료와 이 우선 수수료의 합이다. 사용자가 설정한 최대 수수료 중 쓰이지 않은 부분은 청구되지 않는다.

블록 사용량이 목표보다 높으면 기본 수수료가 오르고 낮으면 내려간다. 기본 수수료는 소각되고, 우선 수수료는 블록 제안자에게 간다. 블록 크기는 목표 사용량 주변에서 탄력적으로 늘거나 줄어 순간적인 수요를 흡수한다. 이는 거래 수수료가 고정되거나 항상 저렴해진다는 뜻은 아니다. 혼잡이 심하면 기본 수수료 자체가 계속 올라갈 수 있고, 사용자가 정한 `maxFeePerGas`가 기본 수수료보다 낮으면 거래가 포함되지 않을 수 있다.

### 메인넷 적용과 사용 사례

EIP-1559는 2021년 8월 5일 이더리움 메인넷의 London 업그레이드에서 활성화됐다. 따라서 특정 디앱 하나의 컨트랙트 기능이 아니라, 메인넷의 거래 수수료 계산 방식 자체에 적용되는 프로토콜 변경이다. 지갑에서 `max fee`와 `priority fee`를 보여 주거나 RPC가 블록의 `baseFeePerGas`를 반환하는 것이 사용자가 접하는 예다. [Ethereum.org: London 업그레이드](https://ethereum.org/ethereum-forks/#london), [Ethereum Foundation London 공지](https://blog.ethereum.org/en/2021/07/15/london-mainnet-announcement)

EIP 원문은 초기에 작성되어 블록 생성자를 “miner”라고 부르지만, 현재 메인넷은 지분증명으로 운영된다. 현재 용어로는 블록 제안자 또는 validator가 우선 수수료를 받는다고 이해하는 편이 맞다.

## 5. EIP-2612: 트랜잭션 대신 서명으로 ERC-20 사용 승인

### 왜 나왔나

일반적인 ERC-20 디앱 사용은 승인과 실행이라는 두 트랜잭션을 요구할 수 있다. 사용자는 먼저 `approve`를 보내고, 그 다음 스왑이나 예치 트랜잭션을 보내야 한다. 각 트랜잭션에는 가스가 들기 때문에 첫 사용 때 번거롭고, 토큰 승인만 하려 해도 ETH가 필요하다. EIP-2612는 `permit`을 추가해 소유자가 EIP-712 형식의 서명으로 allowance 변경을 허가할 수 있게 한다. [EIP-2612 명세](https://eips.ethereum.org/EIPS/eip-2612), [EIP-712 서명 데이터 표준](https://eips.ethereum.org/EIPS/eip-712)

### 핵심 동작

서명에는 토큰 소유자, 승인 대상(spender), 허용량(value), nonce, 만료 시각(deadline)이 연결된다. `permit`을 호출하는 컨트랙트는 서명을 검증하고 nonce를 소비한 뒤 allowance를 갱신한다. nonce는 같은 서명이 다시 사용되는 것을 막고, deadline은 너무 오래된 서명이 뒤늦게 사용되는 위험을 줄인다. EIP-712 도메인 데이터에는 컨트랙트와 체인 맥락이 포함되어 서명 내용을 사용자가 읽기 쉬운 구조로 구분한다.

이 방식은 서명 자체가 블록체인에 무료로 기록된다는 뜻은 아니다. 서명된 `permit`을 제출하는 트랜잭션에는 여전히 가스가 필요하다. 다만 디앱이나 릴레이어가 그 호출을 다른 동작과 묶어 제출하면 사용자는 승인만을 위한 별도 트랜잭션을 보내지 않아도 된다. 사용자가 직접 지불하지 않을 때는 누군가가 대신 가스 비용을 부담한다.

### 사용 사례와 주의점

Uniswap V2의 Pair 컨트랙트는 LP 토큰에 `permit`을 구현하고, Router02에는 `removeLiquidityWithPermit` 경로가 있다. 사용자는 LP 토큰을 라우터에 먼저 승인하는 별도 트랜잭션 없이 서명으로 권한을 주고 유동성을 제거할 수 있다. Uniswap V2는 메인넷에 배포된 프로토콜이며, 배포 주소와 실제 Pair·Router 소스에서 이 흐름을 확인할 수 있다. [Uniswap V2 메인넷 배포 주소](https://developers.uniswap.org/docs/protocols/v2/deployments), [Pair의 permit 구현](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Pair.sol), [Router02의 removeLiquidityWithPermit](https://github.com/Uniswap/v2-periphery/blob/master/contracts/UniswapV2Router02.sol)

모든 ERC-20 토큰이 `permit`을 지원하는 것은 아니다. 지갑과 디앱은 지원 여부를 확인하고, 지원하지 않는 토큰에는 기존 승인 트랜잭션을 사용할 수 있어야 한다. 서명 화면에서 spender와 허용량을 확인하고, 만료 시각이 지나치게 길지 않은지도 살펴야 한다. 서명은 단순 로그인 메시지와 달리 실제 토큰 사용 권한을 만들 수 있으므로 내용을 읽지 않고 서명해서는 안 된다.

## 다섯 제안에서 본 공통점과 차이

| 제안 | 다루는 문제 | 핵심 아이디어 | 확인한 사용 사례 |
| --- | --- | --- | --- |
| EIP-20 / ERC-20 | 대체 가능한 토큰을 앱마다 다르게 처리 | 공통 잔액·전송·승인 인터페이스 | 이더리움 USDC, Uniswap V2 토큰 흐름 |
| EIP-721 / ERC-721 | 고유 자산의 개별 소유권 추적 | 자산마다 고유 `tokenId` | CryptoKitties 메인넷 컨트랙트 |
| EIP-1155 / ERC-1155 | 여러 종류 토큰의 별도 컨트랙트와 반복 전송 | 한 컨트랙트에서 여러 ID 관리, 배치 전송 | ENS Name Wrapper |
| EIP-1559 | 혼잡한 네트워크에서 수수료 예측 | 블록별 base fee와 사용자 fee cap·tip | 2021년 London 업그레이드 이후 메인넷 |
| EIP-2612 / ERC-2612 | 토큰 승인 전용 트랜잭션과 ETH 보유 요구 | EIP-712 서명으로 allowance 변경 | Uniswap V2 LP 토큰 인출 |

다섯 문서를 비교하며 알게 된 점은 “토큰 표준”이라고 묶어도 해결하는 문제가 서로 다르다는 것이다. ERC-20은 대체 가능한 수량을, ERC-721은 서로 구별되는 자산을, ERC-1155는 여러 토큰 유형과 배치 동작을 표준화한다. ERC-2612는 ERC-20의 승인 방식을 확장하며, EIP-1559는 이와 별개로 이더리움 네트워크의 수수료 메커니즘을 바꾼다. 표준을 이해할 때 함수 이름만 외우기보다, 기존 사용 흐름의 어떤 마찰을 없애려 했는지와 실제 컨트랙트가 그 기능을 어떻게 연결하는지 함께 보는 것이 중요하다.

## 참고 자료

- [Ethereum Improvement Proposals 공식 사이트](https://eips.ethereum.org/)
- [EIP-20 — ERC-20 Token Standard](https://eips.ethereum.org/EIPS/eip-20)
- [EIP-721 — Non-Fungible Token Standard](https://eips.ethereum.org/EIPS/eip-721)
- [EIP-1155 — Multi Token Standard](https://eips.ethereum.org/EIPS/eip-1155)
- [EIP-1559 — Fee market change](https://eips.ethereum.org/EIPS/eip-1559)
- [EIP-2612 — Permit Extension for EIP-20 Signed Approvals](https://eips.ethereum.org/EIPS/eip-2612)
- [EIP-712 — Typed structured data hashing and signing](https://eips.ethereum.org/EIPS/eip-712)
- [ENS Name Wrapper 계약 문서](https://docs.ens.domains/wrapper/contracts/)
- [Uniswap V2 배포 주소](https://developers.uniswap.org/docs/protocols/v2/deployments)
- [Ethereum.org: London 업그레이드](https://ethereum.org/ethereum-forks/#london)
